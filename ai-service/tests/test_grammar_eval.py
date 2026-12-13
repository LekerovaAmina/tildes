"""Метрики оценки грамматики (experiments/grammar_eval/run_eval.py) и целостность размеченного набора."""
import importlib.util
import json
from pathlib import Path

EVAL = Path(__file__).resolve().parents[1] / 'experiments' / 'grammar_eval'
spec = importlib.util.spec_from_file_location('run_eval', EVAL / 'run_eval.py')
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)


def review(*errors):
    return {'errors': [{'wrong': w, 'right': r, 'why': ''} for w, r in errors]}


def test_score():
    gold_bad = {'has_errors': True, 'category': 'падеж', 'errors': [{'wrong': 'алматыдан', 'right': 'Алматыда'}]}
    gold_ok = {'has_errors': False, 'category': 'без ошибок', 'errors': []}
    gold_asr = {'has_errors': False, 'category': 'распознавание', 'errors': []}
    rows = [
        {'gold': gold_bad, 'raw': review(('алматыдан', 'алматыда'), ('оқыдым', 'оқыдым ғой'))},  # нашла и лишнее
        {'gold': gold_ok, 'raw': review()},
        {'gold': gold_asr, 'raw': review(('от басым', 'отбасым'))},                               # ложная правка
        {'gold': gold_bad, 'raw': None},                                                             # не ответила
    ]
    m = run_eval.score(rows, 'raw')
    assert m['answered'] == 3
    assert (m['detection_recall'], m['error_recall'], m['fix_accuracy']) == (100.0, 100.0, 100.0)
    assert (m['false_alarm'], m['false_alarm_asr']) == (50.0, 100.0)
    assert m['error_precision'] == 33.3  # 1 из 3 правок относится к настоящей ошибке


def test_dataset_is_consistent():
    rows = [json.loads(x) for x in (EVAL / 'data' / 'answers.jsonl').read_text(encoding='utf-8').splitlines() if x]
    assert len(rows) == 50 and [r['id'] for r in rows] == list(range(1, 51))
    for r in rows:
        assert r['has_errors'] == bool(r['errors'])
        for e in r['errors']:  # размеченный фрагмент действительно есть в ответе
            assert f" {e['wrong'].lower()} " in f" {r['answer']} ", (r['id'], e)
