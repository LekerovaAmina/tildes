"""Грамматика и лексика ответа на вопрос — через LLM (прокси FreeLLMAPI, тот же, что у ядра).

    check_answer('Сіз үшін бақыт деген не?', 'бақыт деген отбасым мен денсаулық')
    → {'grammar': 70, 'vocabulary': 80, 'corrected': '…', 'errors': [{'wrong', 'right', 'why'}], 'comment': '…'}
      или None — LLM выключен, недоступен или ответил не по формату (проверка тогда без грамматики).

Настройки: LLM_BASE_URL, LLM_API_KEY (пусто — выключено), LLM_MODEL, LLM_TIMEOUT.
"""
import json
import logging
import os
import re
import time

import requests

log = logging.getLogger(__name__)

MAX_ERRORS = 3
PAUSE_S = 300  # LLM не ответил — столько секунд не обращаемся к нему: остальные ответы звонка не ждут таймаут
_paused_until = 0.0

SYSTEM = """Ты — преподаватель казахского языка. Ученик устно ответил на вопрос, его речь распознана автоматически.
Оцени ответ и верни ТОЛЬКО JSON без пояснений и без ```:
{"grammar": 0-100, "vocabulary": 0-100, "corrected": "...", "errors": [{"wrong": "...", "right": "...", "why": "..."}], "comment": "..."}

grammar — грамматика: падежные и личные окончания, согласование, порядок слов, формы глагола.
vocabulary — лексика: уместность и разнообразие слов, насколько ответ отвечает на вопрос.
corrected — как правильно и естественно сказать то же самое по-казахски (смысл ученика сохрани). Если ошибок нет — повтори ответ.
errors — до 3 главных ошибок: wrong — фрагмент из ответа ученика дословно, right — исправление, why — объяснение по-русски, одно короткое предложение.
comment — одно предложение по-русски: главное, что стоит улучшить, или похвала.

Исправляй только настоящие ошибки. Допустимые варианты — не ошибки: союз «мен» между существительными, разговорные, но верные обороты, другой порядок слов без потери смысла. Если ошибок нет — errors пустой, а corrected совпадает с ответом.
Текст получен распознаванием речи: нет знаков препинания и заглавных букв — это не ошибки. Не исправляй слово, если оно похоже на ошибку распознавания, а не ученика.
Если ответ не по теме вопроса, снизь vocabulary и скажи об этом в comment."""


def _settings():
    return {
        'url': os.environ.get('LLM_BASE_URL', 'http://localhost:3001/v1').rstrip('/'),
        'key': os.environ.get('LLM_API_KEY', '').strip(),
        'model': os.environ.get('LLM_MODEL', 'auto'),
        'timeout': int(os.environ.get('LLM_TIMEOUT', '20')),
    }


def is_enabled():
    return bool(_settings()['key'])


def chat(messages):
    s = _settings()
    r = requests.post(f"{s['url']}/chat/completions", headers={'Authorization': f"Bearer {s['key']}"},
                      json={'model': s['model'], 'messages': messages, 'temperature': 0.2}, timeout=s['timeout'])
    r.raise_for_status()
    return r.json()['choices'][0]['message']['content'] or ''


def parse(text):
    """JSON из ответа модели: модели любят обернуть его в ``` или добавить фразу до/после."""
    m = re.search(r'\{.*\}', text, re.S)
    if not m:
        raise ValueError('в ответе нет JSON')
    data = json.loads(m.group(0))

    def score(key):
        v = data.get(key)
        if isinstance(v, str) and v.strip().isdigit():
            v = int(v)
        if not isinstance(v, (int, float)):
            raise ValueError(f'нет оценки {key}')
        return int(max(0, min(100, round(v))))

    errors = []
    for e in data.get('errors') or []:
        if isinstance(e, dict) and str(e.get('wrong', '')).strip() and str(e.get('right', '')).strip():
            errors.append({k: str(e.get(k, '')).strip()[:200] for k in ('wrong', 'right', 'why')})
    return {
        'grammar': score('grammar'),
        'vocabulary': score('vocabulary'),
        'corrected': str(data.get('corrected') or '').strip()[:500],
        'errors': errors[:MAX_ERRORS],
        'comment': str(data.get('comment') or '').strip()[:300],
    }


def check_answer(question, transcript):
    global _paused_until
    if not is_enabled() or not transcript.strip() or time.monotonic() < _paused_until:
        return None
    messages = [{'role': 'system', 'content': SYSTEM},
                {'role': 'user', 'content': f'Вопрос: {question or "(не указан)"}\nОтвет ученика: {transcript}'}]
    for attempt in range(2):  # бесплатные модели иногда отвечают не по формату — тогда вторая попытка
        try:
            return parse(chat(messages))
        except requests.RequestException as e:
            # таймаут, 429 (лимит провайдера), 503 (нет ключа) — повтор только задержит разбор
            log.warning('LLM недоступен, ответы без грамматики следующие %s с: %s', PAUSE_S, e)
            _paused_until = time.monotonic() + PAUSE_S
            return None
        except (ValueError, KeyError, IndexError, TypeError) as e:
            log.warning('LLM: ответ не по формату (попытка %s): %s', attempt + 1, e)
    return None
