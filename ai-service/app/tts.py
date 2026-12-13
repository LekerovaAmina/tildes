"""Озвучка реплик персонажа: казахский текст → mp3.

    synthesize('Сіз қайдан келдіңіз?')  →  (mp3-байты, длительность в секундах)

Модель — TTS_MODEL (по умолчанию facebook/mms-tts-kaz: VITS из Meta MMS, ~140 МБ, CPU ~0,3 с на фразу).
Лицензия MMS-TTS — CC-BY-NC 4.0 (только некоммерческое использование): для платного сервиса
нужен другой голос — подойдёт любая VITS-модель Hugging Face с казахской кириллицей (TTS_MODEL).

Модель читает только буквы: цифры заменяются словами (NUMBERS, до 9999), остальное — как написано.
Синтез детерминированный (seed), чтобы повторная озвучка той же реплики звучала одинаково.
"""
import logging
import os
import re
import subprocess
import threading

import numpy as np

log = logging.getLogger(__name__)

DEFAULT_MODEL = 'facebook/mms-tts-kaz'
MAX_CHARS = 500
SEED = 7
MP3_BITRATE = '48k'  # речь, моно: ~6 КБ на секунду

_lock = threading.Lock()
_model = None

ONES = ['', 'бір', 'екі', 'үш', 'төрт', 'бес', 'алты', 'жеті', 'сегіз', 'тоғыз']
TENS = ['', 'он', 'жиырма', 'отыз', 'қырық', 'елу', 'алпыс', 'жетпіс', 'сексен', 'тоқсан']


class TtsError(RuntimeError):
    pass


def model_id():
    return os.environ.get('TTS_MODEL', DEFAULT_MODEL)


def number_words(n):
    """Число 0…9999 по-казахски: 2026 → «екі мың жиырма алты»."""
    if n == 0:
        return 'нөл'
    parts = []
    thousands, rest = divmod(n, 1000)
    if thousands:
        parts.append('мың' if thousands == 1 else f'{ONES[thousands]} мың')
    hundreds, rest = divmod(rest, 100)
    if hundreds:
        parts.append('жүз' if hundreds == 1 else f'{ONES[hundreds]} жүз')
    tens, ones = divmod(rest, 10)
    parts += [w for w in (TENS[tens], ONES[ones]) if w]
    return ' '.join(parts)


def prepare(text):
    """Текст для модели: цифры — словами, тире и кавычки — паузы/пробелы, без лишних пробелов."""
    text = re.sub(r'\d{1,4}', lambda m: number_words(int(m.group())), text or '')
    text = re.sub(r'\s*[–—]\s*', ', ', re.sub(r'[«»"“”„]', '', text))
    return ' '.join(text.split())[:MAX_CHARS]


class TtsModel:
    def __init__(self, name):
        import torch
        from transformers import VitsModel, VitsTokenizer
        try:  # уже в кэше — без сети
            self.tokenizer = VitsTokenizer.from_pretrained(name, local_files_only=True)
            self.model = VitsModel.from_pretrained(name, local_files_only=True).eval()
        except OSError:
            self.tokenizer = VitsTokenizer.from_pretrained(name)
            self.model = VitsModel.from_pretrained(name).eval()
        self.name, self.torch = name, torch
        self.sample_rate = self.model.config.sampling_rate

    def wave(self, text, speaking_rate=1.0):
        torch = self.torch
        inputs = self.tokenizer(text, return_tensors='pt')
        if inputs['input_ids'].shape[-1] == 0:
            raise TtsError('в тексте нет букв, которые модель умеет читать')
        torch.manual_seed(SEED)
        self.model.speaking_rate = speaking_rate
        with torch.inference_mode():
            return self.model(**inputs).waveform[0].float().numpy()


def get_model():
    global _model
    with _lock:
        if _model is None or _model.name != model_id():
            _model = TtsModel(model_id())
            log.info('модель озвучки %s загружена', _model.name)
        return _model


def to_mp3(wave, sample_rate):
    """float32 [-1, 1] → mp3 через ffmpeg (есть в образе)."""
    pcm = (np.clip(wave, -1, 1) * 32767).astype('<i2').tobytes()
    p = subprocess.run(
        ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-f', 's16le', '-ar', str(sample_rate), '-ac', '1',
         '-i', 'pipe:0', '-codec:a', 'libmp3lame', '-b:a', MP3_BITRATE, '-f', 'mp3', 'pipe:1'],
        input=pcm, capture_output=True, timeout=60)
    if p.returncode != 0 or not p.stdout:
        raise TtsError(f'ffmpeg: {p.stderr.decode(errors="replace")[:300]}')
    return p.stdout


def synthesize(text, speaking_rate=1.0, model=None):
    """Казахский текст → (mp3, длительность, с). Пустой текст или сбой — TtsError."""
    prepared = prepare(text)
    if not prepared:
        raise TtsError('пустой текст')
    m = model or get_model()
    wave = m.wave(prepared, speaking_rate)
    peak = float(np.abs(wave).max()) if wave.size else 0.0
    if peak > 0:
        wave = wave / peak * 0.9  # ровная громкость реплик
    pad = np.zeros(int(m.sample_rate * 0.15), dtype=np.float32)  # тишина по краям — плеер не съедает начало
    wave = np.concatenate([pad, wave, pad])
    return to_mp3(wave, m.sample_rate), round(len(wave) / m.sample_rate, 2)

