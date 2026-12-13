"""Озвучка вопросов персонажа заранее — при сохранении сценария, а не во время звонка.

    учитель: PUT /api/panel/lessons/{id}/scenario/ ──► queue_tts(шаги) ──► ai.synthesize_step (Redis, очередь ai)
    ai-service: mp3 ──► POST /api/internal/tts-results/<step_id>/ (X-Internal-Key) ──► media_files, step.tts_audio

Озвучиваются вопросы (question): реплику «прочитайте вслух» ученик читает сам, образец ему заранее не нужен.
Шаг с аудио, загруженным учителем, не синтезируется. Синтез заказывается, только если текст изменился
или прошлый синтез не удался; ответ для устаревшего текста отбрасывается.
"""
import base64
import binascii
import logging

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response

from learning import ai
from learning.ai import INTERNAL_KEY, check_internal_key
from learning.models import MediaFile

from .models import ScenarioStep

log = logging.getLogger(__name__)

TASK_NAME = 'ai.synthesize_step'
VOICED = {ScenarioStep.Type.QUESTION}
MAX_MP3_BYTES = 2 * 1024 * 1024


def needs_tts(step, force=False, retry_pending=False):
    """retry_pending — заказать и те, что «в очереди»: задача могла потеряться (воркер был остановлен)."""
    if step.step_type not in VOICED or step.audio_id or not step.text_kz.strip():
        return False
    if force:
        return True
    done = ('ready',) if retry_pending else ('pending', 'ready')
    return step.tts_text != step.text_kz or step.tts_status not in done


def queue_tts(steps, force=False, retry_pending=False):
    """Заказывает озвучку шагов, которым она нужна. Отправка — после коммита транзакции. → число заказанных."""
    todo = [st for st in steps if needs_tts(st, force, retry_pending)]
    for st in todo:
        st.tts_status, st.tts_text, st.tts_error = 'pending', st.text_kz, ''
        ScenarioStep.objects.filter(pk=st.pk).update(tts_status='pending', tts_text=st.text_kz, tts_error='')
    # шаг больше не озвучивается (стал read_aloud, учитель загрузил своё аудио) — статус убираем
    for st in steps:
        if st not in todo and st.tts_status == 'pending' and (st.step_type not in VOICED or st.audio_id):
            ScenarioStep.objects.filter(pk=st.pk).update(tts_status='')
    if todo:
        jobs = [(st.pk, st.text_kz) for st in todo]
        transaction.on_commit(lambda: _send(jobs))
    return len(todo)


def _send(jobs):
    for step_id, text in jobs:
        try:
            ai.celery_app().send_task(TASK_NAME, kwargs={'step_id': step_id, 'text': text}, queue=settings.AI_QUEUE)
        except Exception as e:  # Redis не запущен — звонок работает и без голоса
            log.warning('озвучка: не удалось отправить шаг %s: %s', step_id, e)
            ScenarioStep.objects.filter(pk=step_id, tts_status='pending', tts_text=text).update(
                tts_status='failed', tts_error='Очередь ИИ-сервиса недоступна — озвучка не заказана.')


def drop_tts_file(step):
    """Удаляет файл старой озвучки (строку media_files тоже: на неё ссылается только этот шаг)."""
    media = step.tts_audio
    if media is not None:
        step.tts_audio = None
        ScenarioStep.objects.filter(pk=step.pk).update(tts_audio=None)
        media.file.delete(save=False)
        media.delete()


class TtsResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[('done', 'Готово'), ('failed', 'Ошибка')])
    text = serializers.CharField(help_text='текст, который озвучен (сверяется с текущей репликой)')
    audio_b64 = serializers.CharField(required=False, allow_blank=True, default='', help_text='mp3 в base64')
    mime_type = serializers.CharField(required=False, default='audio/mpeg')
    duration_s = serializers.FloatField(required=False, allow_null=True, default=None)
    model = serializers.CharField(required=False, allow_blank=True, default='')
    error = serializers.CharField(required=False, allow_blank=True, default='')


class TtsAcceptedSerializer(serializers.Serializer):
    accepted = serializers.BooleanField(help_text='false — реплику уже изменили, озвучка устарела')
    tts_status = serializers.CharField()


@extend_schema(
    tags=['internal'], summary='Озвучка реплики от ИИ-сервиса',
    description='Вызывает только воркер ai-service. Озвучка устаревшего текста не сохраняется (accepted=false).',
    parameters=[INTERNAL_KEY], request=TtsResultSerializer,
    responses={200: TtsAcceptedSerializer, 403: OpenApiResponse(description='Неверный X-Internal-Key'),
               404: OpenApiResponse(description='Шаг удалён')},
)
@api_view(['POST'])
@parser_classes([JSONParser])
@transaction.atomic
def internal_tts_result(request, pk):
    check_internal_key(request)
    step = ScenarioStep.objects.select_for_update().filter(pk=pk).first()
    if step is None:
        raise NotFound('Шаг не найден')
    s = TtsResultSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    d = s.validated_data
    if d['text'] != step.text_kz or step.tts_text != step.text_kz or step.audio_id:
        return Response({'accepted': False, 'tts_status': step.tts_status})
    if d['status'] == 'failed':
        step.tts_status, step.tts_error = 'failed', (d['error'] or 'Синтез не удался')[:500]
        step.save(update_fields=['tts_status', 'tts_error'])
        return Response({'accepted': True, 'tts_status': step.tts_status})
    try:
        mp3 = base64.b64decode(d['audio_b64'], validate=True)
    except (binascii.Error, ValueError):
        raise ValidationError({'audio_b64': 'не base64'})
    if not mp3 or len(mp3) > MAX_MP3_BYTES:
        raise ValidationError({'audio_b64': f'пусто или больше {MAX_MP3_BYTES // 1024} КБ'})
    drop_tts_file(step)
    media = MediaFile(kind=MediaFile.Kind.AUDIO, mime_type=d['mime_type'], size_bytes=len(mp3),
                      duration_sec=round(d['duration_s'], 2) if d['duration_s'] else None)
    media.file.save(f'tts-step{step.pk}.mp3', ContentFile(mp3), save=False)
    media.save()
    step.tts_audio, step.tts_status, step.tts_error = media, 'ready', ''
    step.save(update_fields=['tts_audio', 'tts_status', 'tts_error'])
    return Response({'accepted': True, 'tts_status': step.tts_status})
