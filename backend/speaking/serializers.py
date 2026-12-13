from django.conf import settings
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from learning.panel_serializers import PanelLessonHeadSerializer

from .models import CallReport, CallSession, Character, ScenarioStep, SpeakingScenario, VoiceConsent


SCENARIO_STATUSES = [('draft', 'Черновик'), ('published', 'Опубликован')]


class CharacterSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()

    class Meta:
        model = Character
        fields = ['id', 'name', 'description', 'avatar_url']

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_avatar_url(self, obj):
        return obj.avatar.file.url if obj.avatar_id and obj.avatar.file else None


# ---------------------------------------------------------------- ученик

class StudentStepSerializer(serializers.ModelSerializer):
    """Шаг для ученика — без эталона ответа."""
    type = serializers.CharField(source='step_type')
    audio_url = serializers.SerializerMethodField()

    class Meta:
        model = ScenarioStep
        fields = ['id', 'type', 'text_kz', 'text_ru', 'max_seconds', 'audio_url']

    @extend_schema_field(serializers.URLField(allow_null=True))
    def get_audio_url(self, obj):
        """Голос персонажа: аудио учителя или синтез (speaking/tts.py); нет — null, реплика только текстом."""
        voice = obj.voice
        return voice.file.url if voice else None


class StudentScenarioSerializer(serializers.ModelSerializer):
    lesson_id = serializers.IntegerField()
    character = CharacterSerializer(allow_null=True)
    steps = StudentStepSerializer(many=True)

    class Meta:
        model = SpeakingScenario
        fields = ['id', 'lesson_id', 'title', 'intro', 'character', 'steps']


class ConsentSerializer(serializers.Serializer):
    accepted = serializers.BooleanField()
    version = serializers.CharField()
    accepted_at = serializers.DateTimeField(allow_null=True)

    @staticmethod
    def for_user(user):
        c = VoiceConsent.active_for(user)
        return {'accepted': c is not None, 'version': settings.VOICE_CONSENT_VERSION,
                'accepted_at': c.accepted_at if c else None}


class CallCreateSerializer(serializers.Serializer):
    lesson_id = serializers.IntegerField()


class CallSessionSerializer(serializers.ModelSerializer):
    scenario = StudentScenarioSerializer()
    answered_step_ids = serializers.SerializerMethodField()

    class Meta:
        model = CallSession
        fields = ['id', 'status', 'started_at', 'finished_at', 'scenario', 'answered_step_ids']

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_answered_step_ids(self, obj):
        return sorted(a.step_id for a in obj.answers.all() if a.step_id)


class CallListSerializer(serializers.ModelSerializer):
    lesson_id = serializers.IntegerField(source='scenario.lesson_id')
    title = serializers.CharField(source='scenario.title')
    score = serializers.SerializerMethodField()

    class Meta:
        model = CallSession
        fields = ['id', 'lesson_id', 'title', 'status', 'started_at', 'finished_at', 'score']

    @extend_schema_field(serializers.IntegerField(allow_null=True))
    def get_score(self, obj):
        report = getattr(obj, 'report', None)
        return report.score if report else None


class AnswerUploadSerializer(serializers.Serializer):
    step_id = serializers.IntegerField()
    audio = serializers.FileField(help_text='запись ответа: webm/ogg/mp3/wav, не длиннее 60 с')
    duration_s = serializers.FloatField(required=False, min_value=0.1,
                                        help_text='длительность по данным браузера; для WAV считается на сервере')

    def validate_audio(self, f):
        if f.size > settings.CALL_MAX_AUDIO_MB * 2**20:
            raise serializers.ValidationError(f'Файл больше {settings.CALL_MAX_AUDIO_MB} МБ')
        if not f.size:
            raise serializers.ValidationError('Пустой файл')
        return f


class AnswerAcceptedSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    step_id = serializers.IntegerField()
    status = serializers.CharField(help_text='pending — в очереди проверки ИИ')
    duration_s = serializers.FloatField()


class HintSerializer(serializers.Serializer):
    code = serializers.CharField(help_text='letter:қ, missed_words, long_pause, slow, …')
    kind = serializers.ChoiceField(choices=[('fix', 'что исправить'), ('good', 'что получилось'), ('tip', 'общий совет')])
    text = serializers.CharField()
    count = serializers.IntegerField(required=False, help_text='в разборе звонка: в скольких ответах встретилась')
    title = serializers.CharField(required=False, help_text='в разборе звонка: заголовок («Звук «қ»», «Длинные паузы»)')


class PaceSerializer(serializers.Serializer):
    speech_s = serializers.FloatField(required=False)
    start_s = serializers.FloatField(required=False, allow_null=True, help_text='когда начали говорить')
    pauses = serializers.IntegerField(help_text='пауз от 0,5 с')
    longest_pause_s = serializers.FloatField()
    wpm = serializers.IntegerField(allow_null=True, help_text='слов в минуту')
    tempo = serializers.ChoiceField(choices=['slow', 'normal', 'fast'], allow_null=True, required=False)


class WordOpSerializer(serializers.Serializer):
    op = serializers.ChoiceField(choices=[('ok', 'совпало'), ('sub', 'другое слово'), ('del', 'пропущено'),
                                          ('ins', 'лишнее')])
    ref = serializers.CharField(allow_null=True)
    hyp = serializers.CharField(allow_null=True)


class LetterStatSerializer(serializers.Serializer):
    total = serializers.IntegerField()
    ok = serializers.IntegerField()
    score = serializers.IntegerField(required=False, help_text='средний балл звука 0…100 (фонемная модель)')


class LetterErrorSerializer(serializers.Serializer):
    letter = serializers.CharField()
    got = serializers.CharField(help_text='что прозвучало вместо буквы; пусто — пропущена')
    word = serializers.CharField()
    said = serializers.CharField()
    score = serializers.IntegerField(required=False, help_text='балл звука 0…100 (фонемная модель)')


class PhoneSerializer(serializers.Serializer):
    ipa = serializers.CharField(help_text='ожидаемый звук, МФА')
    letter = serializers.CharField(help_text='буква эталона')
    word = serializers.CharField()
    w = serializers.IntegerField(help_text='номер слова в эталоне без пунктуации')
    pos = serializers.IntegerField(help_text='номер буквы в слове')
    score = serializers.IntegerField(help_text='0…100: насколько звук похож на правильный')
    heard_letter = serializers.CharField(allow_null=True, required=False, help_text='что прозвучало вместо него')
    start = serializers.FloatField(required=False, help_text='секунды от начала речи')
    end = serializers.FloatField(required=False)


class ReviewErrorSerializer(serializers.Serializer):
    wrong = serializers.CharField(help_text='фрагмент ответа ученика')
    right = serializers.CharField(help_text='как правильно')
    why = serializers.CharField(help_text='объяснение по-русски')
    verified = serializers.BooleanField(allow_null=True, required=False,
                                        help_text='исправление проверено apertium-kaz; null — морфология недоступна')


class ReviewCheckerSerializer(serializers.Serializer):
    provider = serializers.CharField(help_text='local — модель на сервере Tildes, proxy — внешний прокси')
    model = serializers.CharField()
    morph = serializers.BooleanField(help_text='исправления проверены apertium-kaz')
    dropped = serializers.IntegerField(help_text='сколько исправлений модели отброшено проверкой')
    unknown_in_answer = serializers.ListField(child=serializers.CharField(),
                                              help_text='слова ответа, которых нет в словаре apertium-kaz')
    seconds = serializers.FloatField()


class ReviewSerializer(serializers.Serializer):
    grammar = serializers.IntegerField(help_text='0…100')
    vocabulary = serializers.IntegerField(help_text='0…100')
    corrected = serializers.CharField(help_text='как сказать правильно и естественно')
    errors = ReviewErrorSerializer(many=True)
    comment = serializers.CharField()
    checker = ReviewCheckerSerializer(required=False, help_text='кто проверял: модель и морфология')


class TurnSerializer(serializers.Serializer):
    step_id = serializers.IntegerField(allow_null=True)
    type = serializers.CharField()
    prompt_kz = serializers.CharField()
    prompt_ru = serializers.CharField()
    status = serializers.CharField(help_text='missed | pending | done | failed')
    transcript = serializers.CharField()
    score = serializers.IntegerField(allow_null=True)
    ok = serializers.BooleanField()
    error = serializers.CharField(help_text='failed: почему ответ не проверен — текст для ученика')
    examples = serializers.ListField(child=serializers.CharField(), required=False,
                                     help_text='для вопроса: примеры хороших ответов')
    hints = HintSerializer(many=True, help_text='3 подсказки по ответу')
    pace = PaceSerializer(required=False)
    words = WordOpSerializer(many=True, required=False, help_text='read_aloud: сравнение с эталоном по словам')
    letters = serializers.DictField(child=LetterStatSerializer(), required=False,
                                    help_text='read_aloud: казахские буквы эталона {буква: {total, ok}}')
    letter_errors = LetterErrorSerializer(many=True, required=False)
    cer = serializers.FloatField(required=False, help_text='read_aloud: доля ошибок по буквам')
    phones = PhoneSerializer(many=True, required=False, help_text='read_aloud: оценка каждого звука эталона')
    phones_score = serializers.IntegerField(required=False, help_text='read_aloud: средний балл звуков 0…100')
    review = ReviewSerializer(required=False, help_text='question: грамматика и лексика по проверке LLM')


class CallPaceSerializer(serializers.Serializer):
    wpm = serializers.IntegerField(allow_null=True, required=False, help_text='средний темп, слов в минуту')
    pauses = serializers.IntegerField(required=False)
    longest_pause_s = serializers.FloatField(required=False)
    speech_s = serializers.FloatField(required=False)


class SkillSerializer(serializers.Serializer):
    key = serializers.ChoiceField(choices=['vocabulary', 'grammar', 'pronunciation', 'reading', 'fluency', 'answers'])
    name = serializers.CharField()
    value = serializers.IntegerField(help_text='0…100')


class CallReportSerializer(serializers.ModelSerializer):
    call_id = serializers.UUIDField(source='session_id')
    character = CharacterSerializer(source='session.scenario.character', allow_null=True)
    skills = SkillSerializer(many=True, help_text='навыки по данным ИИ; навык без данных не приходит')
    turns = TurnSerializer(many=True)
    tips = HintSerializer(many=True, help_text='3 подсказки на весь звонок')
    sounds = serializers.DictField(child=LetterStatSerializer(), help_text='казахские звуки по всему звонку')
    pace = CallPaceSerializer()

    class Meta:
        model = CallReport
        fields = ['call_id', 'status', 'score', 'answered', 'total', 'character', 'skills', 'tips', 'sounds', 'pace',
                  'turns', 'ready_at']


# ---------------------------------------------------------------- учитель

class PanelStepSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False, help_text='есть — изменить шаг, нет — создать')
    type = serializers.ChoiceField(source='step_type', choices=ScenarioStep.Type.choices)
    text_ru = serializers.CharField(required=False, allow_blank=True, default='')
    expected_text = serializers.CharField(required=False, allow_blank=True, default='',
                                          help_text='эталон; для read_aloud по умолчанию — text_kz')
    example_answers = serializers.ListField(
        child=serializers.CharField(max_length=300, allow_blank=True), required=False, default=list, max_length=5,
        help_text='для question: примеры хороших ответов (до 5), ученик видит их в разборе')
    max_seconds = serializers.IntegerField(required=False, default=60, min_value=5, max_value=60)
    audio_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    tts_status = serializers.CharField(read_only=True, help_text='озвучка: "" — не нужна, pending | ready | failed')
    tts_error = serializers.CharField(read_only=True)
    voice_url = serializers.URLField(read_only=True, allow_null=True,
                                     help_text='что услышит ученик: аудио учителя или готовый синтез')

    class Meta:
        model = ScenarioStep
        fields = ['id', 'type', 'text_kz', 'text_ru', 'expected_text', 'example_answers', 'max_seconds', 'audio_id',
                  'tts_status', 'tts_error', 'voice_url']


class PanelScenarioSerializer(serializers.Serializer):
    lesson_id = serializers.IntegerField(read_only=True)
    lesson = PanelLessonHeadSerializer(read_only=True, help_text='где лежит урок — для хлебных крошек')
    exists = serializers.BooleanField(read_only=True)
    title = serializers.CharField(required=False, allow_blank=True, default='', max_length=200)
    intro = serializers.CharField(required=False, allow_blank=True, default='')
    character_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    status = serializers.ChoiceField(choices=SCENARIO_STATUSES, required=False, default='draft')
    updated_at = serializers.DateTimeField(read_only=True, allow_null=True)
    steps = PanelStepSerializer(many=True)
    characters = CharacterSerializer(many=True, read_only=True, help_text='из кого выбрать персонажа')

    def validate_character_id(self, value):
        if value is not None and not Character.objects.filter(pk=value).exists():
            raise serializers.ValidationError('Нет такого персонажа')
        return value

    def validate(self, data):
        if data.get('status') == 'published' and not data['steps']:
            raise serializers.ValidationError({'steps': 'В опубликованном сценарии нужен хотя бы один шаг'})
        if len(data['steps']) > 30:
            raise serializers.ValidationError({'steps': 'Не больше 30 шагов'})
        ids = [s['id'] for s in data['steps'] if s.get('id')]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError({'steps': 'Шаг повторяется'})
        return data


class PanelScenarioListSerializer(serializers.Serializer):
    lesson_id = serializers.IntegerField()
    lesson = PanelLessonHeadSerializer()
    title = serializers.CharField()
    status = serializers.ChoiceField(choices=SCENARIO_STATUSES)
    character = serializers.CharField(allow_null=True)
    steps = serializers.IntegerField()
    updated_at = serializers.DateTimeField()


class PanelAiCallSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    student = serializers.CharField()
    lesson = PanelLessonHeadSerializer()
    started_at = serializers.DateTimeField()
    call_status = serializers.CharField(help_text='active | finished')
    report_status = serializers.CharField(allow_null=True, help_text='pending | ready; null — звонок не завершён')
    score = serializers.IntegerField(allow_null=True)
    answers = serializers.IntegerField(help_text='записано ответов')
    total = serializers.IntegerField(help_text='реплик в сценарии')
    pending = serializers.IntegerField(help_text='ответов ещё в очереди ИИ')
    failed = serializers.IntegerField(help_text='ответов не проверено (failed)')
    error = serializers.CharField(help_text='причина первого непроверенного ответа')


class PanelAiGrammarSerializer(serializers.Serializer):
    checked = serializers.IntegerField(help_text='ответов на вопросы проверено LLM сегодня')
    local = serializers.IntegerField(help_text='из них локальной моделью на сервере Tildes')
    model = serializers.CharField(allow_null=True, help_text='последняя модель')
    morph = serializers.BooleanField(help_text='исправления проверялись apertium-kaz')
    dropped = serializers.IntegerField(help_text='исправлений модели отброшено apertium-kaz')


class PanelAiQueueSerializer(serializers.Serializer):
    pending = serializers.IntegerField(help_text='ответов в очереди сейчас')
    done_today = serializers.IntegerField()
    failed_today = serializers.IntegerField()
    avg_score_today = serializers.IntegerField(allow_null=True, help_text='средняя оценка звонков за сегодня')
    avg_check_s = serializers.FloatField(allow_null=True, help_text='среднее время проверки ответа, с')
    grammar = PanelAiGrammarSerializer(allow_null=True, help_text='проверка грамматики за сегодня; null — проверок не было')
    stuck = serializers.IntegerField(help_text='в очереди дольше 5 минут — воркер не запущен или не может отдать результат')
    calls = PanelAiCallSerializer(many=True, help_text='последние звонки')


# ---------------------------------------------------------------- прогресс речи (speaking/stats.py)

class ProgressWeekSerializer(serializers.Serializer):
    week_start = serializers.DateField(help_text='понедельник недели')
    calls = serializers.IntegerField()
    answers = serializers.IntegerField(help_text='проверенных ответов')
    wpm = serializers.IntegerField(allow_null=True, help_text='средний темп, слов в минуту; null — не говорил')
    speech_min = serializers.FloatField(help_text='минут речи')
    long_pauses_per_10 = serializers.FloatField(allow_null=True, help_text='пауз ≥ 1,5 с на 10 ответов')
    score = serializers.IntegerField(allow_null=True, help_text='средняя оценка звонков')


class ProgressCallSerializer(serializers.Serializer):
    call_id = serializers.UUIDField()
    lesson_id = serializers.IntegerField()
    title = serializers.CharField()
    date = serializers.DateTimeField()
    score = serializers.IntegerField(allow_null=True)
    skills = serializers.DictField(child=serializers.IntegerField(), help_text='{навык: 0…100}')


class ProgressSkillSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    value = serializers.IntegerField(help_text='среднее за последние 3 звонка')
    change = serializers.IntegerField(allow_null=True, help_text='к 3 предыдущим; null — звонков мало')
    calls = serializers.IntegerField()


class WeakSoundSerializer(serializers.Serializer):
    letter = serializers.CharField()
    total = serializers.IntegerField()
    ok = serializers.IntegerField()
    rate = serializers.IntegerField(help_text='% верных')


class WeakFixSerializer(serializers.Serializer):
    code = serializers.CharField()
    title = serializers.CharField()
    count = serializers.IntegerField()


class WeakGrammarSerializer(serializers.Serializer):
    wrong = serializers.CharField()
    right = serializers.CharField()
    why = serializers.CharField()
    date = serializers.DateTimeField()


class WeakSkillSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    value = serializers.IntegerField()


class WeakSpotsSerializer(serializers.Serializer):
    sounds = WeakSoundSerializer(many=True, help_text='звуки с наименьшей долей верных за 30 дней')
    fixes = WeakFixSerializer(many=True, help_text='частые подсказки «что исправить» за 30 дней')
    grammar = WeakGrammarSerializer(many=True, help_text='последние грамматические ошибки')
    skill = WeakSkillSerializer(allow_null=True, help_text='самый слабый навык')


class ProgressTotalsSerializer(serializers.Serializer):
    calls = serializers.IntegerField()
    answers = serializers.IntegerField()
    speech_min = serializers.FloatField()
    days = serializers.IntegerField(help_text='дней со звонками')


class SpeakingProgressSerializer(serializers.Serializer):
    weeks = ProgressWeekSerializer(many=True)
    calls = ProgressCallSerializer(many=True, help_text='последние звонки, от старого к новому')
    skills = ProgressSkillSerializer(many=True)
    weak = WeakSpotsSerializer()
    totals = ProgressTotalsSerializer(help_text='за период weeks')
