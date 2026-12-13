"""Оценка проверки грамматики на размеченном наборе (data/answers.jsonl, 50 ответов).

    python experiments/grammar_eval/run_eval.py --provider local          # Ollama (OLLAMA_URL, LOCAL_LLM_MODEL)
    python experiments/grammar_eval/run_eval.py --provider proxy          # внешний прокси (LLM_*)

Каждый ответ проверяется одним запросом к модели; метрики считаются дважды — по сырому ответу модели
и после проверки apertium-kaz (app/language.verify), чтобы было видно, что даёт морфология.

Метрики:
  json_ok        — доля ответов модели, прошедших строгую схему с первой попытки (для local)
  detection      — нашла ли модель ошибки там, где они есть (recall), и не нашла там, где их нет
  false_alarm    — доля верных ответов (20 «без ошибок» + 4 «распознавание»), где модель что-то «исправила»
  error_recall   — доля размеченных ошибок, найденных моделью (совпал фрагмент wrong)
  fix_accuracy   — из найденных: исправление right совпало с разметкой
  error_precision— доля исправлений модели, которые соответствуют размеченной ошибке
Результат: results/<provider>-<модель>.json и строка в results/summary.md.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))  # ai-service/ — чтобы импортировать app.*

from app import language, morph  # noqa: E402


def tokens(text):
    return set(language._norm(text).split())


def match(pred, gold):
    """Исправление модели относится к размеченной ошибке: фрагменты wrong пересекаются по словам."""
    return bool(tokens(pred['wrong']) & tokens(gold['wrong']))


def same_fix(pred, gold):
    return language._norm(pred['right']) == language._norm(gold['right']) or tokens(gold['right']) <= tokens(pred['right'])


def score(rows, key):
    """Метрики по списку {gold, <key>: review}; review None — модель не ответила."""
    answered = [r for r in rows if r[key] is not None]
    erroneous = [r for r in answered if r['gold']['has_errors']]
    clean = [r for r in answered if not r['gold']['has_errors']]
    gold_total = sum(len(r['gold']['errors']) for r in erroneous)
    found = fixed = pred_total = pred_ok = 0
    for r in answered:
        preds, golds = r[key]['errors'], r['gold']['errors']
        pred_total += len(preds)
        pred_ok += sum(any(match(p, g) for g in golds) for p in preds)
        for g in golds:
            hit = [p for p in preds if match(p, g)]
            found += bool(hit)
            fixed += any(same_fix(p, g) for p in hit)
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    return {
        'answered': len(answered),
        'detection_recall': pct(sum(bool(r[key]['errors']) for r in erroneous), len(erroneous)),
        'false_alarm': pct(sum(bool(r[key]['errors']) for r in clean), len(clean)),
        'error_recall': pct(found, gold_total),
        'fix_accuracy': pct(fixed, found),
        'error_precision': pct(pred_ok, pred_total),
        'false_alarm_asr': pct(sum(bool(r[key]['errors']) for r in clean if r['gold']['category'] == 'распознавание'),
                               sum(r['gold']['category'] == 'распознавание' for r in clean)),
    }


def run(provider, limit=None, delay=0.0):
    gold = [json.loads(line) for line in (HERE / 'data' / 'answers.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    rows, times, first_ok = [], [], 0
    for g in gold[:limit]:
        messages = [{'role': 'system', 'content': language.SYSTEM},
                    {'role': 'user', 'content': f"Вопрос: {g['question']}\nОтвет ученика: {g['answer']}"}]
        raw, err, t0 = None, '', time.monotonic()
        attempt = waits = 0
        while attempt < 2:
            try:
                raw = language.parse(language.chat(messages, provider), strict=provider == 'local')
                first_ok += attempt == 0
                break
            except language.requests.HTTPError as e:  # 429 — лимит бесплатного провайдера: ждём, попытку не тратим
                err = f'HTTPError: {e}'[:200]
                if e.response is not None and e.response.status_code == 429 and waits < 6:
                    waits += 1
                    time.sleep(20)
                    continue
                break
            except Exception as e:  # noqa: BLE001 — в отчёт, а не падение всего прогона
                err = f'{type(e).__name__}: {e}'[:200]
                attempt += 1
        times.append(time.monotonic() - t0)
        time.sleep(delay)
        checked = language.verify(raw, g['question'], g['answer']) if raw else None
        rows.append({'id': g['id'], 'gold': g, 'raw': raw, 'checked': checked, 'error': '' if raw else err,
                     'seconds': round(times[-1], 1)})
        mark = '—' if raw is None else f"{len(raw['errors'])}→{len(checked['errors'])}"
        print(f"{g['id']:>2} {times[-1]:5.1f}с ошибок {mark:5} эталон {len(g['errors'])}  {g['answer'][:50]}", flush=True)
    return rows, {
        'provider': provider, 'model': language.model_name(provider), 'apertium': morph.is_available(),
        'n': len(rows), 'json_ok_first_try': round(100 * first_ok / len(rows), 1),
        'seconds_median': round(statistics.median(times), 1), 'seconds_max': round(max(times), 1),
        'llm': score(rows, 'raw'), 'llm+apertium': score(rows, 'checked'),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--provider', default='local', choices=['local', 'proxy'])
    ap.add_argument('--limit', type=int)
    ap.add_argument('--delay', type=float, default=0.0, help='пауза между запросами, с (лимиты бесплатных моделей)')
    args = ap.parse_args()
    rows, summary = run(args.provider, args.limit, args.delay)
    out = HERE / 'results' / f"{args.provider}-{summary['model'].replace(':', '_').replace('/', '_')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    if summary['llm']['answered'] < summary['n']:
        print(f"!!! модель ответила на {summary['llm']['answered']} из {summary['n']} — в summary.md не пишу")
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return
    a, b = summary['llm'], summary['llm+apertium']
    line = (f"| {summary['provider']} | {summary['model']} | {'да' if summary['apertium'] else 'нет'} | {summary['json_ok_first_try']} "
            f"| {summary['seconds_median']} | {a['detection_recall']} | {a['false_alarm']} → {b['false_alarm']} "
            f"| {a['error_recall']} → {b['error_recall']} | {a['fix_accuracy']} → {b['fix_accuracy']} "
            f"| {a['error_precision']} → {b['error_precision']} |")
    summary_md = HERE / 'results' / 'summary.md'
    if not summary_md.exists():
        summary_md.write_text(
            '| модель | | apertium | JSON с 1-й попытки, % | с/ответ (медиана) | находит ошибку в ответе, % '
            '| ложные исправления, % (LLM → +apertium) | найдено ошибок, % | верное исправление, % | точность исправлений, % |\n'
            '|---|---|---|---|---|---|---|---|---|---|\n', encoding='utf-8')
    with summary_md.open('a', encoding='utf-8') as f:
        f.write(line + '\n')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print('→', out)


if __name__ == '__main__':
    main()
