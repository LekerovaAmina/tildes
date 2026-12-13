from django.db import transaction
from django.db.models import Exists, F, Min, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.authentication import TokenAuthentication
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from . import services, srs
from .models import (
    CardAnswer,
    CardResult,
    CardSession,
    Level,
    Module,
    Region,
    PointTransaction,
    QuizAttempt,
    QuizAttemptAnswer,
    User,
    UserLessonProgress,
    DictionaryWord,
    LessonWord,
    UserWordProgress,
)
from .auth import DetailSerializer, OkSerializer
from .serializers import (
    CardAnswerResponseSerializer,
    CardAnswerSerializer,
    CardCompleteResponseSerializer,
    CardCompleteSerializer,
    LeaderboardRowSerializer,
    LeaderboardSerializer,
    LevelContentSerializer,
    LevelSerializer,
    ModuleDetailSerializer,
    ModuleShortSerializer,
    ProfileUpdateSerializer,
    ProgressSerializer,
    QuizSubmitResponseSerializer,
    QuizSubmitSerializer,
    ReadSerializer,
    ReviewCardSerializer,
    ReviewSummarySerializer,
    level_data,
    module_detail as module_detail_data,
    module_quiz,
    module_short,
    modules_with_content,
    word_data,
)

READ_FIELDS = {'words': 'words_read', 'grammar': 'grammar_read', 'text': 'text_read'}

# ---------- Документация OpenAPI ----------

DEVICE_ID = OpenApiParameter(
    'X-Device-Id', OpenApiTypes.STR, OpenApiParameter.HEADER, required=False,
    description='Идентификатор устройства анонимного пользователя. Нужен, если нет заголовка '
                'Authorization: Token <token>.',
)
BAD_REQUEST = OpenApiResponse(
    OpenApiTypes.OBJECT,
    description='Ошибка в полях {"<поле>": [...]} или нет X-Device-Id: {"detail": "Нужен заголовок X-Device-Id"}',
)
BAD_TOKEN = OpenApiResponse(DetailSerializer, description='Передан недействительный токен')
NOT_FOUND = OpenApiResponse(DetailSerializer, description='Не найдено')
USER_ERRORS = {400: BAD_REQUEST, 401: BAD_TOKEN}


def token_user(request):
    """Пользователь по заголовку Authorization: Token <key> (см. learning/auth.py) или None."""
    if not request.headers.get('Authorization'):
        return None
    result = TokenAuthentication().authenticate(request)  # неверный токен → 401
    return result[0] if result else None


def get_user(request):
    """Вошедший пользователь (токен), иначе — анонимный пользователь устройства (X-Device-Id)."""
    user = token_user(request)
    if user is not None:
        return user
    device_id = request.headers.get('X-Device-Id', '').strip()
    if not device_id:
        raise ValidationError({'detail': 'Нужен заголовок X-Device-Id'})
    return services.user_for_device(device_id[:64])


def validated(serializer_class, request):
    s = serializer_class(data=request.data)
    s.is_valid(raise_exception=True)
    return s.validated_data


def get_module(pk):
    module = modules_with_content(Module.objects.filter(pk=pk)).first()
    if module is None:
        raise NotFound('Тема не найдена')
    return module


def lesson_with(module, relation):
    """Урок темы, в котором лежит этот раздел (слова, грамматика, текст, тест); иначе — первый урок."""
    lessons = list(module.lessons.all())
    for lesson in lessons:
        if list(getattr(lesson, relation).all()):
            return lesson
    if not lessons:
        raise NotFound('В теме нет уроков')
    return lessons[0]


def lesson_progress(user, lesson):
    return UserLessonProgress.objects.select_for_update().get_or_create(user=user, lesson=lesson)[0]


# ---------- Контент ----------

@extend_schema(summary='Уровни', responses={200: LevelSerializer(many=True)})
@api_view(['GET'])
def levels(request):
    return Response([level_data(lv) for lv in Level.objects.all()])


@extend_schema(summary='Темы уровня', responses={200: ModuleShortSerializer(many=True), 404: NOT_FOUND})
@api_view(['GET'])
def level_modules(request, code):
    level = get_object_or_404(Level, code=code.upper())
    return Response([module_short(m) for m in modules_with_content(level.modules.all())])


@extend_schema(summary='Весь контент уровня', responses={200: LevelContentSerializer, 404: NOT_FOUND})
@api_view(['GET'])
def level_content(request, code):
    """Весь контент уровня одним запросом — фронтенд грузит его при старте."""
    level = get_object_or_404(Level, code=code.upper())
    modules = modules_with_content(level.modules.all())
    return Response({'level': level_data(level), 'modules': [module_detail_data(m) for m in modules]})


@extend_schema(summary='Тема целиком', responses={200: ModuleDetailSerializer, 404: NOT_FOUND})
@api_view(['GET'])
def module_detail(request, pk):
    return Response(module_detail_data(get_module(pk)))


# ---------- Карточки ----------

def open_session(user):
    """Текущая незавершённая сессия карточек (ответы с перерывом меньше SESSION_GAP) или новая."""
    session = (
        CardSession.objects.select_for_update()
        .filter(user=user, finished_at__isnull=True)
        .order_by('-started_at')
        .first()
    )
    if session is not None:
        last = session.answers.order_by('-answered_at').values_list('answered_at', flat=True).first()
        if (last or session.started_at) >= timezone.now() - services.SESSION_GAP:
            return session
    return CardSession.objects.create(user=user)


@extend_schema(
    summary='Колода «Повторение»',
    parameters=[
        DEVICE_ID,
        OpenApiParameter('size', OpenApiTypes.INT, description='Размер колоды, 1–100 (по умолчанию REVIEW_SIZE)'),
    ],
    responses={200: ReviewCardSerializer(many=True), **USER_ERRORS},
)
@api_view(['GET'])
def cards_review(request):
    """Колода «Повторение» по SM-2: слова, срок которых пришёл (due_at ≤ сейчас), самые просроченные — первыми."""
    user = get_user(request)
    try:
        size = max(1, min(int(request.query_params.get('size', services.REVIEW_SIZE)), 100))
    except ValueError:
        raise ValidationError({'size': 'Нужно число'})
    deck = list(
        review_progress(user).filter(due_at__lte=timezone.now())
        .select_related('word').annotate(module_id=Min(
            'word__lesson_links__lesson__module_id',
            filter=Q(word__lesson_links__status='published', word__lesson_links__lesson__status='published'),
        ))
        .order_by('due_at', 'ease', 'word_id')[:size]
    )
    return Response([
        {'id': p.word_id, 'kz': p.word.kz, 'ru': p.word.ru, 'module_id': p.module_id, 'hard': services.is_hard(p),
         'due_at': p.due_at, 'interval_days': p.interval_days}
        for p in deck
    ])


@extend_schema(
    summary='Сколько слов ждёт повторения',
    description='due — к повторению сейчас; next_due_at — ближайший будущий срок, next_count — сколько слов наступает в тот же день.',
    parameters=[DEVICE_ID],
    responses={200: ReviewSummarySerializer, **USER_ERRORS},
)
@api_view(['GET'])
def cards_review_summary(request):
    user = get_user(request)
    now = timezone.now()
    qs = review_progress(user)
    upcoming = qs.filter(due_at__gt=now).order_by('due_at').values_list('due_at', flat=True).first()
    return Response({
        'due': qs.filter(due_at__lte=now).count(),
        'next_due_at': upcoming,
        # все слова того же календарного дня, а не только с тем же временем
        'next_count': qs.filter(due_at__gt=now, due_at__lt=srs.day_start(upcoming, 1)).count() if upcoming else 0,
        'total': qs.count(),
    })


def review_progress(user):
    """Прогресс по словам, которые сейчас есть хотя бы в одном опубликованном уроке опубликованной темы."""
    visible = LessonWord.objects.filter(
        word_id=OuterRef('word_id'), status='published',
        lesson__status='published', lesson__module__status='published',
    )
    return user.word_progress.filter(due_at__isnull=False).filter(Exists(visible))


@extend_schema(
    summary='Ответ по карточке',
    parameters=[DEVICE_ID],
    request=CardAnswerSerializer,
    responses={200: CardAnswerResponseSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['POST'])
@transaction.atomic
def cards_answer(request):
    user = get_user(request)
    data = validated(CardAnswerSerializer, request)
    word = get_object_or_404(DictionaryWord, pk=data['word_id'])
    result = data['result']

    wp, _ = UserWordProgress.objects.select_for_update().get_or_create(user=user, word=word)
    counter = 'learned_count' if result == CardResult.LEARNED else 'again_count'
    setattr(wp, counter, getattr(wp, counter) + 1)
    srs.schedule(wp, result)  # до last_result: SM-2 смотрит на предыдущий ответ
    wp.last_result = result
    wp.last_seen_at = timezone.now()
    wp.save()

    session = open_session(user)
    answer = CardAnswer.objects.create(session=session, word=word, result=result)
    gained = services.award(
        user, services.POINTS[result],
        PointTransaction.Reason.CARD_LEARNED if result == CardResult.LEARNED else PointTransaction.Reason.CARD_AGAIN,
        answer,
    )
    CardSession.objects.filter(pk=session.pk).update(
        cards_total=F('cards_total') + 1,
        points_earned=F('points_earned') + gained,
        **{counter: F(counter) + 1},
    )
    return Response({
        'gained': gained, 'points': user.points, 'learned': wp.learned_count, 'again': wp.again_count,
        'due_at': wp.due_at, 'interval_days': wp.interval_days,
    })


@extend_schema(
    summary='Колода пройдена',
    description='module_id — тема (баллы за первое/повторное прохождение); null или без поля — «Повторение».',
    parameters=[DEVICE_ID],
    request=CardCompleteSerializer,
    responses={200: CardCompleteResponseSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['POST'])
@transaction.atomic
def cards_complete(request):
    user = get_user(request)
    module_id = validated(CardCompleteSerializer, request).get('module_id')
    session = open_session(user)
    first = False

    if module_id is not None:
        module = get_module(module_id)
        lesson = lesson_with(module, 'words')
        lp = lesson_progress(user, lesson)
        first = lp.first_completed_at is None
        lp.cards_completions += 1
        if first:
            lp.first_completed_at = timezone.now()
        lp.save()
        session.mode, session.module, session.lesson = CardSession.Mode.TOPIC, module, lesson
    else:
        session.mode = CardSession.Mode.REVIEW

    gained = services.award(
        user, services.POINTS['topic_first' if first else 'topic_repeat'],
        PointTransaction.Reason.TOPIC_FIRST if first else PointTransaction.Reason.TOPIC_REPEAT,
        session,
    )
    session.refresh_from_db(fields=['cards_total', 'learned_count', 'again_count', 'points_earned'])
    session.points_earned += gained
    session.finished_at = timezone.now()
    session.save()
    return Response({'gained': gained, 'points': user.points, 'first': first})


# ---------- Темы ----------

@extend_schema(
    summary='Отправить тест темы',
    description='answers — индексы выбранных вариантов по порядку вопросов (null — без ответа). '
                'Баллы начисляются только за улучшение лучшего результата.',
    parameters=[DEVICE_ID],
    request=QuizSubmitSerializer,
    responses={200: QuizSubmitResponseSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['POST'])
@transaction.atomic
def quiz_submit(request, pk):
    user = get_user(request)
    module = get_module(pk)
    quiz = module_quiz(module)
    if quiz is None:
        raise NotFound('У темы нет теста')
    answers = validated(QuizSubmitSerializer, request)['answers']
    questions = list(quiz.questions.all())

    attempt = QuizAttempt.objects.create(user=user, quiz=quiz, total_count=len(questions))
    results, rows = [], []
    for i, q in enumerate(questions):
        options = list(q.options.all())
        correct_index = next((j for j, o in enumerate(options) if o.is_correct), None)
        chosen = answers[i] if i < len(answers) else None
        option = options[chosen] if chosen is not None and 0 <= chosen < len(options) else None
        is_correct = option is not None and option.is_correct
        rows.append(QuizAttemptAnswer(attempt=attempt, question=q, option=option, is_correct=is_correct))
        results.append({'question_id': q.id, 'correct_answer': correct_index, 'is_correct': is_correct})
    QuizAttemptAnswer.objects.bulk_create(rows)
    correct = sum(r['is_correct'] for r in results)

    lp = lesson_progress(user, quiz.lesson)
    gained = max(0, correct - lp.quiz_best) * services.POINTS['quiz_correct']
    lp.quiz_best = max(lp.quiz_best, correct)
    lp.save()

    attempt.correct_count, attempt.points_earned = correct, gained
    attempt.save(update_fields=['correct_count', 'points_earned'])
    services.award(user, gained, PointTransaction.Reason.QUIZ, attempt)
    return Response({
        'correct': correct, 'total': len(questions), 'best': lp.quiz_best,
        'gained': gained, 'points': user.points, 'results': results,
    })


@extend_schema(
    summary='Раздел темы прочитан',
    parameters=[DEVICE_ID],
    request=ReadSerializer,
    responses={200: OkSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['POST'])
@transaction.atomic
def topic_read(request):
    user = get_user(request)
    data = validated(ReadSerializer, request)
    module = get_module(data['module_id'])
    relation = {'words': 'words', 'grammar': 'grammar_rules', 'text': 'texts'}[data['section']]
    lp = lesson_progress(user, lesson_with(module, relation))
    setattr(lp, READ_FIELDS[data['section']], True)
    lp.save()
    return Response({'ok': True})


# ---------- Прогресс и рейтинг ----------

@extend_schema(
    methods=['GET'], summary='Прогресс пользователя', parameters=[DEVICE_ID],
    responses={200: ProgressSerializer, **USER_ERRORS},
)
@extend_schema(
    methods=['PATCH'], summary='Изменить имя или уровень', parameters=[DEVICE_ID],
    request=ProfileUpdateSerializer, responses={200: ProgressSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['GET', 'PATCH'])
def progress(request):
    """Формат повторяет состояние фронтенда (src/store/progress.jsx)."""
    user = get_user(request)

    if request.method == 'PATCH':
        data = validated(ProfileUpdateSerializer, request)
        if 'name' in data:
            user.display_name = data['name']
        if 'level' in data:
            user.current_level = get_object_or_404(Level, code=data['level'].upper())
        user.save(update_fields=['display_name', 'current_level'])

    quiz_best, reads, completed = {}, {}, set()
    for lp in user.lesson_progress.select_related('lesson'):
        mid = lp.lesson.module_id
        if lp.cards_completions:
            completed.add(mid)
        if lp.quiz_best:
            quiz_best[mid] = max(quiz_best.get(mid, 0), lp.quiz_best)
        r = reads.setdefault(mid, {'words': False, 'grammar': False, 'text': False})
        r['words'] |= lp.words_read
        r['grammar'] |= lp.grammar_read
        r['text'] |= lp.text_read
    reads = {mid: r for mid, r in reads.items() if any(r.values())}

    days = services.active_days(user)
    return Response({
        'name': user.display_name,
        'level': user.current_level.code if user.current_level else None,
        'points': user.points,
        'rank': services.rank_of(user.points),
        'streak': services.streak_of(days),
        'activeDays': days,
        'wordStats': {
            p.word_id: {'learned': p.learned_count, 'again': p.again_count} for p in user.word_progress.all()
        },
        'completedCardTopics': sorted(completed),
        'quizBest': quiz_best,
        'readTopics': reads,
    })


@extend_schema(
    summary='Сбросить прогресс', parameters=[DEVICE_ID], request=None,
    responses={200: OkSerializer, **USER_ERRORS},
)
@api_view(['POST'])
@transaction.atomic
def progress_reset(request):
    user = get_user(request)
    for related in (
        user.word_progress, user.lesson_progress, user.step_progress, user.card_sessions,
        user.quiz_attempts, user.point_transactions, user.activity_days,
    ):
        related.all().delete()
    user.points = 0
    user.save(update_fields=['points'])
    return Response({'ok': True})


LEADERBOARD_LIMIT = 100


def leaderboard_viewer(request):
    """Кто смотрит рейтинг: по токену или по X-Device-Id (не создаём пользователя устройства)."""
    user = token_user(request)
    if user is not None:
        return user
    device_id = request.headers.get('X-Device-Id', '').strip()[:64]
    return User.objects.filter(email=services.device_email(device_id)).first() if device_id else None


@extend_schema(
    summary='Рейтинг',
    description='Ученики по баллам (при равенстве — кто раньше зарегистрировался). '
                '`me` — место текущего пользователя в этом же рейтинге, даже если он не попал в `top`; '
                'null — пользователь не участвует (учитель, админ, другой регион или неизвестен).',
    parameters=[
        DEVICE_ID,
        OpenApiParameter('region', OpenApiTypes.STR, enum=Region.values, description='Только ученики этого региона'),
        OpenApiParameter('limit', OpenApiTypes.INT, description=f'Сколько строк в top, 1–{LEADERBOARD_LIMIT}, '
                                                                 f'по умолчанию {LEADERBOARD_LIMIT}'),
    ],
    responses={200: LeaderboardSerializer, **USER_ERRORS},
)
@api_view(['GET'])
def leaderboard(request):
    region = request.query_params.get('region', '').strip()
    if region and region not in Region.values:
        raise ValidationError({'region': 'Неизвестный регион'})
    try:
        limit = int(request.query_params.get('limit') or LEADERBOARD_LIMIT)
    except ValueError:
        raise ValidationError({'limit': 'Нужно число'})
    limit = max(1, min(limit, LEADERBOARD_LIMIT))

    pool = User.objects.filter(is_active=True, role=User.Role.STUDENT)
    if region:
        pool = pool.filter(region=region)
    viewer = leaderboard_viewer(request)
    top = pool.order_by('-points', 'date_joined', 'id')[:limit]

    me = None
    if viewer is not None and pool.filter(pk=viewer.pk).exists():
        ahead = pool.filter(
            Q(points__gt=viewer.points)
            | Q(points=viewer.points, date_joined__lt=viewer.date_joined)
            | Q(points=viewer.points, date_joined=viewer.date_joined, id__lt=viewer.id)
        ).count()
        me = {'place': ahead + 1, 'points': viewer.points, 'name': viewer.display_name or 'Аноним'}

    return Response({
        'region': region or None,
        'total': pool.count(),
        'top': [
            {'place': i + 1, 'name': u.display_name or 'Аноним', 'points': u.points,
             'region': u.region, 'region_label': u.get_region_display(), 'me': viewer is not None and u.pk == viewer.pk}
            for i, u in enumerate(top)
        ],
        'me': me,
    })
