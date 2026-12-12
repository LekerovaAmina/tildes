"""Распознавание речи: реестр моделей, загрузка, декодирование аудио, транскрипция."""
import io
import logging
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000

# Модели, которые сравнивались в experiments/asr_benchmark (там же WER и скорость).
# Кроме ключей отсюда, в ASR_MODELS можно указать любой id ASR-модели с Hugging Face.
MODELS = {
    'wav2vec2-xlsr-kk': {'id': 'aismlv/wav2vec2-large-xlsr-kazakh', 'whisper': False},
    # токенизатор этой модели сохранён в формате transformers 5 — берём его у базовой модели
    'whisper-turbo-kk': {'id': 'shyngys879/kazakh-whisper-large-v3-turbo', 'whisper': True,
                         'tokenizer': 'openai/whisper-large-v3-turbo'},
    'whisper-small': {'id': 'openai/whisper-small', 'whisper': True},
}


class AudioError(ValueError):
    """Файл не удалось прочитать как аудио."""


class ModelNotReady(RuntimeError):
    pass


def resolve(name):
    """Ключ реестра или id с Hugging Face -> (hf_id, is_whisper)."""
    if name in MODELS:
        return MODELS[name]['id'], MODELS[name]['whisper']
    return name, 'whisper' in name.lower()


def pick_device(device):
    if device != 'auto':
        return device
    try:
        import torch
        return 'cuda' if torch.cuda.is_available() else 'cpu'
    except ImportError:
        return 'cpu'


def decode_audio(data):
    """Байты файла -> моно float32, 16 кГц.

    wav/flac/ogg с частотой 16 кГц читаются soundfile; всё остальное (webm/opus из браузера,
    mp3, m4a, другая частота) — через ffmpeg.
    """
    if not data:
        raise AudioError('пустой файл')
    try:
        import soundfile as sf
        audio, sr = sf.read(io.BytesIO(data), dtype='float32', always_2d=True)
        if sr == SAMPLE_RATE:
            return audio.mean(axis=1)
    except Exception:  # формат не знаком soundfile — пробуем ffmpeg
        pass
    try:
        from transformers.pipelines.audio_utils import ffmpeg_read
        audio = ffmpeg_read(data, SAMPLE_RATE)
    except Exception as e:
        raise AudioError(f'не удалось декодировать аудио: {e}') from e
    if audio.size == 0:
        raise AudioError('в файле нет звука')
    return audio.astype(np.float32)


class ModelManager:
    """Держит загруженные пайплайны и их статус для /health."""

    def __init__(self, names, device='auto', language='kazakh', loader=None):
        self.names = list(names)
        self.device = pick_device(device)
        self.language = language
        self._loader = loader or self._load_pipeline
        self._pipes = {}
        self._state = {n: {'status': 'not_loaded', 'error': None, 'load_s': None} for n in self.names}
        self._locks = {n: threading.Lock() for n in self.names}

    @property
    def default(self):
        return self.names[0] if self.names else None

    def _load_pipeline(self, hf_id):
        import torch
        from transformers import pipeline
        dtype = torch.float16 if self.device == 'cuda' else torch.float32
        base = next((m['tokenizer'] for m in MODELS.values() if m['id'] == hf_id and m.get('tokenizer')), None)
        extra = {'tokenizer': base, 'feature_extractor': base} if base else {}
        return pipeline('automatic-speech-recognition', model=hf_id, device=self.device, torch_dtype=dtype, **extra)

    def load(self, name):
        with self._locks[name]:
            if name in self._pipes:
                return self._pipes[name]
            hf_id, _ = resolve(name)
            self._state[name].update(status='loading', error=None)
            t = time.perf_counter()
            try:
                pipe = self._loader(hf_id)
            except Exception as e:
                log.exception('не удалось загрузить %s', hf_id)
                self._state[name].update(status='error', error=str(e)[:300])
                raise
            self._pipes[name] = pipe
            self._state[name].update(status='ready', load_s=round(time.perf_counter() - t, 1))
            log.info('модель %s загружена на %s за %s c', hf_id, self.device, self._state[name]['load_s'])
            return pipe

    def load_all(self):
        for name in self.names:
            try:
                self.load(name)
            except Exception:
                pass  # ошибка уже в статусе, остальные модели грузим дальше

    def status(self):
        return [{'name': n, 'hf_id': resolve(n)[0], **self._state[n]} for n in self.names]

    def transcribe(self, audio, name=None, language=None):
        name = name or self.default
        if name not in self._state:
            raise KeyError(name)
        state = self._state[name]['status']
        if state == 'loading':
            raise ModelNotReady(f'модель {name} ещё загружается')
        pipe = self.load(name)  # not_loaded — загрузит сейчас; error — попробует снова
        _, is_whisper = resolve(name)
        kwargs = {'generate_kwargs': {'language': language or self.language, 'task': 'transcribe'}} if is_whisper else {}
        with self._locks[name]:
            result = pipe({'raw': audio, 'sampling_rate': SAMPLE_RATE}, **kwargs)
        return result['text'].strip()
