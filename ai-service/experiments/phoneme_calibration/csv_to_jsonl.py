"""ratings.csv, заполненный учителем (manage.py export_sound_ratings), → data/teacher.jsonl для calibrate.py.

    python experiments/phoneme_calibration/csv_to_jsonl.py путь/к/выгрузке   # папка с ratings.csv и audio/

Аудио копируется в data/teacher/, строки без teacher_score пропускаются. Несколько выгрузок — запустите
по разу на каждую: строки дописываются, повторы (тот же файл, слово, буква) заменяются.
"""
import csv
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(src):
    src = Path(src)
    data = HERE / 'data'
    (data / 'teacher').mkdir(parents=True, exist_ok=True)
    out = data / 'teacher.jsonl'
    records = {}
    if out.exists():
        for line in out.read_text(encoding='utf-8').splitlines():
            if line.strip():
                r = json.loads(line)
                records[r['audio']] = r
    by_file = defaultdict(list)
    with open(src / 'ratings.csv', encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            score = (row.get('teacher_score') or '').strip()
            if not score:
                continue
            if score not in {'1', '2', '3', '4', '5'}:
                raise SystemExit(f"{row['file']} «{row['word']}»: оценка {score!r} — нужна 1…5")
            by_file[row['file']].append(row)
    added = 0
    for name, rows in by_file.items():
        shutil.copyfile(src / 'audio' / name, data / 'teacher' / name)
        key = f'teacher/{name}'
        old = {(x['word'], x['pos']): x for x in records.get(key, {}).get('ratings', [])}
        for r in rows:
            old[(int(r['word_index']), int(r['pos']))] = {'word': int(r['word_index']), 'pos': int(r['pos']),
                                                         'letter': r['letter'], 'score': int(r['teacher_score'])}
            added += 1
        raters = sorted({r['rater'].strip() or 'учитель' for r in rows})
        records[key] = {'audio': key, 'text': rows[0]['text'], 'ratings': list(old.values()),
                        'rater': ', '.join(raters)}
    out.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in records.values()), encoding='utf-8')
    print(f'оценок: {added}, записей в наборе: {len(records)} → {out}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else '.')
