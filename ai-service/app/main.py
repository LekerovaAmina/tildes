"""AI-сервис Tildes: распознавание казахской речи.

    GET  /health          — жив ли сервис и какие модели загружены
    POST /v1/transcribe   — распознать аудиофайл (для отладки; multipart: file, model?, language?)

Документация — /docs. Запуск: uvicorn app.main:app --port 8001
"""
import logging
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from .asr import SAMPLE_RATE, AudioError, ModelManager, ModelNotReady, decode_audio
from .config import get_settings

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')


def create_app(settings=None, manager=None):
    settings = settings or get_settings()
    manager = manager or ModelManager(settings.models, settings.device, settings.language)

    @asynccontextmanager
    async def lifespan(app):
        if settings.preload:
            # грузим в фоне: /health отвечает сразу и показывает status=loading
            threading.Thread(target=manager.load_all, name='asr-preload', daemon=True).start()
        yield

    app = FastAPI(title='Tildes AI service', version='0.1.0', lifespan=lifespan)
    app.state.manager = manager
    app.state.settings = settings

    @app.get('/health')
    def health():
        models = manager.status()
        states = {m['status'] for m in models}
        if states == {'ready'}:
            status = 'ok'
        elif 'loading' in states or (states == {'not_loaded'} and settings.preload):
            status = 'loading'
        elif 'error' in states:
            status = 'degraded'
        else:
            status = 'ok'  # ASR_PRELOAD=0: модели загрузятся при первом запросе
        return {'status': status, 'device': manager.device, 'default_model': manager.default, 'models': models}

    @app.post('/v1/transcribe')
    def transcribe(file: UploadFile = File(..., description='аудио: wav, webm, ogg, mp3, m4a…'),
                   model: str | None = Form(None, description='ключ модели из /health; по умолчанию — первая'),
                   language: str | None = Form(None, description='язык для Whisper-моделей, по умолчанию kazakh')):
        name = model or manager.default
        if name not in {m['name'] for m in manager.status()}:
            raise HTTPException(404, f'модель {name!r} не подключена; доступны: {", ".join(manager.names)}')

        data = file.file.read(settings.max_upload_mb * 2**20 + 1)
        if len(data) > settings.max_upload_mb * 2**20:
            raise HTTPException(413, f'файл больше {settings.max_upload_mb} МБ')
        try:
            audio = decode_audio(data)
        except AudioError as e:
            raise HTTPException(400, str(e))
        duration = len(audio) / SAMPLE_RATE
        if duration > settings.max_audio_s:
            raise HTTPException(413, f'запись длиннее {settings.max_audio_s} c')

        t = time.perf_counter()
        try:
            text = manager.transcribe(audio, name, language)
        except ModelNotReady as e:
            raise HTTPException(503, str(e), headers={'Retry-After': '30'})
        except Exception as e:
            raise HTTPException(503, f'модель {name} недоступна: {e}')
        return {
            'text': text,
            'model': name,
            'hf_id': next(m['hf_id'] for m in manager.status() if m['name'] == name),
            'device': manager.device,
            'audio_duration_s': round(duration, 2),
            'processing_s': round(time.perf_counter() - t, 3),
        }

    return app


app = create_app()
