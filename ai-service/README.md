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
4. **read_aloud: сравнение с эталоном** — выравнивание по словам (`words`: ok / sub / del / ins), затем по буквам внутри слов. Для казахских букв ә ғ қ ң ө ұ ү һ і считается `letters` `{буква: {total, ok}}` и `letter_errors` (`қ → к в слове «қуанышты»`), плюс `cer`. Буквы проверяются по распознанному тексту: если модель услышала «кун», значит «ү» прозвучало как «у».
4а. **question: грамматика и лексика через LLM** (`app/language.py`) — тот же прокси FreeLLMAPI, что у ядра. Модель получает вопрос и распознанный ответ и возвращает `review`: `grammar` и `vocabulary` (0…100), `corrected` (как сказать правильно), до 3 `errors` (`wrong → right`, `why` по-русски), `comment`. Главная ошибка становится подсказкой `grammar`. Если LLM выключен (`LLM_API_KEY` пуст), недоступен (таймаут, 429, 503) или ответил не JSON, ответ проверяется без грамматики — это не ошибка. Повтор есть только при ответе не по формату. Переменные воркера: `LLM_BASE_URL`, `LLM_API_KEY` (в compose берётся из `infra/.env`), `LLM_MODEL` (по умолчанию `auto`), `LLM_TIMEOUT` (20 с); после отказа LLM воркер 5 минут к нему не обращается, чтобы разбор не ждал таймаут на каждом вопросе.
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

## Эксперименты

`experiments/asr_benchmark/` — сравнение моделей: WER и время на запись на CPU и GPU, результаты в `results/RESULTS.md`.
