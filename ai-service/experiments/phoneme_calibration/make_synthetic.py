"""Синтетический набор для стартовой калибровки, пока нет записей с оценками учителя.

MMS-TTS (facebook/mms-tts-kaz) читает каждую фразу «прочитайте вслух» из демо-сценариев правильно
и с типичной заменой одного казахского звука (қ→к, ң→н, ә→а …), как у русскоязычного ученика.
Оценки ставятся автоматически: заменённый звук — 1, остальные казахские звуки — 5.

    python experiments/phoneme_calibration/make_synthetic.py   → data/synthetic/*.wav + data/synthetic.jsonl

Это НЕ оценки учителя: синтетический голос, замена — по тексту. Калибровку по нему нужно заменить
калибровкой по data/teacher.jsonl (см. README).
"""
import json
import random
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from transformers import VitsModel, VitsTokenizer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parents[1]))
from app import g2p  # noqa: E402

TTS = 'facebook/mms-tts-kaz'
SUBST = {'қ': 'к', 'ғ': 'г', 'ң': 'н', 'ә': 'а', 'ө': 'о', 'ұ': 'у', 'ү': 'у', 'һ': 'х', 'і': 'и'}
PER_PHRASE = 3      # сколько вариантов с заменой на фразу
RATES = [0.9, 1.0, 1.1]


def phrases():
    data = json.loads((ROOT / 'backend/speaking/fixtures/demo_scenarios.json').read_text(encoding='utf-8'))
    return [s['kz'] for sc in data['scenarios'] for s in sc['steps'] if s.get('type') == 'read_aloud']


def kz_positions(text):
    return [(w, i, ch) for w, word in enumerate(g2p.words(text)) for i, ch in enumerate(word) if ch in g2p.KZ_LETTERS]


def substitute(text, w, pos):
    """Заменить букву pos в слове w (номера — по нормализованному тексту) на русскую."""
    words = g2p.words(text)
    word = words[w]
    words[w] = word[:pos] + SUBST[word[pos]] + word[pos + 1:]
    return ' '.join(words)


def main():
    rnd = random.Random(0)
    tokenizer, model = VitsTokenizer.from_pretrained(TTS), VitsModel.from_pretrained(TTS).eval()
    out_dir = HERE / 'data' / 'synthetic'
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, n = [], 0
    for k, text in enumerate(phrases()):
        positions = kz_positions(text)
        variants = [(None, text)] + [((w, i, ch), substitute(text, w, i))
                                     for w, i, ch in rnd.sample(positions, min(PER_PHRASE, len(positions)))]
        for changed, spoken in variants:
            n += 1
            torch.manual_seed(n)
            model.speaking_rate = RATES[n % len(RATES)]
            with torch.no_grad():
                wav = model(**tokenizer(spoken, return_tensors='pt')).waveform[0].numpy()
            name = f'{k + 1:02d}-{n:03d}.wav'
            sf.write(out_dir / name, wav.astype(np.float32), model.config.sampling_rate)
            ratings = [{'word': w, 'pos': i, 'letter': ch, 'score': 1 if changed == (w, i, ch) else 5}
                       for w, i, ch in positions]
            rows.append({'audio': f'synthetic/{name}', 'text': text, 'spoken': spoken, 'ratings': ratings,
                         'rater': 'синтетика MMS-TTS'})
            print(name, spoken)
    (HERE / 'data' / 'synthetic.jsonl').write_text(
        ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    print(len(rows), 'записей →', HERE / 'data' / 'synthetic.jsonl')


if __name__ == '__main__':
    main()
