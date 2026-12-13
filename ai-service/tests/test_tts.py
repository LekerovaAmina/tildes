"""Озвучка реплик: числа словами, подготовка текста, задача ai.synthesize_step (модель и ядро подменены)."""
import base64

import numpy as np
import pytest

from app import tts, worker


def test_number_words():
    assert tts.number_words(0) == 'нөл'
    assert tts.number_words(7) == 'жеті'
    assert tts.number_words(21) == 'жиырма бір'
    assert tts.number_words(100) == 'жүз'
    assert tts.number_words(1000) == 'мың'
    assert tts.number_words(2026) == 'екі мың жиырма алты'
    assert tts.number_words(9999) == 'тоғыз мың тоғыз жүз тоқсан тоғыз'


def test_prepare():
    assert tts.prepare('Сіз  2026 жылы – «Алматыда» болдыңыз ба?') == 'Сіз екі мың жиырма алты жылы, Алматыда болдыңыз ба?'
    assert tts.prepare('   ') == ''


class FakeModel:
    name, sample_rate = 'fake-tts', 16000

    def wave(self, text, speaking_rate=1.0):
        return np.sin(np.linspace(0, 200, 16000)).astype(np.float32) * 0.3


def test_synthesize_pads_and_encodes(monkeypatch):
    seen = {}
    monkeypatch.setattr(tts, 'to_mp3', lambda wave, sr: seen.update(peak=float(np.abs(wave).max()), n=len(wave)) or b'ID3mp3')
    mp3, duration = tts.synthesize('Сәлем!', model=FakeModel())
    assert mp3 == b'ID3mp3'
    assert duration == 1.3  # 1 с речи + 0,15 с тишины с каждой стороны
    assert seen['peak'] == pytest.approx(0.9, abs=1e-3)  # нормализация громкости
    with pytest.raises(tts.TtsError):
        tts.synthesize(' «» ', model=FakeModel())


def test_task_sends_mp3_to_core(monkeypatch):
    sent = []
    monkeypatch.setattr(tts, 'synthesize', lambda text, rate=1.0: (b'ID3mp3', 2.2))
    monkeypatch.setattr(worker, 'send_result', lambda step_id, payload, path: sent.append((step_id, path, payload)) or 200)
    worker.synthesize_step.run(5, 'Қалайсыз?')
    step_id, path, payload = sent[0]
    assert (step_id, path, payload['status'], payload['text']) == (5, 'tts-results', 'done', 'Қалайсыз?')
    assert base64.b64decode(payload['audio_b64']) == b'ID3mp3'
    assert (payload['mime_type'], payload['duration_s']) == ('audio/mpeg', 2.2)


def test_task_reports_failure(monkeypatch):
    sent = []

    def broken(text, rate=1.0):
        raise tts.TtsError('модель не скачалась')

    monkeypatch.setattr(tts, 'synthesize', broken)
    monkeypatch.setattr(worker, 'send_result', lambda step_id, payload, path: sent.append(payload) or 200)
    worker.synthesize_step.run(5, 'Қалайсыз?')
    assert sent[0]['status'] == 'failed' and 'модель' in sent[0]['error']
