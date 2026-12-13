"""Путь ученика по урокам уровня.

Шаг урока — включённый lesson_block (слова, карточки, грамматика, текст, тест) в порядке sort_order.
Пройденные шаги хранятся в user_step_progress, а статус урока вычисляется:

  locked       закрыт — предыдущий урок уровня не пройден;
  available    доступен — открыт, но ни один шаг не пройден;
  in_progress  в процессе — пройдена часть шагов;
  completed    пройден — пройдены все шаги.

Первый урок уровня доступен всегда, следующий — после прохождения текущего. Урок, в котором ученик
уже прошёл хотя бы шаг, не закрывается обратно (если учитель поменял порядок уроков). Учитель и админ
видят всё: у них нет закрытых уроков, видны и черновики.

Старые эндпоинты прогресса по темам (topics/read, cards/complete, quiz) работают как раньше,
пока фронтенд не переедет на уроки.
"""

from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from . import services
from .models import (
    GrammarRule,
    Lesson,
    LessonBlock,
    Level,
    Quiz,
    QuizQuestion,
    Status,
    Text,
    UserStepProgress,
    LessonWord,
)
from .serializers import (
    GrammarSerializer,
    LevelSerializer,
    QuestionSerializer,
    TextSerializer,
    WordSerializer,
    grammar_data,
    level_data,
    word_data,
)
from .views import DEVICE_ID, NOT_FOUND, USER_ERRORS, get_user

PUBLISHED = Status.PUBLISHED
LOCKED, AVAILABLE, IN_PROGRESS, COMPLETED = 'locked', 'available', 'in_progress', 'completed'
LESSON_STATUSES = {LOCKED: 'Закрыт', AVAILABLE: 'Доступен', IN_PROGRESS: 'В процессе', COMPLETED: 'Пройден'}
STEP_DONE, STEP_CURRENT, STEP_LOCKED = 'done', 'current', 'locked'
STEP_STATUSES = [STEP_DONE, STEP_CURRENT, STEP_LOCKED]


# =====================================================================
#  Вычисление статусов
# =====================================================================

def enabled_blocks():
    return Prefetch('blocks', LessonBlock.objects.filter(is_enabled=True).order_by('sort_order', 'id'))


def level_lessons(level, staff):
    """Уроки уровня по порядку прохождения: модули, затем уроки внутри модуля."""
    qs = Lesson.objects.filter(module__level=level).select_related('module').prefetch_related(enabled_blocks())
    if not staff:
        qs = qs.filter(status=PUBLISHED, module__status=PUBLISHED)
    return list(qs.order_by('module__sort_order', 'module__number', 'sort_order', 'id'))


def done_steps(user, lessons):
    """{lesson_block_id: completed_at} для этих уроков."""
    return dict(
        UserStepProgress.objects.filter(user=user, lesson_block__lesson__in=lessons)
        .values_list('lesson_block_id', 'completed_at')
    )


def lesson_statuses(lessons, done, staff):
    """{lesson_id: (статус, пройдено шагов)} — уроки передаются в порядке уровня."""
    result, previous_completed = {}, True
    for lesson in lessons:
        steps = list(lesson.blocks.all())
        n = sum(1 for b in steps if b.id in done)
        if not (previous_completed or staff or n):
            st = LOCKED
        elif n == len(steps):
            st = COMPLETED  # и урок без шагов: в нём нечего проходить, он не держит следующий
        elif n:
            st = IN_PROGRESS
        else:
            st = AVAILABLE
        result[lesson.id] = (st, n)
        previous_completed = st == COMPLETED
    return result


def steps_data(lesson, done, lesson_status):
    """Шаги урока: пройден / текущий (первый непройденный) / закрыт."""
    steps, current_found = [], lesson_status == LOCKED
    for block in lesson.blocks.all():
        if block.id in done:
            st = STEP_DONE
        elif not current_found:
            st, current_found = STEP_CURRENT, True
        else:
            st = STEP_LOCKED
        steps.append({
            'id': block.id,
            'type': block.block_type,
            'title': block.get_block_type_display(),
            'status': st,
            'completed_at': done.get(block.id),
        })
    return steps


def lesson_short(lesson, st, n):
    return {
        'id': lesson.id,
        'code': lesson.code,
        'title_kz': lesson.title_kz,
        'title_ru': lesson.title_ru,
        'status': st,
        'status_label': LESSON_STATUSES[st],
        'steps_total': len(lesson.blocks.all()),
        'steps_done': n,
        'is_draft': lesson.status != PUBLISHED or lesson.module.status != PUBLISHED,
    }


class LessonContext:
    """Урок вместе с соседями по уровню и пройденными шагами пользователя."""

    def __init__(self, user, pk):
        self.user = user
        self.staff = user.is_teacher
        lesson = get_object_or_404(Lesson.objects.select_related('module__level'), pk=pk)
        self.lessons = level_lessons(lesson.module.level, self.staff)
        self.lesson = next((l for l in self.lessons if l.id == lesson.id), None)
        if self.lesson is None:  # черновик — ученику не виден
            raise NotFound('Урок не найден')
        self.refresh()

    def refresh(self):
        self.done = done_steps(self.user, self.lessons)
        self.statuses = lesson_statuses(self.lessons, self.done, self.staff)

    @property
    def status(self):
        return self.statuses[self.lesson.id][0]

    def next_lesson(self):
        i = self.lessons.index(self.lesson)
        if i + 1 < len(self.lessons):
            nxt = self.lessons[i + 1]
            return lesson_short(nxt, *self.statuses[nxt.id])
        return None

    def summary(self):
        return {**lesson_short(self.lesson, *self.statuses[self.lesson.id]),
                'steps': steps_data(self.lesson, self.done, self.status)}


def lesson_content(lesson, staff):
    """Материал урока. Ученику — только опубликованное; правильные ответы теста не отдаём."""
    pub = (lambda qs: qs) if staff else (lambda qs: qs.filter(status=PUBLISHED))
    words = pub(LessonWord.objects.filter(lesson=lesson)).select_related('word').order_by('sort_order', 'id')
    rule = pub(GrammarRule.objects.filter(lesson=lesson)).order_by('sort_order', 'id') \
        .prefetch_related('table_rows', 'examples').first()
    text = pub(Text.objects.filter(lesson=lesson)).order_by('id').first()
    quiz = pub(Quiz.objects.filter(lesson=lesson)).order_by('id').prefetch_related(
        Prefetch('questions', QuizQuestion.objects.order_by('sort_order').prefetch_related('options'))).first()
    return {
        'words': [word_data(w, lesson.module_id) for w in words],
        'grammar': grammar_data(rule),
        'text': {'title': text.title, 'paragraphs': text.paragraphs} if text else {'title': '', 'paragraphs': []},
        'questions': [
            {'id': q.id, 'text': q.prompt, 'options': [o.text for o in q.options.all()]}
            for q in (quiz.questions.all() if quiz else [])
        ],
    }


# =====================================================================
#  Сериализаторы — только для документации OpenAPI
# =====================================================================

LESSON_STATUS_CHOICES = list(LESSON_STATUSES)


class PathLessonSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    code = serializers.CharField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(LESSON_STATUS_CHOICES, help_text='locked / available / in_progress / completed')
    status_label = serializers.CharField(help_text='Закрыт / Доступен / В процессе / Пройден')
    steps_total = serializers.IntegerField()
    steps_done = serializers.IntegerField()
    is_draft = serializers.BooleanField(help_text='Черновик — виден только учителю и админу')


class PathModuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.IntegerField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField()
    emoji = serializers.CharField(allow_blank=True)
    color = serializers.CharField()
    lessons = PathLessonSerializer(many=True)


class LevelPathSerializer(serializers.Serializer):
    level = LevelSerializer()
    lessons_total = serializers.IntegerField()
    lessons_completed = serializers.IntegerField()
    current_lesson_id = serializers.IntegerField(allow_null=True, help_text='Урок, с которого продолжать; null — всё пройдено')
    sees_everything = serializers.BooleanField(help_text='Учитель или админ: закрытых уроков нет')
    modules = PathModuleSerializer(many=True)


class StepSerializer(serializers.Serializer):
    id = serializers.IntegerField(help_text='id lesson_block — его передают в …/steps/{block_id}/complete/')
    type = serializers.ChoiceField(LessonBlock.Type.values)
    title = serializers.CharField()
    status = serializers.ChoiceField(STEP_STATUSES,
                                     help_text='done — пройден, current — следующий, locked — после предыдущих')
    completed_at = serializers.DateTimeField(allow_null=True)


class LessonSummarySerializer(PathLessonSerializer):
    steps = StepSerializer(many=True)


class LessonModuleSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.IntegerField()
    title_kz = serializers.CharField()
    title_ru = serializers.CharField()


class LessonDetailSerializer(LessonSummarySerializer):
    level = serializers.CharField(help_text='Код уровня')
    module = LessonModuleSerializer()
    words = WordSerializer(many=True)
    grammar = GrammarSerializer()
    text = TextSerializer()
    questions = QuestionSerializer(many=True, help_text='Без правильных ответов')
    next_lesson = PathLessonSerializer(allow_null=True)


class LessonLockedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    status = serializers.CharField(help_text='locked')


class StepCompleteResponseSerializer(serializers.Serializer):
    step = StepSerializer()
    lesson = LessonSummarySerializer()
    lesson_completed = serializers.BooleanField(help_text='true — этим шагом урок пройден')
    next_lesson = PathLessonSerializer(allow_null=True, help_text='Следующий урок уровня (после прохождения — открыт)')


class StepRefusedSerializer(serializers.Serializer):
    detail = serializers.CharField()
    step_id = serializers.IntegerField(required=False, help_text='Шаг, который нужно пройти раньше')


# =====================================================================
#  Эндпоинты
# =====================================================================

@extend_schema(
    tags=['path'], summary='Путь по урокам уровня',
    description='Модули и уроки уровня по порядку со статусом урока для текущего пользователя.',
    parameters=[DEVICE_ID],
    responses={200: LevelPathSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['GET'])
def level_path(request, code):
    user = get_user(request)
    level = get_object_or_404(Level, code=code.upper())
    staff = user.is_teacher
    lessons = level_lessons(level, staff)
    statuses = lesson_statuses(lessons, done_steps(user, lessons), staff)

    modules, current = [], None
    for lesson in lessons:
        st, n = statuses[lesson.id]
        if current is None and st in (AVAILABLE, IN_PROGRESS):
            current = lesson.id
        m = lesson.module
        if not modules or modules[-1]['id'] != m.id:
            modules.append({'id': m.id, 'number': m.number, 'title_kz': m.title_kz, 'title_ru': m.title_ru,
                            'emoji': m.emoji, 'color': m.color, 'lessons': []})
        modules[-1]['lessons'].append(lesson_short(lesson, st, n))
    return Response({
        'level': level_data(level),
        'lessons_total': len(lessons),
        'lessons_completed': sum(1 for st, _ in statuses.values() if st == COMPLETED),
        'current_lesson_id': current,
        'sees_everything': staff,
        'modules': modules,
    })


@extend_schema(
    tags=['path'], summary='Урок: шаги и материал',
    description='Закрытый урок ученику не отдаётся (403). Черновик ученику не виден (404).',
    parameters=[DEVICE_ID],
    responses={
        200: LessonDetailSerializer,
        403: OpenApiResponse(LessonLockedSerializer, description='Урок закрыт: предыдущий не пройден'),
        404: NOT_FOUND,
        **USER_ERRORS,
    },
)
@api_view(['GET'])
def lesson_detail(request, pk):
    ctx = LessonContext(get_user(request), pk)
    if ctx.status == LOCKED:
        return Response({'detail': 'Урок откроется после прохождения предыдущего.', 'status': LOCKED},
                        status=status.HTTP_403_FORBIDDEN)
    module = ctx.lesson.module
    return Response({
        **ctx.summary(),
        'level': module.level.code,
        'module': {'id': module.id, 'number': module.number, 'title_kz': module.title_kz, 'title_ru': module.title_ru},
        **lesson_content(ctx.lesson, ctx.staff),
        'next_lesson': ctx.next_lesson(),
    })


@extend_schema(
    tags=['path'], summary='Шаг урока пройден',
    description='Шаги проходятся по порядку: если предыдущий шаг не пройден или урок закрыт — 400. '
                'Повторный вызов для пройденного шага ничего не меняет.',
    parameters=[DEVICE_ID],
    request=None,
    responses={
        200: StepCompleteResponseSerializer,
        400: OpenApiResponse(StepRefusedSerializer, description='Предыдущий шаг не пройден или урок закрыт'),
        404: NOT_FOUND,
        401: USER_ERRORS[401],
    },
)
@api_view(['POST'])
@transaction.atomic
def step_complete(request, pk, block_id):
    ctx = LessonContext(get_user(request), pk)
    steps = list(ctx.lesson.blocks.all())
    block = next((b for b in steps if b.id == block_id), None)
    if block is None:
        raise NotFound('Шаг не найден в этом уроке')
    if ctx.status == LOCKED:
        return Response({'detail': 'Урок ещё закрыт: сначала пройдите предыдущий.'},
                        status=status.HTTP_400_BAD_REQUEST)

    before = steps[:steps.index(block)]
    missing = next((b for b in before if b.id not in ctx.done), None)
    if missing is not None:
        return Response({'detail': f'Сначала пройдите шаг «{missing.get_block_type_display()}».', 'step_id': missing.id},
                        status=status.HTTP_400_BAD_REQUEST)

    was_completed = ctx.status == COMPLETED
    UserStepProgress.objects.get_or_create(user=ctx.user, lesson_block=block)
    services.touch_activity(ctx.user)
    ctx.refresh()

    summary = ctx.summary()
    return Response({
        'step': next(s for s in summary['steps'] if s['id'] == block.id),
        'lesson': summary,
        'lesson_completed': ctx.status == COMPLETED and not was_completed,
        'next_lesson': ctx.next_lesson(),
    })
