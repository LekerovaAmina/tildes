"""Готовит 20 тестовых записей: эталонные тексты (data/references.json) -> wav через TTS.

Тексты сгенерированы LLM (через прокси FreeLLMAPI, модель ovh/Qwen3.5-397B-A17B).
Живых записей с согласием пока нет, поэтому речь синтезируется моделью facebook/mms-tts-kaz
(VITS, лицензия CC-BY-NC-4.0 — только для внутренних экспериментов). Чтобы записи не были
одинаковыми, у каждой свой seed и темп речи.

    python make_dataset.py            # -> data/audio/01.wav … 20.wav, data/manifest.csv
"""
import csv
import json
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from transformers import VitsModel, VitsTokenizer

HERE = Path(__file__).parent
DATA = HERE / 'data'
TTS_MODEL = 'facebook/mms-tts-kaz'
SPEAKING_RATES = [0.9, 1.0, 1.1, 0.95, 1.05]


def main():
    texts = json.loads((DATA / 'references.json').read_text(encoding='utf-8'))
    tokenizer = VitsTokenizer.from_pretrained(TTS_MODEL)
    model = VitsModel.from_pretrained(TTS_MODEL).eval()
    sr = model.config.sampling_rate  # 16 кГц — то, что ждут ASR-модели

    (DATA / 'audio').mkdir(parents=True, exist_ok=True)
    rows = []
    for i, text in enumerate(texts, 1):
        torch.manual_seed(i)
        model.speaking_rate = SPEAKING_RATES[i % len(SPEAKING_RATES)]
        inputs = tokenizer(text, return_tensors='pt')
        with torch.no_grad():
            wav = model(**inputs).waveform[0].numpy()
        wav = (wav / max(1e-6, np.abs(wav).max()) * 0.9).astype(np.float32)
        name = f'{i:02d}.wav'
        sf.write(DATA / 'audio' / name, wav, sr, subtype='PCM_16')
        rows.append({'id': f'{i:02d}', 'file': f'audio/{name}', 'duration_s': round(len(wav) / sr, 2),
                     'speaking_rate': model.speaking_rate, 'text': text})
        print(f'{name}  {rows[-1]["duration_s"]:5.2f} c  {text}')

    with open(DATA / 'manifest.csv', 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f'{len(rows)} записей, всего {sum(r["duration_s"] for r in rows):.1f} c')


if __name__ == '__main__':
    main()
