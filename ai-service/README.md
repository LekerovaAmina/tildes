# ai-service

ИИ-сервис Tildes: распознавание казахской речи и проверка ответов. Две части из одного образа:

- **HTTP API** (FastAPI, сервис `ai`) — `/health` и отладочный `/v1/transcribe`;
- **воркер Celery** (сервис `ai-worker`) — выполняет задачи `ai.process_answer`, которые кладёт ядро.

## Очередь: ядро → Redis → воркер → ядро

```
core  POST /api/ai/answers/ ─► ai_answers (pending) ─► Redis, очередь ai: ai.process_answer
                                                              │
ai-worker  распознать речь (если аудио) → сравнить с эталоном (WER → score 0…1)
                                                              │
core  POST /api/internal/ai-results/<id>/  ◄── X-Internal-Key ┘   → ai_answers (done | failed)
```

- Аргументы задачи: `answer_id`, `kind` (`speech`/`text`), `expected_text`, `text`, `audio_b64`, `max_audio_s`, `task` (`read_aloud`/`question`), `prompt` (текст вопроса для проверки LLM). Код ядра — `backend/learning/ai.py`, воркера — `app/worker.py`.
- Результат: `{status: done|failed, transcript, score, result, error}`.

### Конвейер устного ответа (`app/worker.py`, `app/vad.py`, `app/analysis.py`)

1. **Декодирование** (ffmpeg) и проверка длины по `max_audio_s` шага.
2. **VAD** — Silero VAD (пакет `silero-vad`, CPU, ~2 МБ); если пакета нет — простой детектор по энергии. Находит участки речи; если речи нет — `failed/no_speech`. ASR получает запись без тишины по краям.
3. **ASR** — модель из `ASR_MODELS`.
4. **read_aloud: сравнение с эталоном** — выравнивание по словам (`words`: ok / sub / del / ins), затем по буквам внутри слов. Для казахских букв ә ғ қ ң ө ұ ү һ і считается `letters` `{буква: {total, ok[, score]}}` и `letter_errors` (`қ → к в слове «қуанышты»`), плюс `cer`.
4б. **read_aloud: оценка каждого звука** (`app/g2p.py`, `app/phonemes.py`). Без неё буквы проверяются по распознанному тексту (если ASR услышала «кун», значит «ү» прозвучало как «у»), но ASR часто сама «исправляет» произношение и пишет правильное слово.
    - **Ожидаемые фонемы**: казахская кириллица → МФА (`g2p.to_phones`). У каждой фонемы есть буква, номер слова и позиция. «у» → [w]/[ʊw]/[yw], «и» → [əj]/[ɪj] по сингармонизму, «е» в начале слова → [je].
    - **Фонемное распознавание**: `PHONEME_MODEL` (по умолчанию `facebook/wav2vec2-xlsr-53-espeak-cv-ft`, wav2vec2-CTC с МФА-словарём, Apache-2.0, ~1,3 ГБ) даёт вероятности фонем на каждые 20 мс.
    - **Выравнивание**: CTC-Витерби ожидаемых фонем по кадрам даёт `start`/`end` звука. Свободное распознавание выравнивается с эталоном и показывает, что прозвучало вместо звука (`heard_letter`).
    - **GOP**: насколько эталон вероятнее, чем тот же текст с типичной заменой звука (`g2p.CONFUSIONS`: қ→к/х, ң→н, ә→а/е …) или без него. Допустимые варианты (`g2p.VARIANTS`, например «ғ» как [ɣ]) ошибкой не считаются.
    - **Балл 0…100** = `100·σ(a·GOP + b)`; `a`, `b` (и при желании свои для отдельных фонем) — из `app/phoneme_calibration.json`, его пишет `experiments/phoneme_calibration/calibrate.py --write`. Калибровка ставит балл 50 на порог, где верных звуков ниже него не больше 10 % (`--max-false-alarm`): звук ниже 50 — уверенная ошибка. В разборе ошибкой считается и буква, не совпавшая в распознанном тексте (балл модели строгий, явные замены в тексте не теряются).
    - В `result`: `phones` (все звуки эталона с баллом), `phones_score` (средний), `phoneme_model`. `letters`/`letter_errors` берутся из баллов звуков. Модель не загрузилась или `PHONEME_SCORING=0` — проверка по тексту, как раньше.
    - CPU: ~0,5–1 с на фразу поверх ASR.
4а. **question: грамматика и лексика через LLM** (`app/language.py`). Модель получает вопрос и распознанный ответ и возвращает `review`: `grammar` и `vocabulary` (0…100), `corrected` (как сказать правильно), до 3 `errors` (`wrong → right`, `why` по-русски), `comment` по-русски, `checker` (кто проверял). Главная ошибка становится подсказкой `grammar`.
    - **Модели** — `LLM_PROVIDER`, порядок через запятую (в compose `local,proxy`): `local` — Ollama в контейнере `ollama` (`OLLAMA_URL`, `LOCAL_LLM_MODEL`, по умолчанию `gemma3:4b`, `LOCAL_LLM_TIMEOUT`), текст ответа не уходит с сервера; `proxy` — прокси FreeLLMAPI (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT`). Не ответила первая — берётся следующая; не ответила ни одна — разбор без грамматики (не ошибка). Модель, которая не ответила, 5 минут не вызывается.
    - **Строгий JSON** (local): Ollama генерирует ответ по JSON-схеме `SCHEMA` (поле `format` в `/api/chat`), затем `parse(strict=True)` проверяет типы, диапазоны 0…100, не больше 3 ошибок и что объяснения по-русски (без казахских букв вне кавычек). Не прошло — вторая попытка, потом следующая модель.
    - **apertium-kaz** (`app/morph.py`, ставится в Dockerfile из apt-репозитория Apertium): исправление остаётся, только если фрагмент `wrong` есть в ответе ученика, а новые слова в `right` — существующие казахские словоформы. Иначе оно отбрасывается (`checker.dropped`), а «как говорят» собирается из проверенных правок. У оставшихся ошибок `verified: true` (`null` — apertium недоступен, например при запуске без Docker).
    - **Оценка качества** — `experiments/grammar_eval` (50 размеченных ответов).
5. **Паузы и темп** (`pace`): начало речи, паузы от 0,5 с внутри ответа, самая длинная, слова в минуту (`tempo`: slow < 60, fast > 160).
6. **3 подсказки** (`hints`: `{code, kind: fix|good|tip, text}`) по шаблонам: буквы, пропущенные/другие слова, короткий ответ на вопрос, длинная пауза, поздний старт, темп. Сначала что исправить — поочерёдно из разных тем, потом что получилось, потом общие советы.

Ошибки → `status: failed`, в `error` текст для ученика, в `result.error_code` причина: `bad_audio`, `too_long`, `no_speech`, `not_recognized`, `asr_unavailable`, `internal`. Модель ещё грузится — задача повторяется через 15 с (до 8 раз).
- Если ядро недоступно, воркер повторяет только отправку (до 8 раз, пауза растёт до 5 мин), речь заново не распознаётся. На 400/403/404 повторов нет.
- `AI_INTERNAL_KEY` — общий секрет ядра и воркера, лежит в `infra/.env`. Если он пуст, ядро отклоняет все результаты.

## HTTP API

| Метод | Путь | Что делает |
|---|---|---|
| GET | `/health` | статус сервиса, устройство (cpu/cuda) и какие модели загружены (`not_loaded` / `loading` / `ready` / `error`) |
| POST | `/v1/transcribe` | для отладки: распознать аудиофайл. multipart: `file` (wav, webm, ogg, mp3, m4a…), `model` (необязательно), `language` (для Whisper, по умолчанию `kazakh`) |

Интерактивная документация — `/docs`.

## Запуск в Docker

Сервис в `infra/docker-compose.yml` под профилем `ai` и без профиля не стартует:

```powershell
docker compose -f infra/docker-compose.yml --profile ai up -d --build ai ai-worker
```

После изменения `backend/requirements.txt` (добавлен celery) нужна пересборка ядра: `docker compose -f infra/docker-compose.yml up -d --build core`.

API — http://localhost:8001/docs. При первом запуске модель качается с Hugging Face в том `hfmodels` (`wav2vec2-xlsr-kk` — 1,3 ГБ), пока `/health` показывает `loading`.

```powershell
curl.exe http://localhost:8001/health
curl.exe -F "file=@ai-service/experiments/asr_benchmark/data/audio/01.wav" http://localhost:8001/v1/transcribe
```

## Настройки (env)

| Переменная | По умолчанию | |
|---|---|---|
| `ASR_MODELS` | `wav2vec2-xlsr-kk` | через запятую: ключи из `app/asr.py` (`wav2vec2-xlsr-kk`, `whisper-turbo-kk`, `whisper-small`) или id с Hugging Face; первая — модель по умолчанию |
| `ASR_DEVICE` | `auto` | `cpu`, `cuda` или `auto` |
| `ASR_PRELOAD` | `1` | грузить модели при старте (в фоне); `0` — при первом запросе |
| `ASR_LANGUAGE` | `kazakh` | язык для Whisper-моделей |
| `MAX_UPLOAD_MB` / `MAX_AUDIO_S` | `25` / `120` | лимиты на файл |
| `CELERY_BROKER_URL` | `redis://localhost:6379/0` | воркер: брокер |
| `CORE_URL` | `http://localhost:8000` | воркер: куда слать результаты |
| `AI_INTERNAL_KEY` | — | воркер: заголовок X-Internal-Key |
| `PHONEME_SCORING` | `1` | воркер: оценка каждого звука при чтении вслух; `0` — буквы только по тексту |
| `PHONEME_MODEL` | `facebook/wav2vec2-xlsr-53-espeak-cv-ft` | фонемная модель (wav2vec2-CTC с МФА-словарём) |
| `TTS_MODEL` | `facebook/mms-tts-kaz` | голос персонажа (VITS); лицензия MMS-TTS — CC-BY-NC 4.0, для коммерческого сервиса нужен другой |

Образ собирается с CPU-версией torch. Для GPU нужна сборка с `--build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu124`, `ASR_DEVICE=cuda` и доступ контейнера к видеокарте (`gpus: all` в compose).

## Локально и тесты

```powershell
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements-dev.txt
python -m pytest
uvicorn app.main:app --port 8001
celery -A app.worker worker -Q ai -c 1 --pool=solo   # на Windows нужен --pool=solo
```

Нужен Python 3.10–3.13: под 3.14+ сборок torch пока нет. Тесты подменяют модели заглушкой, сеть не нужна.

## Озвучка реплик персонажа (`app/tts.py`, задача `ai.synthesize_step`)

Вопросы персонажа синтезируются заранее, когда учитель сохраняет сценарий (ядро: `backend/speaking/tts.py`), а не во время звонка.
Воркер получает `{step_id, text}`. Цифры он заменяет казахскими словами, затем синтезирует речь моделью `TTS_MODEL` (MMS-TTS kaz, ~140 МБ, CPU ~0,8 с на фразу) и выравнивает громкость. Результат — mp3 48 кбит/с через ffmpeg, ~6 КБ на секунду.
Ответ уходит в `POST {CORE_URL}/api/internal/tts-results/<step_id>/` вместе с текстом. Ядро сохранит mp3, только если реплику с тех пор не меняли.
Если синтез не удался, приходит `status: failed` с причиной: учитель увидит её в редакторе, а ученик — вопрос текстом.

## Эксперименты

- `experiments/phoneme_calibration` — калибровка оценки звуков по оценкам учителя. Учитель оценивает звуки в выгрузке `manage.py export_sound_ratings` (ratings.csv, 1–5), затем `csv_to_jsonl.py` и `calibrate.py --write`: подбор `a`, `b`, проверка AUC и согласия с учителем на фразах, которых не было в подборе. Пока оценок учителя нет, стартовая калибровка строится по синтетике (`make_synthetic.py`: MMS-TTS читает фразы правильно и с заменой звука). См. его README.
- `experiments/grammar_eval` — проверка грамматики на 50 размеченных ответах: какая модель находит ошибки, сколько ложных исправлений и что даёт apertium-kaz. См. его README.

`experiments/asr_benchmark/` — сравнение моделей: WER и время на запись на CPU и GPU, результаты в `results/RESULTS.md`.
