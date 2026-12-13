"""API ученика: согласие на запись голоса, сценарий урока, звонок, ответы, завершение, разбор,
отчёт о прогрессе речи (speaking/stats.py).

Пользователь — как во всём API: Authorization: Token <key> или X-Device-Id (learning/views.get_user).
Записывать голос можно только с действующим согласием (voice_consents), иначе 403 code=consent_required.
"""
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from learning.models import Status
from learning.views import DEVICE_ID, NOT_FOUND, USER_ERRORS, get_user

from . import services, stats
from . import serializers as s
from .models import CallSession, SpeakingScenario, VoiceConsent

CONSENT_REQUIRED = OpenApiResponse(description='Нет согласия на запись голоса (code=consent_required)')


def require_consent(user):
    if VoiceConsent.active_for(user) is None:
        # code в теле — чтобы фронтенд показал экран согласия, а не общую ошибку доступа
        raise PermissionDenied({'detail': 'Нужно согласие на запись голоса: POST /api/speaking/consent/',
                                'code': 'consent_required'})


def published_scenario(lesson_id):
    scenario = (SpeakingScenario.objects.select_related('character__avatar', 'lesson')
                .prefetch_related('steps__audio', 'steps__tts_audio')
                .filter(lesson_id=lesson_id, status=Status.PUBLISHED, lesson__status=Status.PUBLISHED).first())
    if scenario is None or not scenario.steps.all():
        raise NotFound('У урока нет звонка')
    return scenario


def own_call(request, pk):
    return get_object_or_404(
        CallSession.objects.select_related('scenario__character__avatar').prefetch_related('scenario__steps__audio', 'scenario__steps__tts_audio', 'answers'),
        pk=pk, user=get_user(request))


@extend_schema(methods=['GET'], tags=['speaking'], summary='Согласие на запись голоса',
               parameters=[DEVICE_ID], responses={200: s.ConsentSerializer, **USER_ERRORS})
@extend_schema(methods=['POST'], tags=['speaking'], summary='Дать согласие на запись голоса', request=None,
               parameters=[DEVICE_ID], responses={200: s.ConsentSerializer, **USER_ERRORS})
@extend_schema(methods=['DELETE'], tags=['speaking'], summary='Отозвать согласие',
               description='Отзывает согласие и сразу удаляет все записи голоса ученика (оценки остаются).',
               parameters=[DEVICE_ID], responses={200: s.ConsentSerializer, **USER_ERRORS})
@api_view(['GET', 'POST', 'DELETE'])
def consent(request):
    user = get_user(request)
    if request.method == 'POST':
        services.accept_consent(user, request)
    elif request.method == 'DELETE':
        deleted = services.revoke_consent(user)
        return Response({**s.ConsentSerializer.for_user(user), 'deleted_recordings': deleted})
    return Response(s.ConsentSerializer(s.ConsentSerializer.for_user(user)).data)


@extend_schema(tags=['speaking'], summary='Сценарий звонка урока', parameters=[DEVICE_ID],
               responses={200: s.StudentScenarioSerializer, 404: NOT_FOUND})
@api_view(['GET'])
def lesson_scenario(request, pk):
    return Response(s.StudentScenarioSerializer(published_scenario(pk)).data)


@extend_schema(methods=['GET'], tags=['speaking'], summary='Мои звонки', parameters=[DEVICE_ID],
               responses={200: s.CallListSerializer(many=True), **USER_ERRORS})
@extend_schema(methods=['POST'], tags=['speaking'], summary='Начать звонок', parameters=[DEVICE_ID],
               request=s.CallCreateSerializer,
               responses={201: s.CallSessionSerializer, 403: CONSENT_REQUIRED, 404: NOT_FOUND, **USER_ERRORS})
@api_view(['GET', 'POST'])
def calls(request):
    user = get_user(request)
    if request.method == 'GET':
        qs = CallSession.objects.filter(user=user).select_related('scenario', 'report')[:50]
        return Response(s.CallListSerializer(qs, many=True).data)
    data = s.CallCreateSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    require_consent(user)
    scenario = published_scenario(data.validated_data['lesson_id'])
    call = CallSession.objects.create(user=user, scenario=scenario)
    return Response(s.CallSessionSerializer(own_call(request, call.pk)).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=['speaking'], summary='Звонок', parameters=[DEVICE_ID],
               responses={200: s.CallSessionSerializer, 404: NOT_FOUND, **USER_ERRORS})
@api_view(['GET'])
def call_detail(request, pk):
    return Response(s.CallSessionSerializer(own_call(request, pk)).data)


@extend_schema(tags=['speaking'], summary='Загрузить ответ на шаг',
               description=f'multipart: step_id, audio (≤ {settings.CALL_MAX_SECONDS} с и ≤ {settings.CALL_MAX_AUDIO_MB} МБ), '
                           'duration_s (для webm/ogg/mp3; у WAV длительность считается на сервере). '
                           'Запись уходит в очередь проверки ИИ — ответ 202 сразу. Повтор шага заменяет прежнюю запись.',
               parameters=[DEVICE_ID], request={'multipart/form-data': s.AnswerUploadSerializer},
               responses={202: s.AnswerAcceptedSerializer, 403: CONSENT_REQUIRED, 404: NOT_FOUND,
                          409: OpenApiResponse(description='Звонок уже завершён'), **USER_ERRORS})
@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
def answer_upload(request, pk):
    call = own_call(request, pk)
    require_consent(call.user)
    if call.status != CallSession.State.ACTIVE:
        return Response({'detail': 'Звонок уже завершён'}, status=status.HTTP_409_CONFLICT)
    data = s.AnswerUploadSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    step = next((st for st in call.scenario.steps.all() if st.id == data.validated_data['step_id']), None)
    if step is None:
        raise ValidationError({'step_id': 'Нет такого шага в сценарии звонка'})

    upload = data.validated_data['audio']
    duration = services.wav_duration(upload.read())
    upload.seek(0)
    if duration is None:
        duration = data.validated_data.get('duration_s')
        if duration is None:
            raise ValidationError({'duration_s': 'Укажите длительность записи (для WAV не нужно)'})
    limit = min(step.max_seconds, settings.CALL_MAX_SECONDS)
    if duration > limit + 0.5:
        raise ValidationError({'audio': f'Запись длиннее {limit} с'})

    with transaction.atomic():
        answer = services.save_answer(call, step, upload, duration)
    return Response({'id': answer.id, 'step_id': step.id, 'status': 'pending',
                     'duration_s': float(answer.duration_sec)}, status=status.HTTP_202_ACCEPTED)


@extend_schema(tags=['speaking'], summary='Завершить звонок', request=None, parameters=[DEVICE_ID],
               responses={200: s.CallReportSerializer, 404: NOT_FOUND, **USER_ERRORS})
@api_view(['POST'])
@transaction.atomic
def call_finish(request, pk):
    report = services.finish(own_call(request, pk))
    return Response(s.CallReportSerializer(report).data)


@extend_schema(tags=['speaking'], summary='Разбор звонка',
               description='200 — разбор готов; 202 — ещё не все ответы проверены ИИ (status=pending), запросите позже.',
               parameters=[DEVICE_ID],
               responses={200: s.CallReportSerializer, 202: s.CallReportSerializer, 404: NOT_FOUND,
                          409: OpenApiResponse(description='Звонок не завершён'), **USER_ERRORS})
@api_view(['GET'])
@transaction.atomic
def call_report(request, pk):
    call = own_call(request, pk)
    if call.status != CallSession.State.FINISHED:
        return Response({'detail': 'Сначала завершите звонок: POST /api/calls/{id}/finish/'},
                        status=status.HTTP_409_CONFLICT)
    report = services.build_report(call)
    code = status.HTTP_200_OK if report.status == report.State.READY else status.HTTP_202_ACCEPTED
    return Response(s.CallReportSerializer(report).data, status=code)


@extend_schema(tags=['speaking'], summary='Прогресс речи: темп по неделям, навыки по звонкам, слабые места',
               description='Из user_daily_stats (собирается, когда готов разбор звонка) и готовых разборов. '
                           'weeks — сколько последних недель (1…26, по умолчанию 8); неделя начинается в понедельник.',
               parameters=[DEVICE_ID, OpenApiParameter('weeks', int, description='недель в графике темпа')],
               responses={200: s.SpeakingProgressSerializer, **USER_ERRORS})
@api_view(['GET'])
def speaking_progress(request):
    try:
        weeks = int(request.query_params.get('weeks', stats.WEEKS))
    except ValueError:
        raise ValidationError({'weeks': 'Целое число недель'})
    if not 1 <= weeks <= stats.MAX_WEEKS:
        raise ValidationError({'weeks': f'От 1 до {stats.MAX_WEEKS}'})
    return Response(s.SpeakingProgressSerializer(stats.speaking_report(get_user(request), weeks)).data)
