"""API учителя: сценарий звонка урока — GET/PUT /api/panel/lessons/{id}/scenario/,
список всех сценариев — GET /api/panel/scenarios/, очередь ИИ-проверки звонков — GET /api/panel/ai/.

PUT заменяет сценарий целиком: шаги с id изменяются, без id — создаются, не переданные — удаляются
(ответы учеников в прошлых звонках остаются, у них step = NULL). Изменения пишутся в audit_log.
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Avg, Count, Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from learning.models import AiAnswer, AuditLog, Lesson, MediaFile, Status
from learning.panel_api import audit, lesson_head, panel
from learning.panel_serializers import errors

from .models import CallAnswer, CallReport, CallSession, Character, ScenarioStep, SpeakingScenario
from .tts import drop_tts_file, queue_tts
from .serializers import CharacterSerializer, PanelAiQueueSerializer, PanelScenarioListSerializer, PanelScenarioSerializer

RECENT_CALLS = 20
STEP_PREFETCH = ('steps__audio', 'steps__tts_audio')


def scenario_data(lesson, scenario):
    characters = CharacterSerializer(Character.objects.select_related('avatar'), many=True).data
    head = lesson_head(lesson)
    if scenario is None:
        return {'lesson_id': lesson.id, 'lesson': head, 'exists': False, 'title': '', 'intro': '', 'character_id': None,
                'status': Status.DRAFT, 'updated_at': None, 'steps': [], 'characters': characters}
    return {
        'lesson_id': lesson.id, 'lesson': head, 'exists': True, 'title': scenario.title, 'intro': scenario.intro,
        'character_id': scenario.character_id, 'status': scenario.status, 'updated_at': scenario.updated_at,
        'characters': characters,
        'steps': [{'id': st.id, 'type': st.step_type, 'text_kz': st.text_kz, 'text_ru': st.text_ru,
                   'expected_text': st.expected_text, 'example_answers': st.example_answers,
                   'max_seconds': st.max_seconds, 'audio_id': st.audio_id,
                   'tts_status': st.tts_status, 'tts_error': st.tts_error,
                   'voice_url': st.voice.file.url if st.voice else None}
                  for st in scenario.steps.all()],
    }


@extend_schema(tags=['panel'], summary='Все сценарии звонков', responses={200: PanelScenarioListSerializer(many=True)})
@panel(['GET'])
def scenarios(request):
    qs = (SpeakingScenario.objects.select_related('lesson__module__level', 'character')
          .annotate(steps_count=Count('steps'))
          .order_by('lesson__module__level__sort_order', 'lesson__module__number', 'lesson__sort_order'))
    return Response([{
        'lesson_id': sc.lesson_id, 'lesson': lesson_head(sc.lesson), 'title': sc.title, 'status': sc.status,
        'character': sc.character.name if sc.character_id else None, 'steps': sc.steps_count,
        'updated_at': sc.updated_at,
    } for sc in qs])


@extend_schema(tags=['panel'], summary='Очередь ИИ-проверки звонков', responses={200: PanelAiQueueSerializer})
@panel(['GET'])
def ai_queue(request):
    """Сводка за сегодня и последние звонки: что в очереди, что проверено, где ошибки."""
    today = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    call_answers = AiAnswer.objects.filter(pk__in=CallAnswer.objects.exclude(ai_answer=None).values('ai_answer_id'))
    done_today = call_answers.filter(status=AiAnswer.State.DONE, completed_at__gte=today)
    durations = [(a.completed_at - a.created_at).total_seconds()
                 for a in done_today.only('created_at', 'completed_at')[:500]]
    # звонки, где ни один ответ не проверен, оценки не имеют — в среднюю не идут
    checkers = [r['review'].get('checker') or {} for r in done_today.values_list('result', flat=True)[:500]
                if isinstance(r, dict) and isinstance(r.get('review'), dict)]
    reports = (CallSession.objects.filter(report__status='ready', report__ready_at__gte=today)
               .filter(answers__ai_answer__status=AiAnswer.State.DONE).distinct())

    calls = (CallSession.objects.select_related('user', 'scenario__lesson__module__level', 'report')
             .annotate(pending=Count('answers', filter=Q(answers__ai_answer__status=AiAnswer.State.PENDING)),
                       failed=Count('answers', filter=Q(answers__ai_answer__status=AiAnswer.State.FAILED)),
                       answers_count=Count('answers'))
             .order_by('-started_at')[:RECENT_CALLS])
    rows = []
    for c in calls:
        report = getattr(c, 'report', None)
        error = ''
        if c.failed:
            error = (CallAnswer.objects.filter(session=c, ai_answer__status=AiAnswer.State.FAILED)
                     .values_list('ai_answer__error', flat=True).first() or '')
        rows.append({
            'id': c.id, 'student': c.user.display_name or 'Аноним', 'lesson': lesson_head(c.scenario.lesson),
            'started_at': c.started_at, 'call_status': c.status,
            'report_status': report.status if report else None,
            'score': report.score if report and c.failed < c.answers_count else None,
            'answers': c.answers_count, 'total': c.scenario.steps.count(), 'pending': c.pending, 'failed': c.failed,
            'error': error[:300],
        })
    return Response({
        'pending': call_answers.filter(status=AiAnswer.State.PENDING).count(),
        'done_today': done_today.count(),
        'failed_today': call_answers.filter(status=AiAnswer.State.FAILED, completed_at__gte=today).count(),
        'avg_score_today': (round(CallReport.objects.filter(session__in=reports).aggregate(v=Avg('score'))['v'])
                            if reports.exists() else None),
        'avg_check_s': round(sum(durations) / len(durations), 1) if durations else None,
        'grammar': {
            'checked': len(checkers),
            'local': sum(c.get('provider') == 'local' for c in checkers),
            'model': next((c['model'] for c in checkers if c.get('model')), None),
            'morph': any(c.get('morph') for c in checkers),
            'dropped': sum(int(c.get('dropped') or 0) for c in checkers),
        } if checkers else None,
        'stuck': call_answers.filter(status=AiAnswer.State.PENDING,
                                         created_at__lt=timezone.now() - timedelta(minutes=5)).count(),
        'calls': rows,
    })


@extend_schema(methods=['GET'], tags=['panel'], summary='Сценарий звонка урока',
               responses={200: PanelScenarioSerializer, **errors(404)})
@extend_schema(methods=['PUT'], tags=['panel'], summary='Сохранить сценарий звонка урока',
               request=PanelScenarioSerializer, responses={200: PanelScenarioSerializer, **errors(400, 404)})
@panel(['GET', 'PUT'], parsers=[JSONParser])
@transaction.atomic
def lesson_scenario(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related('module__level'), pk=pk)
    scenario = SpeakingScenario.objects.filter(lesson=lesson).prefetch_related(*STEP_PREFETCH).first()
    if request.method == 'GET':
        return Response(scenario_data(lesson, scenario))

    data = PanelScenarioSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    d = data.validated_data

    audio_ids = {st['audio_id'] for st in d['steps'] if st.get('audio_id')}
    if audio_ids - set(MediaFile.objects.filter(pk__in=audio_ids, kind=MediaFile.Kind.AUDIO).values_list('pk', flat=True)):
        raise ValidationError({'steps': 'audio_id должен ссылаться на аудиофайл из media_files'})

    created = scenario is None
    was_published = scenario is not None and scenario.status == Status.PUBLISHED
    if created:
        scenario = SpeakingScenario(lesson=lesson)
    scenario.title = d['title'].strip() or lesson.title_kz
    scenario.intro = d['intro'].strip()
    scenario.character = Character.objects.filter(pk=d['character_id']).first() if d['character_id'] else None
    scenario.status = d['status']
    scenario.updated_by = request.user
    scenario.save()

    existing = {st.id: st for st in scenario.steps.all()} if not created else {}
    unknown = {st['id'] for st in d['steps'] if st.get('id')} - set(existing)
    if unknown:
        raise ValidationError({'steps': f'Шаги {sorted(unknown)} не из этого сценария'})
    keep = []
    for order, st in enumerate(d['steps']):
        step = existing.get(st.get('id')) or ScenarioStep(scenario=scenario)
        step.sort_order = order
        step.step_type = st['step_type']
        step.text_kz = st['text_kz'].strip()
        step.text_ru = st['text_ru'].strip()
        step.expected_text = st['expected_text'].strip()
        examples = [a.strip() for a in st['example_answers'] if a.strip()]
        step.example_answers = examples if st['step_type'] == ScenarioStep.Type.QUESTION else []
        step.max_seconds = st['max_seconds']
        step.audio_id = st['audio_id']
        step.save()
        keep.append(step)
    removed = [sid for sid in existing if sid not in {st.id for st in keep}]
    for sid in removed:
        drop_tts_file(existing[sid])
    ScenarioStep.objects.filter(pk__in=removed).delete()
    # вопросы персонажа озвучиваются сразу, а не во время звонка (ai-service, задача ai.synthesize_step)
    voiced = queue_tts(keep)

    if created:
        action = AuditLog.Action.CREATE
    elif d['status'] == Status.PUBLISHED and not was_published:
        action = AuditLog.Action.PUBLISH
    else:
        action = AuditLog.Action.UPDATE
    audit(request, action, scenario, lesson=lesson.id, steps=len(keep), removed_steps=len(removed), tts_queued=voiced)
    scenario = SpeakingScenario.objects.prefetch_related(*STEP_PREFETCH).get(pk=scenario.pk)
    return Response(scenario_data(lesson, scenario))


@extend_schema(tags=['panel'], summary='Озвучить вопросы сценария заново',
               description='Заказывает синтез всех вопросов без аудио учителя, даже готовых '
                           '(например, после смены голоса TTS_MODEL). Обычно не нужно: при сохранении сценария '
                           'новые и изменённые вопросы озвучиваются сами.',
               request=None, responses={200: PanelScenarioSerializer, **errors(404)})
@panel(['POST'])
@transaction.atomic
def scenario_tts(request, pk):
    lesson = get_object_or_404(Lesson.objects.select_related('module__level'), pk=pk)
    scenario = get_object_or_404(SpeakingScenario.objects.prefetch_related(*STEP_PREFETCH), lesson=lesson)
    queued = queue_tts(list(scenario.steps.all()), force=True)
    audit(request, AuditLog.Action.UPDATE, scenario, lesson=lesson.id, tts_queued=queued)
    scenario = SpeakingScenario.objects.prefetch_related(*STEP_PREFETCH).get(pk=scenario.pk)
    return Response(scenario_data(lesson, scenario))
