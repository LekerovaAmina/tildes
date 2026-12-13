"""Настройки сервиса — из переменных окружения."""
import os
from dataclasses import dataclass, field


def _list(value):
    return [v.strip() for v in value.split(',') if v.strip()]


@dataclass(frozen=True)
class Settings:
    # Какие модели держать в памяти: ключи из app/asr.py (MODELS) или id с Hugging Face, через запятую.
    # Первая — модель по умолчанию для /v1/transcribe.
    models: list = field(default_factory=lambda: _list(os.environ.get('ASR_MODELS', 'wav2vec2-xlsr-kk')))
    # auto — cuda, если есть видеокарта, иначе cpu
    device: str = os.environ.get('ASR_DEVICE', 'auto')
    # 1 — грузить модели при старте (в фоне, /health сразу отвечает); 0 — при первом запросе
    preload: bool = os.environ.get('ASR_PRELOAD', '1') == '1'
    language: str = os.environ.get('ASR_LANGUAGE', 'kazakh')  # язык для Whisper-моделей
    max_upload_mb: int = int(os.environ.get('MAX_UPLOAD_MB', '25'))
    max_audio_s: int = int(os.environ.get('MAX_AUDIO_S', '120'))


def get_settings():
    return Settings()
