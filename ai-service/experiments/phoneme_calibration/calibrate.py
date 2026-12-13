"""Калибровка оценки звуков по оценкам учителя: GOP фонемной модели → балл 0…100.

    python experiments/phoneme_calibration/calibrate.py                     # data/teacher.jsonl, если есть,
                                                                            # иначе data/synthetic.jsonl
    python experiments/phoneme_calibration/calibrate.py --data data/teacher.jsonl --write

Строка набора: {"audio": "путь от data/", "text": "что читал ученик",
                "ratings": [{"word": 1, "pos": 0, "letter": "қ", "score": 1…5}], "rater": "кто оценил"}
word/pos — номер слова и буквы в тексте без пунктуации (так их выгружает панель учителя).
Оценка учителя: 4–5 — звук верный, 1–2 — ошибка, 3 — спорно (в подбор не идёт, в корреляцию — идёт).

Что делает:
1. Для каждой записи — app.phonemes.assess: GOP каждого звука.
2. Логистическая регрессия: P(звук верный) = σ(a·GOP + b); балл = 100·P. Отдельные a, b для фонемы —
   если по ней ≥ MIN_PER_CLASS верных и ошибочных оценок (--per-phone).
3. Проверка на фразах, которых не было при подборе (5 частей по фразам): AUC, точность «верно/ошибка»
   при пороге 50, корреляция Спирмена с оценкой учителя 1…5; то же без калибровки — для сравнения.
4. --write — сохранить a, b в app/phoneme_calibration.json (его читает воркер) и отчёт в results/.
"""
import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from app import phonemes  # noqa: E402
from app.asr import decode_audio  # noqa: E402

MIN_PER_CLASS = 8
# Ученику ложная «ошибка» в звуке, который он произнёс верно, обиднее пропущенной: не больше 10 % тревог
MAX_FALSE_ALARM = 0.10
FOLDS = 5


def load(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x.strip()]


def collect(rows, data_dir):
    """[(gop, ipa, letter, оценка учителя, фраза)] для всех оценённых звуков."""
    model, out = phonemes.get_model(), []
    for k, r in enumerate(rows, 1):
        audio = decode_audio((data_dir / r['audio']).read_bytes())
        res = phonemes.assess(audio, r['text'], model)
        by_pos = defaultdict(list)
        for p in (res or {}).get('phones', []):
            by_pos[(p['w'], p['pos'])].append(p)
        for rt in r['ratings']:
            ph = by_pos.get((rt['word'], rt['pos']))
            if ph:  # у буквы может быть 2 звука («у» → [ʊw]) — берём худший
                worst = min(ph, key=lambda p: p['gop'])
                out.append((worst['gop'], worst['ipa'], rt['letter'], rt['score'], r['text']))
        print(f"\r{k}/{len(rows)}", end='', flush=True)
    print()
    return out


def fit(gops, labels, steps=3000, lr=0.1, l2=1e-3):
    """Логистическая регрессия по одному признаку (градиентный спуск, признак нормирован)."""
    x, y = np.asarray(gops, float), np.asarray(labels, float)
    mu, sd = x.mean(), x.std() or 1.0
    z, w, b = (x - mu) / sd, 0.0, 0.0
    for _ in range(steps):
        p = 1 / (1 + np.exp(-(w * z + b)))
        w -= lr * (np.mean((p - y) * z) + l2 * w)
        b -= lr * np.mean(p - y)
    return w / sd, b - w * mu / sd  # обратно к масштабу GOP


def auc(scores, labels):
    pos = [s for s, l in zip(scores, labels) if l]
    neg = [s for s, l in zip(scores, labels) if not l]
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def spearman(a, b):
    if len(set(b)) < 2:
        return None
    ra, rb = (np.argsort(np.argsort(v)) for v in (np.asarray(a), np.asarray(b)))
    return round(float(np.corrcoef(ra, rb)[0, 1]), 3)


def youden(gops, labels):
    """Порог GOP, при котором (найдено ошибок − ложных тревог) наибольшее: ниже порога — «ошибка»."""
    pairs = sorted(zip(gops, labels))
    bad, good = sum(not l for l in labels), sum(labels)
    if not bad or not good:
        return None
    best, best_t, below_bad, below_good = -1.0, pairs[0][0] - 1e-3, 0, 0
    for k, (g, l) in enumerate(pairs):
        below_bad += not l
        below_good += l
        nxt = pairs[k + 1][0] if k + 1 < len(pairs) else g + 1.0
        j = below_bad / bad - below_good / good
        if j > best and nxt > g:
            best, best_t = j, (g + nxt) / 2
    return best_t


def strict(gops, labels, max_false_alarm):
    """Самый высокий порог GOP, при котором ложных тревог (верный звук ниже порога) не больше max_false_alarm."""
    good = sorted(g for g, l in zip(gops, labels) if l)
    if not good or not any(not l for l in labels):
        return None
    k = int(max_false_alarm * len(good))  # столько верных звуков может оказаться ниже порога
    return good[k] - 1e-3 if k < len(good) else good[-1] + 1e-3


def calibration(items, per_phone, max_false_alarm=None):
    """Наклон a — логистическая регрессия. Сдвиг b — так, чтобы балл 50 («ошибка» ниже) пришёлся на порог,
    где ложных тревог не больше max_false_alarm (0 — порог Юдена: больше находит, но и тревог больше).
    Чистая логистика при малой доле ошибок ставит почти всем звукам > 50 и ошибок не находит."""
    max_false_alarm = MAX_FALSE_ALARM if max_false_alarm is None else max_false_alarm
    binary = [(g, ipa, s >= 4) for g, ipa, _, s, _ in items if s != 3]
    a, b = fit([g for g, _, _ in binary], [l for _, _, l in binary])
    gops, labels = [g for g, _, _ in binary], [l for _, _, l in binary]
    t = strict(gops, labels, max_false_alarm) if max_false_alarm else youden(gops, labels)
    if t is not None and a > 0:
        b = -a * t
    cal = {'a': round(a, 4), 'b': round(b, 4), 'per_phone': {}}
    if per_phone:
        by = defaultdict(list)
        for g, ipa, l in binary:
            by[ipa].append((g, l))
        for ipa, xs in by.items():
            if sum(l for _, l in xs) >= MIN_PER_CLASS and sum(not l for _, l in xs) >= MIN_PER_CLASS:
                pa, pb = fit([g for g, _ in xs], [l for _, l in xs])
                cal['per_phone'][ipa] = [round(pa, 4), round(pb, 4)]
    return cal


def flags(sure):
    """sure — [(балл, верен ли звук по учителю)] → доля найденных ошибок и ложных тревог при пороге OK_SCORE."""
    bad = [sc for sc, ok in sure if not ok]
    good = [sc for sc, ok in sure if ok]
    return {'error_recall': round(sum(sc < phonemes.OK_SCORE for sc in bad) / len(bad), 3) if bad else None,
            'false_alarm': round(sum(sc < phonemes.OK_SCORE for sc in good) / len(good), 3) if good else None}


def evaluate(items, cal):
    scores = [phonemes.to_score(g, ipa, {**cal, 'per_phone': cal.get('per_phone', {})}) for g, ipa, *_ in items]
    teacher = [s for *_, s, _ in items]
    sure = [(sc, t >= 4) for sc, t in zip(scores, teacher) if t != 3]
    acc = sum((sc >= phonemes.OK_SCORE) == l for sc, l in sure) / len(sure) if sure else None
    return {'auc': auc([s for s, _ in sure], [l for _, l in sure]),
            'accuracy': round(acc, 3) if acc is not None else None,
            'spearman': spearman(scores, teacher), 'n': len(items), **flags(sure)}


def cross_validate(items, per_phone, max_false_alarm=None):
    phrases = sorted({it[4] for it in items})
    folds = [phrases[i::FOLDS] for i in range(FOLDS)]
    tested = []
    for fold in folds:
        train = [it for it in items if it[4] not in fold]
        test = [it for it in items if it[4] in fold]
        if not train or not test:
            continue
        cal = calibration(train, per_phone, max_false_alarm)
        tested += [(it, phonemes.to_score(it[0], it[1], cal)) for it in test]
    sure = [(sc, it[3] >= 4) for it, sc in tested if it[3] != 3]
    return {'auc': auc([s for s, _ in sure], [l for _, l in sure]),
            'accuracy': round(sum((s >= phonemes.OK_SCORE) == l for s, l in sure) / len(sure), 3) if sure else None,
            'spearman': spearman([sc for _, sc in tested], [it[3] for it, _ in tested]), 'n': len(tested),
            **flags(sure)}


def by_letter(items, cal):
    out = {}
    for letter in sorted({it[2] for it in items}):
        sub = [it for it in items if it[2] == letter]
        ev = evaluate(sub, cal)
        out[letter] = {'n': len(sub), 'errors': sum(it[3] <= 2 for it in sub), 'auc': ev['auc'],
                       'accuracy': ev['accuracy']}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', help='jsonl с оценками (по умолчанию teacher.jsonl, иначе synthetic.jsonl)')
    ap.add_argument('--per-phone', action='store_true', help='отдельные a, b для фонем с достаточным числом оценок')
    ap.add_argument('--skip-letters', default='',
                    help='не учитывать эти буквы (например «і»: в синтетике замена і→и почти не слышна)')
    ap.add_argument('--max-false-alarm', type=float, default=MAX_FALSE_ALARM,
                    help='доля верных звуков, которые можно назвать ошибкой (0 — порог Юдена)')
    ap.add_argument('--write', action='store_true', help='сохранить калибровку в app/phoneme_calibration.json')
    args = ap.parse_args()
    data = Path(args.data) if args.data else (HERE / 'data' / 'teacher.jsonl')
    if not data.is_absolute():
        data = HERE / data if (HERE / data).exists() else Path.cwd() / data
    if not data.exists():
        data = HERE / 'data' / 'synthetic.jsonl'
    rows = load(data)
    source = sorted({r.get('rater', '?') for r in rows})
    print(f'{data.name}: {len(rows)} записей, оценивали: {", ".join(source)}')

    items = collect(rows, data.parent)
    skipped = [it for it in items if it[2] in args.skip_letters]
    items = [it for it in items if it[2] not in args.skip_letters]
    if skipped:
        print(f'не учитываются буквы {args.skip_letters}: {len(skipped)} звуков')
    cal = calibration(items, args.per_phone, args.max_false_alarm)
    report = {
        'data': data.name, 'raters': source, 'skip_letters': args.skip_letters,
        'max_false_alarm': args.max_false_alarm, 'records': len(rows), 'rated_sounds': len(items),
        'errors_rated': sum(it[3] <= 2 for it in items), 'model': phonemes.model_id(),
        'calibration': cal,
        'without_calibration': evaluate(items, {'a': 1.0, 'b': 0.0, 'per_phone': {}}),
        'calibrated_in_sample': evaluate(items, cal),
        'calibrated_cross_validated': cross_validate(items, args.per_phone, args.max_false_alarm),
        'by_letter': by_letter(items, cal),
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))
    results = HERE / 'results'
    results.mkdir(exist_ok=True)
    (results / f'{data.stem}.json').write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    if args.write:
        synthetic = all('синтетика' in s for s in source)
        phonemes.CALIBRATION.write_text(json.dumps({
            **cal, 'model': phonemes.model_id(), 'records': len(rows), 'rated_sounds': len(items),
            'source': ('синтетика MMS-TTS — заменить калибровкой по оценкам учителя' if synthetic
                       else f'оценки учителя ({", ".join(source)})'),
            'cv_auc': report['calibrated_cross_validated']['auc'],
            'skip_letters': args.skip_letters, 'max_false_alarm': args.max_false_alarm,
            'cv_error_recall': report['calibrated_cross_validated'].get('error_recall'),
            'cv_false_alarm': report['calibrated_cross_validated'].get('false_alarm'),
        }, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print('→', phonemes.CALIBRATION)


if __name__ == '__main__':
    main()
