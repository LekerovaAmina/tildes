"""Тесты API: модели подменяются заглушкой, сеть и torch не нужны."""
import io

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from app.asr import ModelManager
from app.config import Settings
from app.main import create_app


def wav_bytes(seconds=1.0, sr=16000):
    buf = io.BytesIO()
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    sf.write(buf, (0.3 * np.sin(2 * np.pi * 440 * t)).astype(np.float32), sr, format='WAV')
    return buf.getvalue()


class FakePipe:
    def __init__(self, hf_id):
        self.hf_id, self.calls = hf_id, []

    def __call__(self, inputs, **kwargs):
        self.calls.append((inputs, kwargs))
        return {'text': f' сәлем от {self.hf_id} '}


def make_client(models=('wav2vec2-xlsr-kk', 'whisper-small'), loader=FakePipe, **settings):
    s = Settings(models=list(models), device='cpu', preload=False, **settings)
    manager = ModelManager(s.models, s.device, s.language, loader=loader)
    return TestClient(create_app(s, manager)), manager


def test_health_lists_models():
    client, manager = make_client()
    body = client.get('/health').json()
    assert body['status'] == 'ok'
    assert body['device'] == 'cpu'
    assert body['default_model'] == 'wav2vec2-xlsr-kk'
    assert [m['status'] for m in body['models']] == ['not_loaded', 'not_loaded']
    assert body['models'][0]['hf_id'] == 'aismlv/wav2vec2-large-xlsr-kazakh'

    manager.load_all()
    body = client.get('/health').json()
    assert {m['status'] for m in body['models']} == {'ready'}


def test_health_reports_load_error():
    def broken(hf_id):
        raise OSError('нет такой модели')

    client, manager = make_client(models=['whisper-small'], loader=broken)
    manager.load_all()
    body = client.get('/health').json()
    assert body['status'] == 'degraded'
    assert 'нет такой модели' in body['models'][0]['error']


def test_transcribe_default_model():
    client, _ = make_client()
    r = client.post('/v1/transcribe', files={'file': ('a.wav', wav_bytes(1.5), 'audio/wav')})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['text'] == 'сәлем от aismlv/wav2vec2-large-xlsr-kazakh'
    assert body['model'] == 'wav2vec2-xlsr-kk'
    assert body['audio_duration_s'] == 1.5


def test_transcribe_whisper_gets_language():
    client, manager = make_client()
    r = client.post('/v1/transcribe', files={'file': ('a.wav', wav_bytes(), 'audio/wav')},
                    data={'model': 'whisper-small'})
    assert r.status_code == 200, r.text
    inputs, kwargs = manager._pipes['whisper-small'].calls[0]
    assert inputs['sampling_rate'] == 16000
    assert kwargs == {'generate_kwargs': {'language': 'kazakh', 'task': 'transcribe'}}


def test_transcribe_errors():
    client, _ = make_client(max_upload_mb=1, max_audio_s=2)
    post = lambda body, **kw: client.post('/v1/transcribe', files={'file': ('a.wav', body, 'audio/wav')}, **kw)
    assert post(wav_bytes(), data={'model': 'gpt'}).status_code == 404
    assert post(b'not audio at all').status_code == 400
    assert post(b'').status_code == 400
    assert post(wav_bytes(3)).status_code == 413          # длиннее 2 c
    assert post(b'0' * (2 * 2**20)).status_code == 413     # больше 1 МБ
