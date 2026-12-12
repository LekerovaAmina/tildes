"""VAD — где в записи речь: участки [(начало, конец), …] в секундах.

Основной детектор — Silero VAD (пакет silero-vad, модель ~2 МБ лежит внутри пакета, работает на CPU
быстрее реального времени: 6 с аудио ≈ 0,2 с). Если пакет не установлен или модель не загрузилась —
простой детектор по энергии кадров: для чистой записи с микрофона его хватает.

По участкам речи воркер: отбрасывает записи без речи, обрезает тишину по краям перед ASR
(Whisper на тишине «галлюцинирует»), считает паузы и темп (analysis.pace).
"""
import logging
import threading

import numpy as np

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
MIN_SPEECH_S = 0.25     # короче — не речь (щелчок, вдох)
MIN_SILENCE_MS = 100    # паузы короче не делят речь на участки; «паузы» для разбора — от 0,5 с, см. analysis


class EnergyVad:
    """Запасной детектор: кадры по 30 мс, порог от уровня шума записи."""

    name = 'energy'
    frame_s = 0.03

    def segments(self, audio, sr=SAMPLE_RATE):
        frame = int(self.frame_s * sr)
        n = len(audio) // frame
        if n == 0:
            return []
        frames = audio[: n * frame].reshape(n, frame)
        rms = np.sqrt((frames.astype(np.float64) ** 2).mean(axis=1))
        noise = np.percentile(rms, 10)
        # тишина цифровая (0) или шум — порог в 4 раза выше фона, но не ниже −45 дБFS
        threshold = max(noise * 4, 10 ** (-45 / 20))
        voiced = rms > threshold
        return _runs(voiced, self.frame_s, min_gap_s=MIN_SILENCE_MS / 1000)


class SileroVad:
    name = 'silero'

    def __init__(self):
        from silero_vad import load_silero_vad  # noqa: PLC0415 — тяжёлый импорт только при первом вызове
        self.model = load_silero_vad()
        self.lock = threading.Lock()  # модель хранит состояние между окнами — один вызов за раз

    def segments(self, audio, sr=SAMPLE_RATE):
        import torch  # noqa: PLC0415
        from silero_vad import get_speech_timestamps  # noqa: PLC0415
        with self.lock:
            ts = get_speech_timestamps(torch.from_numpy(np.ascontiguousarray(audio, dtype=np.float32)), self.model,
                                       sampling_rate=sr, return_seconds=True,
                                       min_speech_duration_ms=int(MIN_SPEECH_S * 1000),
                                       min_silence_duration_ms=MIN_SILENCE_MS)
        return [(float(t['start']), float(t['end'])) for t in ts]


def _runs(mask, step_s, min_gap_s):
    """Булева маска кадров → участки речи; разрывы короче min_gap_s склеиваются, короткие участки выбрасываются."""
    out = []
    start = None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append([start * step_s, i * step_s])
            start = None
    merged = []
    for seg in out:
        if merged and seg[0] - merged[-1][1] < min_gap_s:
            merged[-1][1] = seg[1]
        else:
            merged.append(seg)
    return [(round(a, 3), round(b, 3)) for a, b in merged if b - a >= MIN_SPEECH_S]


_vad = None
_vad_lock = threading.Lock()


def get_vad():
    global _vad
    with _vad_lock:
        if _vad is None:
            try:
                _vad = SileroVad()
            except Exception as e:  # пакета нет / модель не загрузилась — работаем по энергии
                log.warning('Silero VAD недоступен (%s) — VAD по энергии', e)
                _vad = EnergyVad()
        return _vad


def speech_segments(audio, sr=SAMPLE_RATE):
    return get_vad().segments(audio, sr)


def trim(audio, segments, sr=SAMPLE_RATE, pad_s=0.2):
    """Аудио от начала первого до конца последнего участка речи (+ немного запаса)."""
    if not segments:
        return audio
    a = max(0, int((segments[0][0] - pad_s) * sr))
    b = min(len(audio), int((segments[-1][1] + pad_s) * sr))
    return audio[a:b]
