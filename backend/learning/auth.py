"""Авторизация по email и паролю — таблица users + токены DRF (таблица authtoken_token).

POST /api/auth/register/  {email, password, name?}  → {token, user}
POST /api/auth/login/     {email, password}         → {token, user}
POST /api/auth/logout/    (Authorization: Token …)   → токен удаляется
GET  /api/auth/me/        (Authorization: Token …)   → {user}
GET  /api/me/             (Authorization: Token …)   → {user}
PATCH /api/me/            {name?, level?, region?}   → {user}  — страница «Профиль»
POST /api/auth/password/reset/          {email}                → письмо со ссылкой (ответ всегда ok)
POST /api/auth/password/reset/confirm/  {uid, token, password} → новый пароль, все токены входа удаляются
GET  /api/auth/google/    → {client_id} для кнопки Google Identity Services
POST /api/auth/google/    {id_token}  → вход (email уже есть) или регистрация через Google → {token, user, created}

Если при регистрации передан X-Device-Id и у устройства уже есть прогресс, анонимный
пользователь устройства превращается в аккаунт — баллы и прогресс сохраняются.
"""

from django.contrib.auth import authenticate, password_validation
from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.contrib.auth.models import update_last_login
from django.contrib.auth.tokens import default_token_generator
from django.conf import settings
from django.core.mail import send_mail
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers, status
from rest_framework.authentication import TokenAuthentication
from rest_framework.authtoken.models import Token
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle

from . import services
from .models import Level, Region, User


class AuthThrottle(AnonRateThrottle):
    """Ограничение попыток входа/регистрации с одного IP (REST_FRAMEWORK['DEFAULT_THROTTLE_RATES']['auth'])."""
    scope = 'auth'


def user_data(user):
    return {
        'id': user.id,
        'email': user.email,
        'name': user.display_name,
        'role': user.role,
        'points': user.points,
        'level': user.current_level.code if user.current_level_id else None,
        'region': user.region,
        'region_label': user.get_region_display(),
        # Сотрудник (admin / teacher) — фронтенд отправляет его в админку
        'is_staff': user.is_staff,
        'date_joined': user.date_joined,
    }


def device_account(request):
    """Анонимный пользователь устройства (X-Device-Id) — при регистрации он становится аккаунтом."""
    device_id = request.headers.get('X-Device-Id', '').strip()[:64]
    if not device_id:
        return None
    return User.objects.select_for_update().filter(email=services.device_email(device_id)).first()


def open_staff_session(request, user, response):
    """Админка Django работает на сессии: открываем её сразу, чтобы не вводить пароль второй раз."""
    if user.is_staff:
        django_login(request._request, user, backend='django.contrib.auth.backends.ModelBackend')
        response.data['redirect'] = '/django-admin/'
    return response


def token_response(user, code=status.HTTP_200_OK):
    token, _ = Token.objects.get_or_create(user=user)
    return Response({'token': token.key, 'user': user_data(user)}, status=code)


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)
    name = serializers.CharField(max_length=80, required=False, allow_blank=True)

    def validate_email(self, value):
        email = value.strip().lower()
        if email.endswith('@' + User.DEVICE_EMAIL_DOMAIN):
            raise serializers.ValidationError('Этот email нельзя использовать.')
        if User.objects.filter(email=email).exists():
            raise serializers.ValidationError('Пользователь с таким email уже зарегистрирован.')
        return email

    def validate(self, attrs):
        probe = User(email=attrs['email'], display_name=attrs.get('name', ''))
        try:
            password_validation.validate_password(attrs['password'], probe)
        except DjangoValidationError as e:
            raise serializers.ValidationError({'password': list(e.messages)})
        return attrs


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)


class MeUpdateSerializer(serializers.Serializer):
    """PATCH /api/me/: меняются только переданные поля."""
    name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    level = serializers.CharField(max_length=4, required=False, help_text='Код уровня, например b2')
    region = serializers.ChoiceField(choices=Region.choices, required=False, allow_blank=True,
                                     help_text='Код области; other — другая страна; пустая строка — не указан')

    def validate_level(self, value):
        level = Level.objects.filter(code=value.strip().upper()).first()
        if level is None:
            raise serializers.ValidationError('Такого уровня нет.')
        return level


# --- Схемы ответов (используются только в документации OpenAPI / Swagger) ---

class UserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    email = serializers.EmailField()
    name = serializers.CharField(allow_blank=True)
    role = serializers.ChoiceField(choices=['student', 'teacher', 'admin'])
    points = serializers.IntegerField()
    level = serializers.CharField(allow_null=True, help_text='Код текущего уровня, например b2')
    region = serializers.ChoiceField(choices=Region.choices, allow_blank=True, help_text='Пустая строка — не указан')
    region_label = serializers.CharField(allow_blank=True, help_text='Название региона по-русски')
    is_staff = serializers.BooleanField(help_text='Сотрудник (admin / teacher) — фронтенд ведёт его в админку')
    date_joined = serializers.DateTimeField()


class TokenResponseSerializer(serializers.Serializer):
    token = serializers.CharField(help_text='Передавайте в заголовке Authorization: Token <token>')
    user = UserSerializer()


class LoginResponseSerializer(TokenResponseSerializer):
    redirect = serializers.CharField(required=False, help_text='Только для сотрудников: /django-admin/')


class MeResponseSerializer(serializers.Serializer):
    user = UserSerializer()


class OkSerializer(serializers.Serializer):
    ok = serializers.BooleanField()


class DetailSerializer(serializers.Serializer):
    detail = serializers.CharField()


VALIDATION_ERROR = OpenApiResponse(
    OpenApiTypes.OBJECT,
    description='Ошибка в полях: {"<поле>": ["сообщение", ...]}',
    examples=[OpenApiExample('Короткий пароль', value={'password': ['Введённый пароль слишком короткий.']})],
)
THROTTLED = OpenApiResponse(DetailSerializer, description='Слишком много попыток с этого IP (AUTH_THROTTLE_RATE)')
NOT_AUTHENTICATED = OpenApiResponse(DetailSerializer, description='Нет заголовка Authorization или токен недействителен')


@extend_schema(
    tags=['auth'],
    summary='Регистрация',
    description='Создаёт пользователя и возвращает токен. Если передан X-Device-Id, анонимный '
                'пользователь устройства становится аккаунтом — баллы и прогресс сохраняются.',
    auth=[],
    parameters=[OpenApiParameter('X-Device-Id', str, OpenApiParameter.HEADER, required=False,
                                 description='Идентификатор устройства анонимного пользователя')],
    request=RegisterSerializer,
    responses={201: TokenResponseSerializer, 400: VALIDATION_ERROR, 429: THROTTLED},
)
@api_view(['POST'])
@authentication_classes([])
@throttle_classes([AuthThrottle])
def register(request):
    s = RegisterSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    data = s.validated_data

    with transaction.atomic():
        # Анонимный пользователь устройства становится аккаунтом — прогресс не теряется
        user = device_account(request)
        if user is not None:
            user.email = data['email']
            if data.get('name'):
                user.display_name = data['name']
        else:
            user = User(email=data['email'], display_name=data.get('name', ''))
        user.set_password(data['password'])
        user.save()

    return token_response(user, status.HTTP_201_CREATED)


@extend_schema(
    tags=['auth'],
    summary='Вход по email и паролю',
    auth=[],
    request=LoginSerializer,
    responses={
        200: LoginResponseSerializer,
        400: VALIDATION_ERROR,
        401: OpenApiResponse(DetailSerializer, description='Неверный email или пароль',
                             examples=[OpenApiExample('Неверный пароль', value={'detail': 'Неверный email или пароль.'})]),
        429: THROTTLED,
    },
)
@api_view(['POST'])
@authentication_classes([])
@throttle_classes([AuthThrottle])
def login(request):
    s = LoginSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    user = authenticate(request, email=s.validated_data['email'].strip().lower(), password=s.validated_data['password'])
    if user is None:
        # Явно 401: при authentication_classes([]) DRF превращает AuthenticationFailed в 403,
        # потому что ему нечего поставить в обязательный для 401 заголовок WWW-Authenticate.
        return Response({'detail': 'Неверный email или пароль.'},
                        status=status.HTTP_401_UNAUTHORIZED, headers={'WWW-Authenticate': 'Token'})
    update_last_login(None, user)
    return open_staff_session(request, user, token_response(user))


@extend_schema(
    tags=['auth'],
    summary='Выход',
    description='Удаляет токен пользователя (и сессию Django-админки, если была).',
    request=None,
    responses={200: OkSerializer, 401: NOT_AUTHENTICATED},
)
@api_view(['POST'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def logout(request):
    Token.objects.filter(user=request.user).delete()
    django_logout(request._request)  # закрываем и сессию админки, если была
    return Response({'ok': True})


@extend_schema(
    tags=['auth'],
    summary='Текущий пользователь',
    responses={200: MeResponseSerializer, 401: NOT_AUTHENTICATED},
)
@api_view(['GET'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def me(request):
    return Response({'user': user_data(request.user)})


@extend_schema(methods=['GET'], tags=['me'], summary='Профиль текущего пользователя',
               responses={200: MeResponseSerializer, 401: NOT_AUTHENTICATED})
@extend_schema(methods=['PATCH'], tags=['me'], summary='Изменить профиль: имя, уровень, регион',
               request=MeUpdateSerializer,
               responses={
                   200: MeResponseSerializer,
                   400: OpenApiResponse(OpenApiTypes.OBJECT, description='Ошибка в полях: {"<поле>": ["сообщение", ...]}',
                                        examples=[OpenApiExample('Нет уровня', value={'level': ['Такого уровня нет.']})]),
                   401: NOT_AUTHENTICATED,
               })
@api_view(['GET', 'PATCH'])
@authentication_classes([TokenAuthentication])
@permission_classes([IsAuthenticated])
def profile(request):
    user = request.user
    if request.method == 'PATCH':
        s = MeUpdateSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = s.validated_data
        if 'name' in data:
            user.display_name = data['name'].strip()
        if 'level' in data:
            user.current_level = data['level']
        if 'region' in data:
            user.region = data['region']
        user.save(update_fields=['display_name', 'current_level', 'region'])
    return Response({'user': user_data(user)})


# --- Восстановление пароля ---
# Токен — PasswordResetTokenGenerator Django: подпись из id, хеша пароля и last_login, срок —
# PASSWORD_RESET_TIMEOUT (1 час). После смены пароля старая ссылка перестаёт работать сама.

RESET_LINK_INVALID = 'Ссылка недействительна или устарела. Запросите новую.'


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField(help_text='Параметр uid из ссылки в письме')
    token = serializers.CharField(help_text='Параметр token из ссылки в письме')
    password = serializers.CharField(max_length=128, write_only=True, trim_whitespace=False)


def reset_link(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    return f'{settings.FRONTEND_URL}/reset?uid={uid}&token={default_token_generator.make_token(user)}'


def send_reset_email(user):
    name = user.display_name or 'друг'
    send_mail(
        'Tildes: восстановление пароля',
        f'Сәлем, {name}!\n\n'
        f'Чтобы задать новый пароль, откройте ссылку (она действует 1 час):\n{reset_link(user)}\n\n'
        'Если вы не запрашивали восстановление пароля, просто проигнорируйте это письмо.\n\n'
        'Команда Tildes',
        None,  # DEFAULT_FROM_EMAIL
        [user.email],
    )


@extend_schema(
    tags=['auth'],
    summary='Забыли пароль: отправить письмо со ссылкой',
    description='Если пользователь с таким email есть, отправляет письмо со ссылкой '
                '{FRONTEND_URL}/reset?uid=…&token=… (срок 1 час). Ответ одинаковый, есть такой email или нет, — '
                'чтобы по API нельзя было проверить, зарегистрирован ли адрес.',
    auth=[],
    request=PasswordResetSerializer,
    responses={200: OkSerializer, 400: VALIDATION_ERROR, 429: THROTTLED},
)
@api_view(['POST'])
@authentication_classes([])
@throttle_classes([AuthThrottle])
def password_reset(request):
    s = PasswordResetSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    email = s.validated_data['email'].strip().lower()
    user = User.objects.filter(email=email, is_active=True).first()
    if user is not None and not user.is_device:
        send_reset_email(user)  # в том числе тем, кто входил только через Google, — так они зададут пароль
    return Response({'ok': True})


@extend_schema(
    tags=['auth'],
    summary='Задать новый пароль по ссылке из письма',
    description='Проверяет uid и token из ссылки, задаёт новый пароль и удаляет все токены входа '
                '(выход на всех устройствах). Ссылка одноразовая.',
    auth=[],
    request=PasswordResetConfirmSerializer,
    responses={
        200: OkSerializer,
        400: OpenApiResponse(OpenApiTypes.OBJECT, description='Ссылка недействительна или пароль не подходит', examples=[
            OpenApiExample('Ссылка устарела', value={'detail': RESET_LINK_INVALID}),
            OpenApiExample('Короткий пароль', value={'password': ['Введённый пароль слишком короткий.']}),
        ]),
        429: THROTTLED,
    },
)
@api_view(['POST'])
@authentication_classes([])
@throttle_classes([AuthThrottle])
def password_reset_confirm(request):
    s = PasswordResetConfirmSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    data = s.validated_data
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(data['uid'])), is_active=True)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if user is None or not default_token_generator.check_token(user, data['token']):
        return Response({'detail': RESET_LINK_INVALID}, status=status.HTTP_400_BAD_REQUEST)
    try:
        password_validation.validate_password(data['password'], user)
    except DjangoValidationError as e:
        return Response({'password': list(e.messages)}, status=status.HTTP_400_BAD_REQUEST)
    user.set_password(data['password'])
    user.save(update_fields=['password'])
    Token.objects.filter(user=user).delete()  # выходим на всех устройствах
    return Response({'ok': True})


# --- Вход через Google (Google Identity Services) ---
# Фронтенд получает от Google id_token (JWT) и отправляет его сюда. Проверяем подпись Google,
# срок действия и что токен выписан для нашего GOOGLE_CLIENT_ID; email берём только подтверждённый.

GOOGLE_FAILED = 'Не удалось проверить вход через Google. Попробуйте ещё раз.'


def verify_google_token(token):
    """Данные из id_token Google (email, email_verified, name…). Неверный или чужой токен — ValueError."""
    from google.auth import exceptions as google_exceptions  # google-auth, см. requirements.txt
    from google.auth.transport import requests as google_requests
    from google.oauth2 import id_token

    try:
        return id_token.verify_oauth2_token(token, google_requests.Request(), settings.GOOGLE_CLIENT_ID)
    except google_exceptions.GoogleAuthError as e:  # например, нет связи с Google за ключами подписи
        raise ValueError(str(e)) from e


class GoogleLoginSerializer(serializers.Serializer):
    id_token = serializers.CharField(help_text='credential из ответа Google Identity Services')


class GoogleConfigSerializer(serializers.Serializer):
    client_id = serializers.CharField(allow_null=True, help_text='null — вход через Google не настроен на сервере')


class GoogleLoginResponseSerializer(LoginResponseSerializer):
    created = serializers.BooleanField(help_text='true — аккаунт создан сейчас (регистрация через Google)')


@extend_schema(methods=['GET'], tags=['auth'], summary='Настройки кнопки Google', auth=[],
               responses={200: GoogleConfigSerializer})
@extend_schema(
    methods=['POST'], tags=['auth'], summary='Вход или регистрация через Google',
    description='Проверяет id_token библиотекой google-auth. Если пользователь с таким email есть — вход в его '
                'аккаунт (200), иначе создаётся новый аккаунт без пароля (201). Если передан X-Device-Id, '
                'анонимный прогресс устройства переходит в новый аккаунт.',
    auth=[],
    parameters=[OpenApiParameter('X-Device-Id', str, OpenApiParameter.HEADER, required=False,
                                 description='Идентификатор устройства анонимного пользователя')],
    request=GoogleLoginSerializer,
    responses={
        200: GoogleLoginResponseSerializer,
        201: GoogleLoginResponseSerializer,
        400: OpenApiResponse(DetailSerializer, description='Токен не прошёл проверку или email не подтверждён'),
        403: OpenApiResponse(DetailSerializer, description='Аккаунт отключён'),
        429: THROTTLED,
        503: OpenApiResponse(DetailSerializer, description='GOOGLE_CLIENT_ID не задан на сервере'),
    },
)
@api_view(['GET', 'POST'])
@authentication_classes([])
@throttle_classes([AuthThrottle])
def google_login(request):
    if request.method == 'GET':
        return Response({'client_id': settings.GOOGLE_CLIENT_ID or None})
    if not settings.GOOGLE_CLIENT_ID:
        return Response({'detail': 'Вход через Google не настроен.'}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

    s = GoogleLoginSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    try:
        claims = verify_google_token(s.validated_data['id_token'])
    except ValueError:
        return Response({'detail': GOOGLE_FAILED}, status=status.HTTP_400_BAD_REQUEST)
    email = (claims.get('email') or '').strip().lower()
    if not email or not claims.get('email_verified'):
        return Response({'detail': 'Email в Google-аккаунте не подтверждён.'}, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        user = User.objects.select_for_update().filter(email=email).first()
        created = user is None
        if user is not None and not user.is_active:
            return Response({'detail': 'Аккаунт отключён.'}, status=status.HTTP_403_FORBIDDEN)
        if created:
            user = device_account(request) or User(email=email)
            user.email = email
            user.display_name = user.display_name or (claims.get('name') or '')[:80]
            user.set_unusable_password()  # пароль можно задать позже через «Забыли пароль?»
            user.save()

    update_last_login(None, user)
    response = token_response(user, status.HTTP_201_CREATED if created else status.HTTP_200_OK)
    response.data['created'] = created
    return open_staff_session(request, user, response)
