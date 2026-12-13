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
    monkeypatch.setattr(language, '_paused_until', {})
    monkeypatch.setattr(language.morph, 'analyze_words', lambda ws: None)  # apertium в тестах — только где подменён
    monkeypatch.setattr(language.morph, 'unknown_words', lambda t: None)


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


LOCAL_OK = {'grammar': 60, 'vocabulary': 80, 'corrected': 'Мен Алматыдан келдім.',
            'errors': [{'wrong': 'алматыда келдім', 'right': 'Алматыдан келдім', 'why': 'Откуда — исходный падеж «-дан».'}],
            'comment': 'Следите за падежами.'}


def test_strict_parse_accepts_schema_json():
    import json
    r = language.parse(json.dumps(LOCAL_OK, ensure_ascii=False), strict=True)
    assert r['errors'][0]['right'] == 'Алматыдан келдім'


@pytest.mark.parametrize('bad', [
    '```json\n{"grammar": 1}\n```',                                       # обёртка — не чистый JSON
    '{"grammar": "60", "vocabulary": 80, "corrected": "", "errors": [], "comment": ""}',  # оценка строкой
    '{"grammar": 160, "vocabulary": 80, "corrected": "", "errors": [], "comment": ""}',   # вне 0…100
    '{"grammar": 60, "vocabulary": 80, "corrected": "", "errors": [], "comment": "Жақсы, бәрі дұрыс"}',  # не по-русски
    '{"grammar": 60, "vocabulary": 80, "errors": [], "comment": ""}',     # нет corrected
    '{"grammar": 60, "vocabulary": 80, "corrected": "", "errors": [1,2,3,4], "comment": ""}',
])
def test_strict_parse_rejects(bad):
    with pytest.raises(ValueError):
        language.parse(bad, strict=True)


def test_russian_check_allows_quoted_kazakh():
    assert language._russian('Нужно «Алматыдан»: исходный падеж на «-дан».')
    assert not language._russian('Сөз дұрыс емес')


def test_local_model_gets_schema_and_falls_back_to_proxy(monkeypatch):
    import json
    monkeypatch.setenv('LLM_PROVIDER', 'local,proxy')
    monkeypatch.setenv('OLLAMA_URL', 'http://ollama:11434')
    monkeypatch.setenv('LLM_API_KEY', 'k')
    resp = mock.Mock(status_code=200)
    resp.json.return_value = {'message': {'content': json.dumps(LOCAL_OK, ensure_ascii=False)}}
    resp.raise_for_status.return_value = None
    with mock.patch.object(language.requests, 'post', return_value=resp) as post:
        r = language.check_answer('Сіз қайдан келдіңіз?', 'мен алматыда келдім')
    url, body = post.call_args.args[0], post.call_args.kwargs['json']
    assert url == 'http://ollama:11434/api/chat' and body['format'] == language.SCHEMA and body['stream'] is False
    assert (r['checker']['provider'], r['checker']['model']) == ('local', 'gemma3:4b')
    assert r['errors'][0]['verified'] is None  # apertium в этом тесте недоступен — правка не проверена, но показана

    proxy_answer = '{"grammar": 70, "vocabulary": 70, "corrected": "иә", "errors": [], "comment": "Хорошо."}'
    with mock.patch.object(language, 'chat', side_effect=[language.requests.ConnectionError('нет ollama'), proxy_answer]) as chat:
        r = language.check_answer('Сұрақ?', 'иә')
    assert [c.args[1] for c in chat.call_args_list] == ['local', 'proxy']
    assert r['checker']['provider'] == 'proxy'


def test_verify_drops_invented_and_misplaced_fixes(monkeypatch):
    known = {'алматыдан': ['Алматы<np><top><abl>'], 'келдім': ['кел<v><iv><past><p1><sg>'], 'мен': ['мен<prn>']}
    monkeypatch.setattr(language.morph, 'analyze_words', lambda ws: {w.lower(): known.get(w.lower(), []) for w in ws})
    monkeypatch.setattr(language.morph, 'unknown_words', lambda t: [])
    review = {'grammar': 50, 'vocabulary': 80, 'corrected': 'Мен Алматыдантан келдім.', 'comment': 'Падежи.',
              'errors': [{'wrong': 'алматыда', 'right': 'Алматыдан', 'why': 'Исходный падеж.'},
                         {'wrong': 'келдім', 'right': 'келдімтұғын', 'why': 'Выдуманная форма.'},
                         {'wrong': 'студентпін', 'right': 'студент', 'why': 'Этого слова нет в ответе.'}]}
    r = language.verify(review, 'Сіз қайдан келдіңіз?', 'мен алматыда келдім')
    assert [(e['wrong'], e['verified']) for e in r['errors']] == [('алматыда', True)]
    assert r['checker']['dropped'] == 2
    assert r['corrected'] == 'мен Алматыдан келдім'  # «Алматыдантан» неизвестно — собрано из проверенной правки
