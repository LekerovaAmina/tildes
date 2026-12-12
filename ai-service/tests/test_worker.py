"""Воркер ai.process_answer: Redis, ядро и модели подменяются."""
import base64
from unittest import mock

import requests

from app import worker
from app.scoring import normalize, score_answer
from tests.test_api import FakePipe, wav_bytes  # noqa: F401 — FakePipe наследуется в тестах


def test_scoring():
    assert normalize('Сәлем, ДОСЫМ!') == 'сәлем досым'
    assert score_answer('Мен нан сатып алдым.', 'мен нан сатып алдым')['score'] == 1.0
    s = score_answer('Мен нан сатып алдым', 'мен нан алдым')
    assert (s['errors'], s['reference_words'], s['wer'], s['exact']) == (1, 4, 0.25, False)
    assert score_answer('сәлем', 'жоқ жоқ жоқ')['score'] == 0.0


def ok_response(status=200):
    return mock.Mock(status_code=status, text='')


def fake_manager():
    return worker.ModelManager(['whisper-small'], 'cpu', 'kazakh', loader=FakePipe)


def run_task(**kwargs):
    base = {'answer_id': 'a1', 'kind': 'text', 'expected_text': 'Сәлем досым'}
    return worker.process_answer.apply(kwargs={**base, **kwargs})


def test_text_answer_posts_result():
    with mock.patch.object(worker.requests, 'post', return_value=ok_response()) as post, \
            mock.patch.object(worker, 'INTERNAL_KEY', 'k'), mock.patch.object(worker, 'CORE_URL', 'http://core:8000'):
        assert run_task(text='сәлем досым').get() == 200
    args, kw = post.call_args
    assert args[0] == 'http://core:8000/api/internal/ai-results/a1/'
    assert kw['headers'] == {'X-Internal-Key': 'k'}
    assert kw['json']['status'] == 'done'
    assert kw['json']['score'] == 1.0
    assert kw['json']['result']['kind'] == 'text'


AUDIO = base64.b64encode(wav_bytes()).decode()
SPEECH = [(0.1, 0.9)]


def speech_task(segments=SPEECH, manager=None, **kwargs):
    """Устный ответ: VAD и модели подменены, возвращает тело, ушедшее в ядро."""
    with mock.patch.object(worker, '_manager', manager or fake_manager()), \
            mock.patch.object(worker, 'speech_segments', return_value=segments), \
            mock.patch.object(worker.requests, 'post', return_value=ok_response()) as post:
        run_task(kind='speech', audio_b64=kwargs.pop('audio_b64', AUDIO), **kwargs).get()
    return post.call_args.kwargs['json']


def test_read_aloud_pipeline():
    body = speech_task(expected_text='Сәлем от тебе', task='read_aloud')
    assert body['status'] == 'done'
    assert body['transcript'] == 'сәлем от openai/whisper-small'
    r = body['result']
    assert (r['model'], r['audio_duration_s'], r['task'], r['segments']) == ('whisper-small', 1.0, 'read_aloud', [[0.1, 0.9]])
    assert [w['op'] for w in r['words']][:2] == ['ok', 'ok']
    assert len(r['hints']) == 3 and r['pace']['start_s'] == 0.1
    assert body['score'] == r['score']


def test_question_has_no_letters_and_no_score():
    body = speech_task(expected_text='', task='question')
    assert body['status'] == 'done' and body['score'] is None
    assert 'words' not in body['result'] and len(body['result']['hints']) == 3


def test_asr_gets_trimmed_audio():
    manager = fake_manager()
    speech_task(segments=[(0.4, 0.6)], manager=manager)
    pipe = manager._pipes['whisper-small']
    assert len(pipe.calls[0][0]['raw']) == int((0.6 + 0.2 - (0.4 - 0.2)) * 16000)


def test_failures_have_clear_text():
    body = speech_task(audio_b64=base64.b64encode(b'garbage').decode())
    assert (body['status'], body['result']['error_code']) == ('failed', 'bad_audio')
    assert body['error'].startswith('Не удалось прочитать запись')

    body = speech_task(segments=[])
    assert (body['status'], body['result']['error_code']) == ('failed', 'no_speech')
    assert 'не слышно речи' in body['error']

    body = speech_task(max_audio_s=0.4)
    assert body['result']['error_code'] == 'too_long' and 'длиннее 0,4 с' in body['error']

    class Empty(FakePipe):
        def __call__(self, inputs, **kwargs):
            return {'text': ' ... '}
    body = speech_task(manager=worker.ModelManager(['whisper-small'], 'cpu', 'kazakh', loader=Empty))
    assert body['result']['error_code'] == 'not_recognized'

    class Broken(FakePipe):
        def __call__(self, inputs, **kwargs):
            raise RuntimeError('CUDA out of memory')
    body = speech_task(manager=worker.ModelManager(['whisper-small'], 'cpu', 'kazakh', loader=Broken))
    assert body['result']['error_code'] == 'asr_unavailable'
    assert 'CUDA' in body['result']['error_detail'] and 'CUDA' not in body['error']  # ученику — без техники


def test_model_loading_retries_task():
    with mock.patch.object(worker, 'process', side_effect=[worker.ModelNotReady('грузится'), {'status': 'done', 'score': 1}]), \
            mock.patch.object(worker.process_answer, 'retry', wraps=worker.process_answer.retry) as retry, \
            mock.patch.object(worker.requests, 'post', return_value=ok_response()) as post:
        run_task(kind='speech', audio_b64=AUDIO).get()
    assert retry.call_args.kwargs['countdown'] == 15
    assert post.call_args.kwargs['json']['status'] == 'done'


def test_unexpected_error_is_failed_internal():
    with mock.patch.object(worker, 'process', side_effect=KeyError('boom')), \
            mock.patch.object(worker.requests, 'post', return_value=ok_response()) as post:
        run_task(text='сәлем').get()
    body = post.call_args.kwargs['json']
    assert (body['status'], body['result']['error_code']) == ('failed', 'internal')


def test_core_down_retries_send_without_reprocessing():
    responses = [requests.ConnectionError('refused'), ok_response()]
    with mock.patch.object(worker.requests, 'post', side_effect=responses) as post, \
            mock.patch.object(worker, 'process', wraps=worker.process) as process, \
            mock.patch.object(worker.process_answer, 'retry', wraps=worker.process_answer.retry) as retry:
        run_task(text='сәлем').get()
    assert process.call_count == 1          # распознавание не повторяется
    assert post.call_count == 2
    assert retry.call_args.kwargs['kwargs']['_payload'] == post.call_args.kwargs['json']


def test_core_rejects_without_retry():
    with mock.patch.object(worker.requests, 'post', return_value=ok_response(403)) as post:
        assert run_task(text='сәлем').get() == 403
    assert post.call_count == 1
