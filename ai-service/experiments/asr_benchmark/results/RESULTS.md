# ASR для казахского: WER и время на запись

- Данные: 20 записей, 83 c речи. Тексты сгенерированы LLM, речь синтезирована `facebook/mms-tts-kaz` (один синтетический голос) — см. `make_dataset.py`.
- CPU: Intel64 Family 6 Model 154 Stepping 3, GenuineIntel; GPU: NVIDIA GeForce RTX 3050 Laptop GPU; torch 2.6.0+cu124.
- Время — распознавание одной записи после прогрева; RTF = время / длительность аудио.

| Модель | Устройство | WER | CER | Время на запись, c (среднее / медиана) | RTF | Загрузка, c | Пик VRAM, ГБ |
|---|---|---|---|---|---|---|---|
| `openai/whisper-small` | cpu (float32) | 63.0% | 51.2% | 11.71 / 5.83 | 2.804 | 3.5 | — |
| `openai/whisper-small` | cuda (float16) | 63.0% | 51.2% | 1.10 / 0.63 | 0.263 | 5.4 | 0.83 |
| `aismlv/wav2vec2-large-xlsr-kazakh` | cpu (float32) | 28.1% | 5.1% | 0.57 / 0.52 | 0.136 | 1.5 | — |
| `aismlv/wav2vec2-large-xlsr-kazakh` | cuda (float16) | 28.1% | 5.1% | 0.03 / 0.03 | 0.008 | 2.2 | 0.69 |
| `shyngys879/kazakh-whisper-large-v3-turbo` | cpu (float32) | 9.6% | 2.2% | 10.40 / 10.04 | 2.492 | 8.9 | — |
| `shyngys879/kazakh-whisper-large-v3-turbo` | cuda (float16) | 9.6% | 2.2% | 0.52 / 0.48 | 0.124 | 8.3 | 1.72 |

## Модели

- `openai/whisper-small` — многоязычный Whisper 244M, без дообучения на казахском (базовая линия)
- `aismlv/wav2vec2-large-xlsr-kazakh` — XLS-R 300M, CTC, дообучен на казахском
- `shyngys879/kazakh-whisper-large-v3-turbo` — Whisper large-v3-turbo 809M, дообучен на казахском (токенизатор — от базовой openai/whisper-large-v3-turbo: свой сохранён в формате transformers 5)

Устройства прогона: cpu, cuda. Подробно по каждой записи — `per_record.csv`.
