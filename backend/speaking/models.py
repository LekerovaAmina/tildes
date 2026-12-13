"""Разговорная практика: «звонок» с персонажем по сценарию урока (8 таблиц).

  • Контент (учитель) — characters, speaking_scenarios (один на урок), scenario_steps (read_aloud / question)
  • Звонки (ученик) — call_sessions, call_answers (аудио ответа → проверка ИИ), call_reports
  • Согласие на запись голоса — voice_consents
  • Прогресс речи по дням — user_daily_stats (speaking/stats.py)

Вопросы персонажа озвучиваются заранее: при сохранении сценария ядро ставит задачу ai.synthesize_step
(speaking/tts.py), mp3 приходит обратно и сохраняется в media_files (scenario_steps.tts_audio).

Аудио ответа проверяет ИИ-сервис через очередь (learning/ai.py → ai.process_answer): call_answers
ссылается на ai_answers. Файлы записей старше CALL_AUDIO_RETENTION_DAYS (90) удаляет
команда purge_call_audio; строки ответов и оценки остаются.
"""
import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone

from learning.models import AiAnswer, Lesson, MediaFile, Status, User


class Character(models.Model):
    """Персонаж-собеседник, который «звонит» ученику."""

    name = models.CharField('Имя', max_length=80)
    description = models.CharField('Кто это', max_length=300, blank=True)
    avatar = models.ForeignKey(MediaFile, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                               verbose_name='Аватар')
    created_at = models.DateTimeField('Создан', auto_now_add=True)

    class Meta:
        db_table = 'characters'
        ordering = ['name']
        verbose_name = 'Персонаж'
        verbose_name_plural = 'Персонажи'

    def __str__(self):
        return self.name


class SpeakingScenario(models.Model):
    """Сценарий звонка урока. Ученик видит только опубликованный."""

    lesson = models.OneToOneField(Lesson, on_delete=models.CASCADE, related_name='speaking_scenario',
                                  verbose_name='Урок')
    character = models.ForeignKey(Character, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name='scenarios', verbose_name='Персонаж')
    title = models.CharField('Название', max_length=200, blank=True)
    intro = models.TextField('Вступление', blank=True)
    status = models.CharField('Статус', max_length=10, choices=Status.choices, default=Status.DRAFT)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                                   db_column='updated_by', verbose_name='Изменил')
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    updated_at = models.DateTimeField('Изменён', auto_now=True)

    class Meta:
        db_table = 'speaking_scenarios'
        verbose_name = 'Сценарий звонка'
        verbose_name_plural = 'Сценарии звонков'

    def __str__(self):
        return self.title or f'Сценарий урока {self.lesson_id}'


class ScenarioStep(models.Model):
    class Type(models.TextChoices):
        READ_ALOUD = 'read_aloud', 'Прочитать вслух'
        QUESTION = 'question', 'Ответить на вопрос'

    scenario = models.ForeignKey(SpeakingScenario, on_delete=models.CASCADE, related_name='steps',
                                 verbose_name='Сценарий')
    sort_order = models.PositiveSmallIntegerField('Порядок', default=0)
    step_type = models.CharField('Тип', max_length=12, choices=Type.choices)
    text_kz = models.TextField('Реплика / текст (каз.)')  # read_aloud — что прочитать, question — вопрос
    text_ru = models.TextField('Перевод', blank=True)
    # эталон для оценки read_aloud (по умолчанию — text_kz)
    expected_text = models.TextField('Эталон ответа', blank=True)
    # question: примеры хороших ответов — ученик видит их в разборе звонка
    example_answers = models.JSONField('Примеры ответов', default=list, blank=True)
    max_seconds = models.PositiveSmallIntegerField('Длина ответа, с', default=60)
    audio = models.ForeignKey(MediaFile, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                              verbose_name='Озвучка реплики')  # загружена учителем — важнее синтеза
    # синтез речи (ai-service, app/tts.py): для какого текста, статус, файл
    tts_status = models.CharField('Синтез: статус', max_length=8, blank=True,
                                  choices=[('pending', 'В очереди'), ('ready', 'Готово'), ('failed', 'Ошибка')])
    tts_text = models.TextField('Синтез: текст', blank=True)  # text_kz, по которому заказан/сделан синтез
    tts_audio = models.ForeignKey(MediaFile, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                                  verbose_name='Синтезированная озвучка')
    tts_error = models.CharField('Синтез: ошибка', max_length=500, blank=True)

    class Meta:
        db_table = 'scenario_steps'
        ordering = ['sort_order', 'id']
        verbose_name = 'Шаг сценария'
        verbose_name_plural = 'Шаги сценария'

    def __str__(self):
        return f'{self.get_step_type_display()}: {self.text_kz[:40]}'

    @property
    def voice(self):
        """Озвучка для ученика: загруженная учителем или готовый синтез текущего текста; иначе None."""
        if self.audio_id and self.audio.file:
            return self.audio
        if self.tts_status == 'ready' and self.tts_audio_id and self.tts_text == self.text_kz:
            return self.tts_audio
        return None

    @property
    def reference(self):
        if self.step_type == self.Type.READ_ALOUD:
            return self.expected_text or self.text_kz
        return self.expected_text


class CallSession(models.Model):
    class State(models.TextChoices):
        ACTIVE = 'active', 'Идёт'
        FINISHED = 'finished', 'Завершён'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='call_sessions')
    scenario = models.ForeignKey(SpeakingScenario, on_delete=models.CASCADE, related_name='calls',
                                 verbose_name='Сценарий')
    status = models.CharField('Статус', max_length=10, choices=State.choices, default=State.ACTIVE)
    started_at = models.DateTimeField('Начат', default=timezone.now)
    finished_at = models.DateTimeField('Завершён', null=True, blank=True)

    class Meta:
        db_table = 'call_sessions'
        ordering = ['-started_at']
        indexes = [models.Index(fields=['user', '-started_at'], name='call_sessions_user_idx')]
        verbose_name = 'Звонок'
        verbose_name_plural = 'Звонки'

    def __str__(self):
        return f'{self.user} · {self.scenario}'


def answer_upload_to(instance, filename):
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else 'bin')[:5].lower()
    return f'calls/{timezone.now():%Y/%m}/{uuid.uuid4().hex}.{ext}'  # имя не угадать по ученику/звонку


class CallAnswer(models.Model):
    """Запись ответа на шаг сценария. Повторная запись того же шага заменяет предыдущую."""

    session = models.ForeignKey(CallSession, on_delete=models.CASCADE, related_name='answers', verbose_name='Звонок')
    # SET_NULL: учитель может убрать шаг из сценария, а ответы и оценки в старых звонках остаются
    step = models.ForeignKey(ScenarioStep, null=True, on_delete=models.SET_NULL, related_name='+', verbose_name='Шаг')
    step_type = models.CharField('Тип шага', max_length=12, choices=ScenarioStep.Type.choices)
    prompt_kz = models.TextField('Реплика шага')  # снимок на момент ответа
    audio = models.FileField('Аудио', upload_to=answer_upload_to, max_length=255, blank=True)
    mime_type = models.CharField('MIME-тип', max_length=100, blank=True)
    size_bytes = models.PositiveIntegerField('Размер, байт', default=0)
    duration_sec = models.DecimalField('Длительность, с', max_digits=5, decimal_places=2)
    ai_answer = models.OneToOneField(AiAnswer, null=True, blank=True, on_delete=models.SET_NULL, related_name='+',
                                     verbose_name='Проверка ИИ')
    created_at = models.DateTimeField('Записан', default=timezone.now)
    audio_deleted_at = models.DateTimeField('Аудио удалено', null=True, blank=True)

    class Meta:
        db_table = 'call_answers'
        ordering = ['created_at']
        constraints = [models.UniqueConstraint(fields=['session', 'step'], name='call_answers_session_step_uniq')]
        indexes = [models.Index(fields=['created_at'], name='call_answers_created_idx')]
        verbose_name = 'Ответ в звонке'
        verbose_name_plural = 'Ответы в звонках'

    def delete_audio(self):
        """Удаляет файл записи, строку и оценку оставляет."""
        if self.audio:
            self.audio.delete(save=False)
        self.audio = ''
        self.audio_deleted_at = timezone.now()
        self.save(update_fields=['audio', 'audio_deleted_at'])


class CallReport(models.Model):
    """Разбор звонка. pending — ещё не все ответы проверены ИИ."""

    class State(models.TextChoices):
        PENDING = 'pending', 'Готовится'
        READY = 'ready', 'Готов'

    session = models.OneToOneField(CallSession, on_delete=models.CASCADE, related_name='report',
                                   verbose_name='Звонок')
    status = models.CharField('Статус', max_length=8, choices=State.choices, default=State.PENDING)
    score = models.PositiveSmallIntegerField('Оценка 0…100', null=True, blank=True)
    answered = models.PositiveSmallIntegerField('Отвечено шагов', default=0)
    total = models.PositiveSmallIntegerField('Шагов в сценарии', default=0)
    turns = models.JSONField('Разбор по шагам', default=list, blank=True)
    # по всему звонку, из результатов ИИ-воркера: 3 подсказки, казахские звуки {буква: {total, ok}}, темп
    tips = models.JSONField('Подсказки', default=list, blank=True)
    sounds = models.JSONField('Звуки', default=dict, blank=True)
    pace = models.JSONField('Темп и паузы', default=dict, blank=True)
    skills = models.JSONField('Навыки', default=list, blank=True)  # [{key, name, value 0…100}]
    created_at = models.DateTimeField('Создан', auto_now_add=True)
    ready_at = models.DateTimeField('Готов', null=True, blank=True)

    class Meta:
        db_table = 'call_reports'
        verbose_name = 'Разбор звонка'
        verbose_name_plural = 'Разборы звонков'


class UserDailyStats(models.Model):
    """Речь ученика за день — для отчёта о прогрессе (speaking/stats.py). Пересчитывается целиком из готовых
    разборов звонков этого дня, когда очередной разбор готов: строку можно удалить и собрать заново
    (manage.py rebuild_daily_stats). День — по времени начала звонка (TIME_ZONE сервера)."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='daily_stats')
    day = models.DateField('День')
    calls = models.PositiveSmallIntegerField('Звонков', default=0)
    answers = models.PositiveSmallIntegerField('Проверенных ответов', default=0)
    missed = models.PositiveSmallIntegerField('Пропущенных шагов', default=0)
    words = models.PositiveIntegerField('Сказано слов', default=0)
    speech_s = models.FloatField('Речи, с', default=0)
    # темп: сумма и число значений «слов в минуту» по ответам — средний темп дня = wpm_sum / wpm_n
    wpm_sum = models.FloatField(default=0)
    wpm_n = models.PositiveSmallIntegerField(default=0)
    pauses = models.PositiveSmallIntegerField('Пауз ≥ 0,5 с', default=0)
    long_pauses = models.PositiveSmallIntegerField('Пауз ≥ 1,5 с', default=0)
    score_sum = models.PositiveIntegerField(default=0)  # сумма оценок звонков 0…100
    skills = models.JSONField('Навыки', default=dict, blank=True)  # {key: [сумма, звонков]}
    sounds = models.JSONField('Казахские звуки', default=dict, blank=True)  # {буква: {total, ok}}
    fixes = models.JSONField('Что исправить', default=dict, blank=True)  # {код подсказки: сколько раз}
    grammar_errors = models.PositiveSmallIntegerField('Грамматических ошибок', default=0)
    updated_at = models.DateTimeField('Обновлено', auto_now=True)

    class Meta:
        db_table = 'user_daily_stats'
        ordering = ['-day']
        constraints = [models.UniqueConstraint(fields=['user', 'day'], name='user_daily_stats_uniq')]
        verbose_name = 'Статистика за день'
        verbose_name_plural = 'Статистика по дням'

    def __str__(self):
        return f'{self.user_id} {self.day}'


class VoiceConsent(models.Model):
    """Согласие ученика на запись и обработку голоса. Действует последнее неотозванное текущей версии."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='voice_consents')
    version = models.CharField('Версия текста', max_length=20)
    accepted_at = models.DateTimeField('Дано', default=timezone.now)
    revoked_at = models.DateTimeField('Отозвано', null=True, blank=True)
    ip = models.GenericIPAddressField('IP', null=True, blank=True)
    user_agent = models.CharField('Браузер', max_length=300, blank=True)

    class Meta:
        db_table = 'voice_consents'
        ordering = ['-accepted_at']
        indexes = [models.Index(fields=['user', '-accepted_at'], name='voice_consents_user_idx')]
        verbose_name = 'Согласие на запись голоса'
        verbose_name_plural = 'Согласия на запись голоса'

    @classmethod
    def active_for(cls, user):
        return cls.objects.filter(user=user, version=settings.VOICE_CONSENT_VERSION, revoked_at__isnull=True).first()
