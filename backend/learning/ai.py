"""Проверка ответов ИИ-сервисом через очередь Celery (брокер — Redis).

    ядро                                    Redis (очередь ai)            ai-service (воркер)
    POST /api/ai/answers/  ──► AiAnswer(pending) ──► ai.process_answer ──► распознать речь, сравнить с эталоном
    GET  /api/ai/answers/<id>/  ◄── AiAnswer(done|error) ◄── POST /api/internal/ai-results/<id>/ (X-Internal-Key)

Ядро не импортирует код ИИ-сервиса: задача отправляется по имени (send_task), её выполняет воркер
из ai-service/app/worker.py. Настройки — CELERY_BROKER_URL, AI_QUEUE, AI_INTERNAL_KEY в config/settings.py.
"""
import base64
import hmac
import logging
from functools import lru_cache

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, OpenApiTypes, extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from .models import AiAnswer
from .views import DEVICE_ID, NOT_FOUND, USER_ERRORS, get_user

log = logging.getLogger(__name__)

TASK_NAME = 'ai.process_answer'
RESULT_STATUSES = [('done', 'Проверен'), ('failed', 'Не проверен')]
LEGACY_STATUSES = {'error': 'failed'}  # воркер до 2026-12 присылал error


@lru_cache(maxsize=1)
def celery_app():
    # импорт здесь: без запущенного Redis и без celery остальной сайт работает как раньше
    from celery import Celery
    return Celery('tildes-core', broker=settings.CELERY_BROKER_URL)


def send_to_ai(answer, audio=None, max_audio_s=None, task=None, prompt=None):
    """Кладёт задачу ai.process_answer в очередь. Брокер недоступен — ответ помечается ошибкой."""
    kwargs = {
        'answer_id': str(answer.id),
        'kind': answer.kind,
        'expected_text': answer.expected_text,
        'text': answer.answer_text or None,
        'audio_b64': base64.b64encode(audio).decode() if audio else None,
    }
    if max_audio_s:
        kwargs['max_audio_s'] = max_audio_s  # воркер проверит длину записи сам
    if task:
        kwargs['task'] = task  # read_aloud — сравнение с эталоном по словам и буквам; question — свободный ответ
    if prompt:
        kwargs['prompt'] = prompt  # текст вопроса: по нему LLM проверяет грамматику и лексику ответа
    try:
        celery_app().send_task(TASK_NAME, kwargs=kwargs, queue=settings.AI_QUEUE, task_id=str(answer.id))
    except Exception as e:  # Redis не запущен, celery не установлен…
        log.warning('ИИ: не удалось отправить задачу %s: %s', answer.id, e)
        AiAnswer.objects.filter(pk=answer.pk, status=AiAnswer.State.PENDING).update(
            status=AiAnswer.State.FAILED, completed_at=timezone.now(),
            error='Сервис проверки сейчас недоступен — ответ не проверен. Попробуйте позже.',
            result={'error_code': 'queue_unavailable', 'error_detail': str(e)[:500]})


def submit_answer(user, expected_text, *, audio=None, text='', max_audio_s=None, task=None, prompt=None):
    """Создаёт ответ на проверку и после коммита транзакции отправляет его в очередь."""
    answer = AiAnswer.objects.create(
        user=user, kind=AiAnswer.Kind.SPEECH if audio else AiAnswer.Kind.TEXT,
        expected_text=expected_text, answer_text=text)
    transaction.on_commit(lambda: send_to_ai(answer, audio, max_audio_s, task, prompt))
    return answer


# ---------------------------------------------------------------- сериализаторы

class AiAnswerSerializer(serializers.ModelSerializer):
    class Meta:
        model = AiAnswer
        fields = ['id', 'kind', 'status', 'expected_text', 'answer_text', 'transcript', 'score', 'result',
                  'error', 'created_at', 'completed_at']


class AiAnswerCreateSerializer(serializers.Serializer):
    expected_text = serializers.CharField(max_length=2000, help_text='эталон: что ученик должен был сказать/написать')
    audio = serializers.FileField(required=False, help_text='запись ответа (wav, webm, ogg, mp3…)')
    text = serializers.CharField(required=False, allow_blank=True, max_length=2000, help_text='письменный ответ')

    def validate(self, data):
        if not data.get('audio') and not data.get('text', '').strip():
            raise serializers.ValidationError('Нужен audio или text')
        audio = data.get('audio')
        if audio and audio.size > settings.AI_MAX_AUDIO_MB * 2**20:
            raise serializers.ValidationError({'audio': f'Файл больше {settings.AI_MAX_AUDIO_MB} МБ'})
        return data


class AiResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=RESULT_STATUSES + [(k, k) for k in LEGACY_STATUSES])
    transcript = serializers.CharField(required=False, allow_blank=True, default='')
    score = serializers.FloatField(required=False, allow_null=True, min_value=0, max_value=1, default=None)
    result = serializers.JSONField(required=False, default=dict)
    error = serializers.CharField(required=False, allow_blank=True, default='')


# ---------------------------------------------------------------- API

@extend_schema(
    tags=['ai'],
    summary='Отправить ответ на проверку ИИ',
    description='Создаёт задачу ai.process_answer в очереди ИИ-сервиса и сразу возвращает её со статусом '
                '`pending`. Результат — GET /api/ai/answers/{id}/. Устный ответ — multipart с полем audio, '
                'письменный — поле text.',
    parameters=[DEVICE_ID],
    request={'multipart/form-data': AiAnswerCreateSerializer, 'application/json': AiAnswerCreateSerializer},
    responses={202: AiAnswerSerializer, **USER_ERRORS},
)
@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def answer_create(request):
    user = get_user(request)
    s = AiAnswerCreateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    audio = s.validated_data.get('audio')
    with transaction.atomic():
        answer = submit_answer(user, s.validated_data['expected_text'].strip(),
                               audio=audio.read() if audio else None,
                               text=s.validated_data.get('text', '').strip())
    answer.refresh_from_db()  # send_to_ai мог пометить ошибкой
    return Response(AiAnswerSerializer(answer).data, status=status.HTTP_202_ACCEPTED)


@extend_schema(
    tags=['ai'],
    summary='Статус и результат проверки',
    parameters=[DEVICE_ID],
    responses={200: AiAnswerSerializer, 404: NOT_FOUND, **USER_ERRORS},
)
@api_view(['GET'])
def answer_detail(request, pk):
    answer = AiAnswer.objects.filter(pk=pk, user=get_user(request)).first()
    if answer is None:
        raise NotFound('Ответ не найден')
    return Response(AiAnswerSerializer(answer).data)


INTERNAL_KEY = OpenApiParameter('X-Internal-Key', OpenApiTypes.STR, OpenApiParameter.HEADER, required=True,
                                description='общий секрет ядра и ИИ-сервиса (AI_INTERNAL_KEY)')


def check_internal_key(request):
    key = settings.AI_INTERNAL_KEY
    given = request.headers.get('X-Internal-Key', '')
    if not key or not hmac.compare_digest(given.encode(), key.encode()):
        raise PermissionDenied('Неверный X-Internal-Key')


@extend_schema(
    tags=['internal'],
    summary='Результат проверки от ИИ-сервиса',
    description='Вызывает только воркер ai-service. Повторная доставка уже проверенного ответа ничего не меняет.',
    parameters=[INTERNAL_KEY],
    request=AiResultSerializer,
    responses={200: AiAnswerSerializer, 403: OpenApiResponse(description='Неверный X-Internal-Key'), 404: NOT_FOUND},
)
@api_view(['POST'])
@parser_classes([JSONParser])
@transaction.atomic
def internal_result(request, pk):
    check_internal_key(request)
    answer = AiAnswer.objects.select_for_update().filter(pk=pk).first()
    if answer is None:
        raise NotFound('Ответ не найден')
    s = AiResultSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    if answer.status == AiAnswer.State.PENDING:
        d = s.validated_data
        answer.status = LEGACY_STATUSES.get(d['status'], d['status'])
        answer.transcript = d['transcript']
        answer.score = d['score'] if d['status'] == AiAnswer.State.DONE else None
        answer.result = d['result']
        answer.error = d['error'][:2000]
        answer.completed_at = timezone.now()
        answer.save()
    return Response(AiAnswerSerializer(answer).data)
