"""Сериализаторы запросов и ответов API админ-панели — только для документации OpenAPI (Swagger).

panel_api.py читает request.data и собирает ответы словарями; классы здесь описывают те же
поля для drf-spectacular и в обработке запросов не участвуют. Префикс Panel — чтобы имена
схем не пересекались с публичным API (serializers.py).
"""

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse
from rest_framework import serializers

from .auth import DetailSerializer, OkSerializer  # noqa: F401 — реэкспорт для panel_api
from .models import Status
from .serializers import TextSerializer

BLOCKS = ['cards', 'grammar', 'text', 'quiz']
STATUSES = Status.values


# ---------- Общие ответы с ошибками ----------

ERRORS = {
    400: OpenApiResponse(OpenApiTypes.OBJECT, description='Ошибка в полях: {"<поле>": "сообщение"}'),
    401: OpenApiResponse(DetailSerializer, description='Нет токена или токен недействителен'),
    403: OpenApiResponse(DetailSerializer, description='Нет прав: роль не teacher / admin'),
    404: OpenApiResponse(DetailSerializer, description='Объект не найден'),
}


def errors(*codes):
    """Ответы с ошибками для responses=: errors(400, 404). 401 и 403 добавляются всегда."""
    return {c: ERRORS[c] for c in sorted({401, 403, *codes})}


# ---------- Уровни и модули ----------

class PanelLevelSerializer(serializers.Serializer):
    code = serializers.CharField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    is_published = serializers.BooleanField()
    module_count = serializers.IntegerField()


class PanelLevelCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=4, help_text='Например B2; приводится к верхнему регистру')
    title_kz = serializers.CharField()
    title_ru = serializers.CharField()
    description = serializers.CharField(required=False, allow_blank=True)


class PanelLevelUpdateSerializer(serializers.Serializer):
    title_kz = serializers.CharField(required=False)
    title_ru = serializers.CharField(required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    is_published = serializers.BooleanField(required=False)


class PanelLessonShortSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField(help_text='Например 3.1')
    letter = serializers.CharField(help_text='Буква урока в модуле: А, Ә, Б…')
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=STATUSES)
    blocks = serializers.ListField(child=serializers.ChoiceField(choices=BLOCKS), help_text='Блоки по порядку')


class PanelModuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.IntegerField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(allow_blank=True)
    emoji = serializers.CharField()
    color = serializers.CharField()
    status = serializers.ChoiceField(choices=STATUSES)
    lesson_count = serializers.IntegerField()
    word_count = serializers.IntegerField()
    grammar_title = serializers.CharField(allow_blank=True)
    lessons = PanelLessonShortSerializer(many=True)


class PanelLevelModulesSerializer(serializers.Serializer):
    level = PanelLevelSerializer()
    modules = PanelModuleSerializer(many=True)


class PanelModuleCreateSerializer(serializers.Serializer):
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(required=False, allow_blank=True)
    emoji = serializers.CharField(required=False, help_text='По умолчанию 📘')
    color = serializers.CharField(required=False, help_text='По умолчанию #8B5CF6')


class PanelModuleUpdateSerializer(serializers.Serializer):
    title_kz = serializers.CharField(required=False)
    title_ru = serializers.CharField(required=False, allow_blank=True)
    emoji = serializers.CharField(required=False)
    color = serializers.CharField(required=False)
    status = serializers.ChoiceField(choices=STATUSES, required=False)


class PanelIdsSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField(), help_text='id в новом порядке')


# ---------- Дашборд и поиск ----------

class PanelStatsSerializer(serializers.Serializer):
    modules = serializers.IntegerField()
    lessons = serializers.IntegerField()
    words = serializers.IntegerField()
    questions = serializers.IntegerField()


class PanelCoverageSerializer(PanelLevelSerializer):
    published_modules = serializers.IntegerField()


class PanelDraftSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title_kz = serializers.CharField()
    where = serializers.CharField(help_text='B2 · Модуль 3 · Урок А')
    status = serializers.ChoiceField(choices=STATUSES)


class PanelTopStudentSerializer(serializers.Serializer):
    name = serializers.CharField()
    points = serializers.IntegerField()


class PanelActivitySerializer(serializers.Serializer):
    students = serializers.IntegerField(help_text='Зарегистрированные ученики')
    anonymous = serializers.IntegerField(help_text='Анонимные пользователи устройств')
    active_today = serializers.IntegerField()
    active_week = serializers.IntegerField()
    top = PanelTopStudentSerializer(many=True)


class PanelRecentSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    action = serializers.CharField(help_text='Код действия из audit_log')
    action_label = serializers.CharField()
    entity_type = serializers.CharField()
    what = serializers.CharField()
    where = serializers.CharField(allow_blank=True)
    who = serializers.CharField()
    role = serializers.CharField(allow_blank=True)
    when = serializers.DateTimeField()


class PanelDashboardSerializer(serializers.Serializer):
    level = serializers.CharField()
    stats = PanelStatsSerializer()
    coverage = PanelCoverageSerializer(many=True)
    drafts = PanelDraftSerializer(many=True)
    activity = PanelActivitySerializer(required=False, help_text='Только для администратора')
    recent = PanelRecentSerializer(many=True, required=False, help_text='Журнал действий — только для администратора')


class PanelSearchLessonSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    where = serializers.CharField()


class PanelSearchWordSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    lesson_id = serializers.IntegerField()
    kz = serializers.CharField()
    ru = serializers.CharField()
    where = serializers.CharField()


class PanelSearchSerializer(serializers.Serializer):
    lessons = PanelSearchLessonSerializer(many=True)
    words = PanelSearchWordSerializer(many=True)


# ---------- Урок ----------

class ReadinessItemSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=['title_ru', 'cards', 'grammar', 'text', 'quiz'])
    ok = serializers.BooleanField()
    label = serializers.CharField()


class ReadinessSerializer(serializers.Serializer):
    items = ReadinessItemSerializer(many=True)
    ok = serializers.BooleanField(help_text='true — все пункты выполнены, урок можно публиковать')


class PublishRefusedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    readiness = ReadinessSerializer()


class PanelLessonModuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.IntegerField()
    title_kz = serializers.CharField()


class PanelLessonLevelSerializer(serializers.Serializer):
    code = serializers.CharField()
    title_kz = serializers.CharField()


class PanelBlockSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=BLOCKS)
    summary = serializers.CharField(help_text='Например «12 карточек»')


class PanelLessonDetailSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    letter = serializers.CharField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=STATUSES)
    blocks = PanelBlockSerializer(many=True)
    module = PanelLessonModuleSerializer()
    level = PanelLessonLevelSerializer()
    where = serializers.CharField()
    position = serializers.IntegerField(help_text='Позиция урока в модуле, с 0')
    positions = serializers.ListField(child=serializers.CharField(), help_text='Подписи позиций для выбора')
    readiness = ReadinessSerializer()
    updated_at = serializers.DateTimeField()


class PanelLessonHeadSerializer(PanelLessonShortSerializer):
    where = serializers.CharField()
    module_id = serializers.IntegerField()
    module_number = serializers.IntegerField()
    level_code = serializers.CharField()


class PanelLessonCreateSerializer(serializers.Serializer):
    title_kz = serializers.CharField(required=False, help_text='По умолчанию «Новый урок»')
    title_ru = serializers.CharField(required=False, allow_blank=True)


class PanelLessonUpdateSerializer(serializers.Serializer):
    title_kz = serializers.CharField(required=False)
    title_ru = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=STATUSES, required=False,
                                     help_text='published — только если урок готов к публикации')
    module_id = serializers.IntegerField(required=False, help_text='Перенести урок в другой модуль')
    position = serializers.IntegerField(required=False, help_text='Новая позиция в модуле, с 0')


class PanelBlockAddSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=BLOCKS)


class PanelBlocksReorderSerializer(serializers.Serializer):
    types = serializers.ListField(child=serializers.ChoiceField(choices=BLOCKS), help_text='Блоки в новом порядке')


# ---------- Карточки слов ----------

class PanelImageSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    url = serializers.CharField()


class PanelWordSerializer(serializers.Serializer):
    id = serializers.IntegerField(help_text='Карточка урока (lesson_words)')
    word_id = serializers.IntegerField(help_text='Слово в словаре (dictionary_words)')
    used_in = serializers.IntegerField(help_text='В скольких уроках есть это слово; правка меняет его везде')
    kz = serializers.CharField()
    ru = serializers.CharField()
    transcription = serializers.CharField(allow_blank=True)
    part_of_speech = serializers.CharField(allow_blank=True)
    example_kz = serializers.CharField(allow_blank=True)
    example_ru = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=STATUSES)
    image = PanelImageSerializer(allow_null=True)
    has_audio = serializers.BooleanField()


class PanelWordWriteSerializer(serializers.Serializer):
    kz = serializers.CharField()
    ru = serializers.CharField()
    transcription = serializers.CharField(required=False, allow_blank=True)
    part_of_speech = serializers.CharField(required=False, allow_blank=True)
    example_kz = serializers.CharField(required=False, allow_blank=True)
    example_ru = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=STATUSES, required=False)
    image_id = serializers.IntegerField(required=False, allow_null=True, help_text='id из POST /api/panel/media/; null — убрать')


class PanelLessonWordsSerializer(serializers.Serializer):
    lesson = PanelLessonHeadSerializer()
    words = PanelWordSerializer(many=True)


class PanelWordsBulkSerializer(serializers.Serializer):
    ids = serializers.ListField(child=serializers.IntegerField())
    action = serializers.ChoiceField(choices=['publish', 'delete'])


class PanelWordsImportSerializer(serializers.Serializer):
    csv = serializers.CharField(help_text='Строки kz;ru;part_of_speech;example_kz;example_ru')


class PanelCountSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    count = serializers.IntegerField()


class PanelMediaUploadSerializer(serializers.Serializer):
    file = serializers.FileField(help_text='Картинка (image/*)')


class PanelMediaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    url = serializers.CharField()


# ---------- Грамматика, текст, тест ----------

class PanelGrammarRowSerializer(serializers.Serializer):
    form = serializers.CharField(allow_blank=True)
    pattern = serializers.CharField(allow_blank=True)
    example = serializers.CharField(allow_blank=True)


class PanelGrammarExampleSerializer(serializers.Serializer):
    kz = serializers.CharField()
    ru = serializers.CharField(allow_blank=True)


class PanelGrammarSerializer(serializers.Serializer):
    title_kz = serializers.CharField(allow_blank=True)
    title_ru = serializers.CharField(allow_blank=True)
    explanation = serializers.CharField(allow_blank=True)
    table = PanelGrammarRowSerializer(many=True)
    examples = PanelGrammarExampleSerializer(many=True)


class PanelGrammarWriteSerializer(serializers.Serializer):
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(required=False, allow_blank=True)
    explanation = serializers.CharField(required=False, allow_blank=True)
    table = PanelGrammarRowSerializer(many=True, required=False, help_text='Пустые строки пропускаются')
    examples = PanelGrammarExampleSerializer(many=True, required=False, help_text='Примеры без kz пропускаются')


class PanelLessonGrammarSerializer(serializers.Serializer):
    lesson = PanelLessonHeadSerializer()
    grammar = PanelGrammarSerializer()


class PanelQuestionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    prompt = serializers.CharField()
    options = serializers.ListField(child=serializers.CharField())
    correct = serializers.IntegerField(allow_null=True, help_text='Индекс правильного варианта')


class PanelQuestionWriteSerializer(serializers.Serializer):
    prompt = serializers.CharField()
    options = serializers.ListField(child=serializers.CharField(), min_length=2)
    correct = serializers.IntegerField(help_text='Индекс правильного варианта')


class PanelTextQuizSerializer(serializers.Serializer):
    lesson = PanelLessonHeadSerializer()
    text = TextSerializer()
    questions = PanelQuestionSerializer(many=True)


class PanelTextQuizWriteSerializer(serializers.Serializer):
    text = TextSerializer(required=False, allow_null=True, help_text='Не передан — текст не меняется')
    questions = PanelQuestionWriteSerializer(many=True, required=False,
                                             help_text='Не передан — тест не меняется; передан — заменяет все вопросы')


# ---------- Пользователи и онлайн (только администратор) ----------

ADMIN_FORBIDDEN = OpenApiResponse(DetailSerializer, description='Нет прав: роль не admin')
ROLES = ['student', 'teacher', 'admin']


def admin_errors(*codes):
    """Как errors(), но 403 — «роль не admin»: разделы «Пользователи» и «Онлайн»."""
    return {**errors(*codes), 403: ADMIN_FORBIDDEN}


class PanelUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField(help_text='display_name, а если пусто — часть email до @')
    email = serializers.EmailField()
    role = serializers.ChoiceField(ROLES)
    level = serializers.CharField(allow_null=True, help_text='Код текущего уровня')
    points = serializers.IntegerField()
    region = serializers.CharField(allow_blank=True)
    region_label = serializers.CharField(allow_blank=True)
    last_seen_at = serializers.DateTimeField(allow_null=True)
    online = serializers.BooleanField(help_text='Был на сайте за последние 5 минут')
    is_active = serializers.BooleanField()
    date_joined = serializers.DateTimeField()


class PanelUserListSerializer(serializers.Serializer):
    count = serializers.IntegerField(help_text='Сколько аккаунтов подходит под фильтр')
    online = serializers.IntegerField(help_text='Сколько из них онлайн')
    results = PanelUserSerializer(many=True, help_text='Не больше 200 — пагинации пока нет')


class PanelUserHistorySerializer(serializers.Serializer):
    what = serializers.CharField()
    who = serializers.CharField()
    when = serializers.DateTimeField()


class PanelUserDetailSerializer(PanelUserSerializer):
    last_login = serializers.DateTimeField(allow_null=True)
    has_password = serializers.BooleanField(help_text='false — входит только через Google')
    active_days = serializers.IntegerField(help_text='Сколько дней занимался')
    last_active_day = serializers.DateField(allow_null=True)
    history = PanelUserHistorySerializer(many=True, help_text='Последние записи audit_log об этом пользователе')


class PanelRoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(ROLES)


class PanelOnlineUserSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    email = serializers.EmailField()
    role = serializers.ChoiceField(ROLES)
    level = serializers.CharField(allow_null=True)
    last_seen_at = serializers.DateTimeField()


class PanelOnlineSerializer(serializers.Serializer):
    minutes = serializers.IntegerField(help_text='Окно «онлайн» в минутах')
    count = serializers.IntegerField(help_text='Аккаунтов онлайн')
    anonymous = serializers.IntegerField(help_text='Плюс гостей без аккаунта (пользователи устройств)')
    by_role = serializers.DictField(child=serializers.IntegerField(), help_text='{student, teacher, admin}')
    users = PanelOnlineUserSerializer(many=True)
