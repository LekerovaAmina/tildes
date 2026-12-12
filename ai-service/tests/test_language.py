"""Грамматика и лексика через LLM: разбор ответа модели и место в конвейере (сеть подменяется)."""
from unittest import mock

import pytest

from app import language, worker
from app.analysis import analyze
from tests.test_worker import speech_task

REVIEW = {'grammar': 60, 'vocabulary': 80, 'corrected': 'Музыка менің көңіл-күйімді көтереді.',
          'errors': [{'wrong': 'көңіл-күй көтереді', 'right': 'көңіл-күйімді көтереді', 'why': 'Нужен винительный падеж.'}],
          'comment': 'Следите за окончаниями.'}


def test_parse_fenced_json_and_clamp():
    text = 'Вот оценка:\n```json\n{"grammar": 130, "vocabulary": "70", "corrected": "Иә.", ' \
           '"errors": [{"wrong": "а", "right": "ә", "why": "звук"}, {"wrong": "", "right": "x"}], "comment": "Ок"}\n```'
    r = language.parse(text)
    assert (r['grammar'], r['vocabulary'], r['corrected']) == (100, 70, 'Иә.')
    assert r['errors'] == [{'wrong': 'а', 'right': 'ә', 'why': 'звук'}]  # пустой wrong отброшен


@pytest.mark.parametrize('text', ['без json', '{"grammar": "много"}', '{"vocabulary": 50}'])
def test_parse_rejects_bad_answers(text):
    with pytest.raises(ValueError):
        language.parse(text)


@pytest.fixture(autouse=True)
def no_pause(monkeypatch):
    monkeypatch.setattr(language, '_paused_until', 0.0)


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv('LLM_API_KEY', raising=False)
    with mock.patch.object(language, 'chat') as chat:
        assert language.check_answer('Сұрақ?', 'жауап') is None
    chat.assert_not_called()


def test_second_attempt_after_bad_format(monkeypatch):
    monkeypatch.setenv('LLM_API_KEY', 'k')
    good = '{"grammar": 90, "vocabulary": 85, "corrected": "Иә", "errors": [], "comment": "Жақсы"}'
    with mock.patch.object(language, 'chat', side_effect=['не json', good]) as chat:
        assert language.check_answer('Сұрақ?', 'иә')['grammar'] == 90
    assert chat.call_count == 2
    assert 'Сұрақ?' in chat.call_args.args[0][1]['content']
    with mock.patch.object(language, 'chat', side_effect=language.requests.Timeout('долго')) as chat:
        assert language.check_answer('Сұрақ?', 'иә') is None  # LLM недоступен — проверка без грамматики
    assert chat.call_count == 1  # без повтора: он только задержал бы разбор
    with mock.patch.object(language, 'chat') as chat:
        assert language.check_answer('Сұрақ?', 'иә') is None  # пауза: следующий ответ не ждёт таймаут
    chat.assert_not_called()
    monkeypatch.setattr(language, '_paused_until', 0.0)


def test_review_becomes_hint():
    r = analyze('question', '', 'маған музыка көңіл-күй көтереді', [(0.2, 2.0)], 2.5, REVIEW)
    assert r['review'] == REVIEW
    assert r['hints'][0]['code'] == 'grammar'
    assert r['hints'][0]['text'] == '«көңіл-күй көтереді» → «көңіл-күйімді көтереді»: Нужен винительный падеж.'
    ok = analyze('question', '', 'музыка менің көңіл-күйімді көтереді', [(0.2, 2.0)], 2.5,
                 {**REVIEW, 'grammar': 95, 'errors': []})
    assert 'grammar_ok' in [h['code'] for h in ok['hints']]


def test_worker_checks_only_questions():
    with mock.patch.object(worker, 'check_answer', return_value=REVIEW) as check:
        body = speech_task(expected_text='', task='question', prompt='Сізді не қуантады?')
        assert body['result']['review'] == REVIEW
        assert check.call_args.args == ('Сізді не қуантады?', 'сәлем от openai/whisper-small')
        check.reset_mock()
        speech_task(expected_text='Сәлем от', task='read_aloud')
        check.assert_not_called()
