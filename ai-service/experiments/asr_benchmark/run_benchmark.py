"""Сравнение ASR-моделей для казахского: WER и время на запись на CPU и GPU.

    python run_benchmark.py                       # все модели, cpu + cuda (если есть)
    python run_benchmark.py --devices cuda --models whisper-small

Вход: data/manifest.csv + data/audio/*.wav (готовит make_dataset.py).
Выход: results/per_record.csv (каждая запись), results/summary.csv, results/RESULTS.md;
results/runs/<модель>_<устройство>.json — сырые данные каждого прогона.

WER считается после нормализации: нижний регистр, без пунктуации, лишние пробелы убраны.
Время — только распознавание одной записи (модель уже загружена и «прогрета» одним прогоном),
на GPU с torch.cuda.synchronize(). RTF = время распознавания / длительность аудио (<1 — быстрее реального времени).
"""
import argparse
import csv
import gc
import json
import platform
import re
import statistics
import time
import unicodedata
from pathlib import Path

import jiwer
import soundfile as sf
import torch
from transformers import pipeline

HERE = Path(__file__).parent
DATA = HERE / 'data'
RESULTS = HERE / 'results'
RUNS = RESULTS / 'runs'

# Модели подобраны так: LLM предложил список, его id проверены на Hugging Face
# (все три предложенных оказались несуществующими) и заменены реальными аналогами.
MODELS = {
    'whisper-small': {
        'id': 'openai/whisper-small',
        'note': 'многоязычный Whisper 244M, без дообучения на казахском (базовая линия)',
        'whisper': True,
    },
    'wav2vec2-xlsr-kk': {
        'id': 'aismlv/wav2vec2-large-xlsr-kazakh',
        'note': 'XLS-R 300M, CTC, дообучен на казахском',
        'whisper': False,
    },
    'whisper-turbo-kk': {
        'id': 'shyngys879/kazakh-whisper-large-v3-turbo',
        'note': 'Whisper large-v3-turbo 809M, дообучен на казахском (токенизатор — от базовой '
                'openai/whisper-large-v3-turbo: свой сохранён в формате transformers 5)',
        'whisper': True,
        'tokenizer': 'openai/whisper-large-v3-turbo',
    },
}

_PUNCT = re.compile(r'[^\w\s]', re.UNICODE)


def normalize(text):
    text = unicodedata.normalize('NFC', text).lower().replace('ё', 'е')
    text = _PUNCT.sub(' ', text)
    return ' '.join(text.split())


def load_manifest():
    with open(DATA / 'manifest.csv', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        audio, sr = sf.read(DATA / r['file'], dtype='float32')
        assert sr == 16000, f'{r["file"]}: ожидается 16 кГц, а не {sr}'
        r['audio'] = audio
        r['duration_s'] = float(r['duration_s'])
    return rows


def sync(device):
    if device == 'cuda':
        torch.cuda.synchronize()


def run(key, device, records):
    spec = MODELS[key]
    dtype = torch.float16 if device == 'cuda' else torch.float32
    t0 = time.perf_counter()
    extra = {'tokenizer': spec['tokenizer'], 'feature_extractor': spec['tokenizer']} if spec.get('tokenizer') else {}
    asr = pipeline('automatic-speech-recognition', model=spec['id'], device=device, torch_dtype=dtype, **extra)
    sync(device)
    load_s = time.perf_counter() - t0
    kwargs = {'generate_kwargs': {'language': 'kazakh', 'task': 'transcribe'}} if spec['whisper'] else {}

    def transcribe(audio):
        return asr({'raw': audio, 'sampling_rate': 16000}, **kwargs)['text']

    transcribe(records[0]['audio'])  # прогрев: первый вызов дольше из-за инициализации
    out = []
    for r in records:
        sync(device)
        t = time.perf_counter()
        hyp = transcribe(r['audio'])
        sync(device)
        dt = time.perf_counter() - t
        ref_n, hyp_n = normalize(r['text']), normalize(hyp)
        out.append({'model': key, 'device': device, 'id': r['id'], 'duration_s': r['duration_s'],
                    'time_s': round(dt, 3), 'rtf': round(dt / r['duration_s'], 3),
                    'wer': round(jiwer.wer(ref_n, hyp_n), 3), 'reference': r['text'], 'hypothesis': hyp.strip()})
        print(f'  {r["id"]} {dt:6.2f} c  WER {out[-1]["wer"]:.2f}  {hyp.strip()}', flush=True)

    vram = round(torch.cuda.max_memory_allocated() / 2**30, 2) if device == 'cuda' else None
    refs = [normalize(r['reference']) for r in out]
    hyps = [normalize(r['hypothesis']) for r in out]
    times = [r['time_s'] for r in out]
    summary = {
        'model': key, 'hf_id': spec['id'], 'device': device, 'dtype': str(dtype).replace('torch.', ''),
        'wer': round(jiwer.wer(refs, hyps), 4), 'cer': round(jiwer.cer(refs, hyps), 4),
        'time_per_record_s': round(statistics.mean(times), 3), 'time_median_s': round(statistics.median(times), 3),
        'rtf': round(sum(times) / sum(r['duration_s'] for r in out), 3),
        'load_s': round(load_s, 1), 'peak_vram_gb': vram,
    }
    del asr
    gc.collect()
    if device == 'cuda':
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
    return out, summary


def write_results(per_record, summaries, devices):
    RESULTS.mkdir(exist_ok=True)
    for name, rows in (('per_record.csv', per_record), ('summary.csv', summaries)):
        with open(RESULTS / name, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    total = sum(r['duration_s'] for r in per_record if r['model'] == summaries[0]['model']
                and r['device'] == summaries[0]['device'])
    gpu = torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'нет'
    lines = [
        '# ASR для казахского: WER и время на запись', '',
        f'- Данные: 20 записей, {total:.0f} c речи. Тексты сгенерированы LLM, речь синтезирована '
        '`facebook/mms-tts-kaz` (один синтетический голос) — см. `make_dataset.py`.',
        f'- CPU: {platform.processor() or platform.machine()}; GPU: {gpu}; torch {torch.__version__}.',
        '- Время — распознавание одной записи после прогрева; RTF = время / длительность аудио.', '',
        '| Модель | Устройство | WER | CER | Время на запись, c (среднее / медиана) | RTF | Загрузка, c | Пик VRAM, ГБ |',
        '|---|---|---|---|---|---|---|---|',
    ]
    for s in summaries:
        lines.append(f'| `{s["hf_id"]}` | {s["device"]} ({s["dtype"]}) | {s["wer"]:.1%} | {s["cer"]:.1%} | '
                     f'{s["time_per_record_s"]:.2f} / {s["time_median_s"]:.2f} | {s["rtf"]:.3f} | {s["load_s"]} | '
                     f'{s["peak_vram_gb"] if s["peak_vram_gb"] is not None else "—"} |')
    lines += ['', '## Модели', ''] + [f'- `{m["id"]}` — {m["note"]}' for m in MODELS.values()]
    lines += ['', f'Устройства прогона: {", ".join(devices)}. Подробно по каждой записи — `per_record.csv`.', '']
    (RESULTS / 'RESULTS.md').write_text('\n'.join(lines), encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--models', nargs='+', choices=list(MODELS), default=list(MODELS))
    p.add_argument('--devices', nargs='+', choices=['cpu', 'cuda'],
                   default=['cpu', 'cuda'] if torch.cuda.is_available() else ['cpu'])
    args = p.parse_args()
    if 'cuda' in args.devices and not torch.cuda.is_available():
        p.error('CUDA недоступна')

    records = load_manifest()
    per_record, summaries = [], []
    for key in args.models:
        for device in args.devices:
            print(f'== {key} on {device}', flush=True)
            out, s = run(key, device, records)
            # сохраняем сразу: если следующая модель упадёт, этот прогон не потеряется
            RUNS.mkdir(parents=True, exist_ok=True)
            (RUNS / f'{key}_{device}.json').write_text(
                json.dumps({'summary': s, 'records': out}, ensure_ascii=False, indent=1), encoding='utf-8')
            print(f'   WER {s["wer"]:.1%}  {s["time_per_record_s"]:.2f} c/запись  RTF {s["rtf"]}', flush=True)
    # таблица — по всем сохранённым прогонам (можно догонять отдельные модели через --models)
    for key in MODELS:
        for device in ('cpu', 'cuda'):
            f = RUNS / f'{key}_{device}.json'
            if f.exists():
                run_data = json.loads(f.read_text(encoding='utf-8'))
                summaries.append(run_data['summary'])
                per_record += run_data['records']
    write_results(per_record, summaries, sorted({s['device'] for s in summaries}))
    print(f'Готово: {RESULTS / "RESULTS.md"}')


if __name__ == '__main__':
    main()
