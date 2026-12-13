"""Воркер Celery ИИ-сервиса: выполняет задачу ai.process_answer из очереди ai (брокер — Redis).

Задачу кладёт ядро (backend/learning/ai.py). Конвейер устного ответа:
    VAD (есть ли речь, участки) → ASR → для read_aloud сравнение с эталоном по словам и буквам
    (ә ғ қ ң ө ұ ү һ і); для question — грамматика и лексика через LLM (app/language.py) →
    паузы и темп → 3 подсказки по шаблонам (app/analysis.py).
Результат — или ошибка со статусом failed и понятным ученику текстом — уходит в ядро:
    POST {CORE_URL}/api/internal/ai-results/<answer_id>/   с заголовком X-Internal-Key

Вторая задача — ai.synthesize_step: озвучка реплики персонажа (app/tts.py) при сохранении сценария учителем.
Результат (mp3 в base64) — POST {CORE_URL}/api/internal/tts-results/<step_id>/.

Запуск: celery -A app.worker worker -Q ai -c 1 --loglevel=info
"""
import base64
import logging
import os
import time

import requests
from celery import Celery
from celery.signals import worker_process_init

from . import phonemes, tts
from .analysis import analyze
from .asr import SAMPLE_RATE, AudioError, ModelManager, ModelNotReady, decode_audio
from .config import get_settings
from .language import check_answer
from .scoring import normalize, score_answer
from .vad import get_vad, speech_segments, trim

log = logging.getLogger(__name__)

BROKER_URL = os.environ.get('CELERY_BROKER_URL') or os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
CORE_URL = os.environ.get('CORE_URL', 'http://localhost:8000').rstrip('/')
INTERNAL_KEY = os.environ.get('AI_INTERNAL_KEY', '')
QUEUE = os.environ.get('AI_QUEUE', 'ai')

app = Celery('tildes-ai', broker=BROKER_URL)
app.conf.update(
    task_default_queue=QUEUE,
    task_acks_late=True,              # задача не теряется, если воркер упал посреди распознавания
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,     # распознавание долгое — не набирать задачи впрок
    task_ignore_result=True,          # результат уходит в ядро по HTTP, backend результатов не нужен
    broker_connection_retry_on_startup=True,
)

_manager = None


def get_manager():
    global _manager
    if _manager is None:
        s = get_settings()
        _manager = ModelManager(s.models, s.device, s.language)
    return _manager


@worker_process_init.connect
def _preload(**_):
    if get_settings().preload:
        get_vad()
        get_manager().load_all()
        if phonemes.is_enabled():
            try:
                phonemes.get_model()
            except Exception as e:  # noqa: BLE001 — модель не скачалась: буквы будут проверяться по тексту
                log.warning('фонемная модель не загружена: %r', e)


class CallbackError(Exception):
    pass


def send_result(answer_id, payload, path='ai-results'):
    url = f'{CORE_URL}/api/internal/{path}/{answer_id}/'
    try:
        r = requests.post(url, json=payload, headers={'X-Internal-Key': INTERNAL_KEY}, timeout=15)
    except requests.RequestException as e:
        raise CallbackError(f'ядро недоступно: {e}') from e
    if r.status_code >= 500 or r.status_code == 429:
        raise CallbackError(f'ядро ответило {r.status_code}')
    if r.status_code != 200:  # 403/404/400 — повтор не поможет
        log.error('ядро отклонило результат %s: %s %s', answer_id, r.status_code, r.text[:300])
    return r.status_code


# Ошибки проверки: код для программ и текст для ученика (показывается в разборе звонка)
FAILURES = {
    'bad_audio': 'Не удалось прочитать запись: файл повреждён или в неизвестном формате. Запишите ответ ещё раз.',
    'too_long': 'Запись длиннее {limit} с — ответ должен уложиться в {limit} секунд.',
    'no_speech': 'В записи не слышно речи. Проверьте, что микрофон включён, и говорите ближе к нему.',
    'not_recognized': 'Речь не распознана — говорите громче и чётче, без посторонних звуков рядом.',
    'asr_unavailable': 'Сервис распознавания речи сейчас недоступен. Ответ не проверен — попробуйте позже.',
    'internal': 'Не удалось проверить ответ из-за внутренней ошибки. Попробуйте записать его ещё раз.',
}


class Failed(Exception):
    """Ответ проверить нельзя — уходит в ядро со статусом failed и понятным текстом."""

    def __init__(self, code, detail='', **fmt):
        super().__init__(code)
        self.code, self.detail, self.text = code, detail, FAILURES[code].format(**fmt)


def failed_payload(e):
    return {'status': 'failed', 'error': e.text, 'result': {'error_code': e.code, 'error_detail': str(e.detail)[:500]}}


def failed(code, detail='', **fmt):
    return failed_payload(Failed(code, detail, **fmt))


def task_of(task, expected_text):
    """read_aloud — сравниваем с эталоном; question — свободный ответ. Старые задачи без task — по эталону."""
    if task in ('read_aloud', 'question'):
        return task
    return 'read_aloud' if (expected_text or '').strip() else 'question'


def process(kind, expected_text, text=None, audio_b64=None, model=None, language=None, max_audio_s=None, task=None,
            prompt=None):
    """Проверка без очереди и HTTP → payload для ядра.

    Устный ответ: декодирование → VAD (есть ли речь, паузы) → ASR по участку речи → сравнение с эталоном
    по словам и буквам (read_aloud) → темп → 3 подсказки. Письменный — только сравнение текста.
    Ошибка на любом шаге → status=failed и текст для ученика (FAILURES); ModelNotReady пробрасывается —
    задачу повторит process_answer.
    """
    started = time.perf_counter()
    task = task_of(task, expected_text)
    try:
        if audio_b64:
            transcript, segments, duration, extra = _listen(audio_b64, model, language, max_audio_s)
        else:
            transcript, segments, duration, extra = (text or '').strip(), [], 0.0, {}
    except Failed as e:
        log.info('ответ не проверен: %s (%s)', e.code, e.detail)
        return failed_payload(e)

    scores = score_answer(expected_text, transcript)
    # ответ на вопрос: грамматика и лексика — через LLM; LLM нет или не ответил — проверка без них
    review = check_answer(prompt, transcript) if task == 'question' else None
    # чтение вслух: каждый звук — фонемной моделью; её нет или ошибка — буквы по распознанному тексту
    speech = extra.pop('_speech', None)
    phones = _assess_sounds(speech, expected_text) if task == 'read_aloud' else None
    if audio_b64:
        details = analyze(task, expected_text, transcript, segments, duration, review, phones)
    else:
        details = {'task': task, **({'review': review} if review else {})}
    # вопрос: верного ответа нет — оценку ставит ядро (осмысленный ответ засчитывается)
    score = scores['score'] if task == 'read_aloud' else None
    return {
        'status': 'done',
        'transcript': transcript,
        'score': score,
        'result': {**scores, **details, **extra, 'kind': kind,
                   'processing_s': round(time.perf_counter() - started, 3)},
    }


def _assess_sounds(speech, expected_text):
    if speech is None or not phonemes.is_enabled() or not (expected_text or '').strip():
        return None
    try:
        return phonemes.assess(speech, expected_text)
    except Exception as e:  # noqa: BLE001 — без оценки звуков разбор остаётся (буквы по тексту)
        log.warning('оценка звуков не удалась: %r', e)
        return None


def _listen(audio_b64, model, language, max_audio_s):
    """Аудио → (текст, участки речи, длительность, служебные поля). Ошибки — Failed."""
    settings = get_settings()
    try:
        audio = decode_audio(base64.b64decode(audio_b64))
    except (AudioError, ValueError) as e:
        raise Failed('bad_audio', e) from e
    duration = len(audio) / SAMPLE_RATE
    limit = min(settings.max_audio_s, max_audio_s or settings.max_audio_s)
    if duration > limit + 0.5:  # полсекунды запаса на кодек
        raise Failed('too_long', f'{duration:.1f} c', limit=f'{limit:g}'.replace('.', ','))

    segments = speech_segments(audio)
    if not segments:
        raise Failed('no_speech', f'VAD: речи нет в {duration:.1f} c')

    manager = get_manager()
    model = model or manager.default
    speech = trim(audio, segments)
    try:
        transcript = manager.transcribe(speech, model, language)
    except ModelNotReady:
        raise
    except Exception as e:
        raise Failed('asr_unavailable', repr(e)) from e
    if not normalize(transcript):
        raise Failed('not_recognized', f'ASR вернула пустой текст ({sum(b - a for a, b in segments):.1f} c речи)')
    return transcript, segments, duration, {'model': model, 'audio_duration_s': round(duration, 2), 'vad': get_vad().name,
                                            'segments': [[round(a, 2), round(b, 2)] for a, b in segments],
                                            '_speech': speech}


@app.task(name='ai.process_answer', bind=True, max_retries=8)
def process_answer(self, answer_id, kind, expected_text, text=None, audio_b64=None, model=None, language=None,
                   max_audio_s=None, task=None, prompt=None, _payload=None):
    payload = _payload
    if payload is None:
        try:
            payload = process(kind, expected_text, text, audio_b64, model, language, max_audio_s, task, prompt)
        except ModelNotReady as e:
            # модель ещё грузится (первые минуты после старта) — та же задача чуть позже
            if self.request.retries < self.max_retries:
                raise self.retry(exc=e, countdown=15)
            payload = failed('asr_unavailable', e)
        except Exception as e:  # что-то непредвиденное — ядро должно узнать, иначе ответ навсегда pending
            log.exception('ошибка проверки %s', answer_id)
            payload = failed('internal', repr(e))
    log.info('ответ %s: %s score=%s', answer_id, payload['status'], payload.get('score'))
    try:
        return send_result(answer_id, payload)
    except CallbackError as e:
        # ядро недоступно: повторяем только отправку, уже посчитанный результат едет в задаче (аудио — нет)
        kwargs = {**self.request.kwargs, 'audio_b64': None, '_payload': payload}
        raise self.retry(exc=e, kwargs=kwargs, countdown=min(300, 5 * 2 ** self.request.retries))


@app.task(name='ai.synthesize_step', bind=True, max_retries=8)
def synthesize_step(self, step_id, text, speaking_rate=1.0, _payload=None):
    """Озвучка реплики шага сценария → ядро. text возвращается: ядро примет mp3, только если реплику
    с тех пор не изменили (иначе уже стоит в очереди новая озвучка)."""
    payload = _payload
    if payload is None:
        started = time.perf_counter()
        try:
            mp3, duration = tts.synthesize(text, speaking_rate)
            payload = {'status': 'done', 'text': text, 'audio_b64': base64.b64encode(mp3).decode(),
                       'mime_type': 'audio/mpeg', 'duration_s': duration, 'model': tts.model_id(),
                       'processing_s': round(time.perf_counter() - started, 3)}
        except Exception as e:  # noqa: BLE001 — модель не скачалась, ffmpeg… — ядро покажет учителю
            log.warning('озвучка шага %s не удалась: %r', step_id, e)
            payload = {'status': 'failed', 'text': text, 'error': str(e)[:500] or repr(e), 'model': tts.model_id()}
    log.info('озвучка шага %s: %s', step_id, payload['status'])
    try:
        return send_result(step_id, payload, path='tts-results')
    except CallbackError as e:
        raise self.retry(exc=e, kwargs={**self.request.kwargs, '_payload': payload},
                         countdown=min(300, 5 * 2 ** self.request.retries))
