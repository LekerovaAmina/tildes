"""Грамматика и лексика ответа на вопрос: локальная LLM (Ollama) строго по JSON-схеме + проверка apertium-kaz.

    check_answer('Сіз үшін бақыт деген не?', 'бақыт деген от басым мен денсаулық')
    → {'grammar': 85, 'vocabulary': 90, 'corrected': 'Бақыт деген — отбасым мен денсаулық.',
       'errors': [{'wrong': 'от басым', 'right': 'отбасым', 'why': '«Отбасы» — одно слово.', 'verified': True}],
       'comment': '…', 'checker': {'provider': 'local', 'model': 'gemma3:4b', 'morph': True, 'dropped': 0}}
      или None — модель выключена, недоступна или дважды ответила не по схеме (тогда разбор без грамматики).

Модели (LLM_PROVIDER — порядок через запятую, следующая берётся, если предыдущая не ответила):
  local — Ollama на сервере Tildes (OLLAMA_URL, LOCAL_LLM_MODEL, LOCAL_LLM_TIMEOUT). Ответ ограничен
          JSON-схемой SCHEMA прямо при генерации (format в /api/chat), текст ответа не уходит с сервера.
  proxy — внешний прокси FreeLLMAPI (LLM_BASE_URL, LLM_API_KEY, LLM_MODEL, LLM_TIMEOUT).

Каждое исправление проверяет apertium-kaz (app/morph.py): фрагмент «wrong» должен быть в ответе ученика,
а новые слова в «right» — существующими казахскими словоформами. Не прошедшие проверку исправления
ученику не показываются (checker.dropped).
"""
import json
import logging
import os
import re
import time

import requests

from . import morph

log = logging.getLogger(__name__)

MAX_ERRORS = 3
PAUSE_S = 300  # модель не ответила — столько секунд не обращаемся к ней: остальные ответы звонка не ждут таймаут
_paused_until = {}
KZ_ONLY = set('әғқңөұүһіӘҒҚҢӨҰҮҺІ')  # буквы, которых нет в русском: по ним видно, что объяснение не по-русски

SCHEMA = {
    'type': 'object',
    'properties': {
        'grammar': {'type': 'integer', 'minimum': 0, 'maximum': 100},
        'vocabulary': {'type': 'integer', 'minimum': 0, 'maximum': 100},
        'corrected': {'type': 'string'},
        'errors': {
            'type': 'array', 'maxItems': MAX_ERRORS,
            'items': {
                'type': 'object',
                'properties': {'wrong': {'type': 'string'}, 'right': {'type': 'string'}, 'why': {'type': 'string'}},
                'required': ['wrong', 'right', 'why'],
            },
        },
        'comment': {'type': 'string'},
    },
    'required': ['grammar', 'vocabulary', 'corrected', 'errors', 'comment'],
}

SYSTEM = """Ты — преподаватель казахского языка. Ученик устно ответил на вопрос, его речь распознана автоматически.
Оцени ответ и верни ТОЛЬКО JSON без пояснений и без ```:
{"grammar": 0-100, "vocabulary": 0-100, "corrected": "...", "errors": [{"wrong": "...", "right": "...", "why": "..."}], "comment": "..."}

grammar — грамматика: падежные и личные окончания, согласование, порядок слов, формы глагола.
vocabulary — лексика: уместность и разнообразие слов, насколько ответ отвечает на вопрос.
corrected — как правильно и естественно сказать то же самое по-казахски (смысл ученика сохрани). Если ошибок нет — повтори ответ.
errors — до 3 главных ошибок: wrong — фрагмент из ответа ученика дословно, right — исправление (по-казахски), why — объяснение ПО-РУССКИ, одно короткое предложение.
comment — одно предложение ПО-РУССКИ: главное, что стоит улучшить, или похвала.

Исправляй только настоящие ошибки. Допустимые варианты — не ошибки: союз «мен» между существительными, разговорные, но верные обороты, другой порядок слов без потери смысла. Если ошибок нет — errors пустой, а corrected совпадает с ответом.
Ответ устный: не исправляй орфографию, слитное или раздельное написание, знаки препинания и заглавные буквы — ученик их не произносил. Не исправляй слово, если оно похоже на ошибку распознавания речи, а не ученика.
Если ответ не по теме вопроса, снизь vocabulary и скажи об этом в comment."""


def _settings():
    return {
        'providers': [p.strip() for p in os.environ.get('LLM_PROVIDER', 'proxy').split(',') if p.strip()],
        'local_url': os.environ.get('OLLAMA_URL', '').rstrip('/'),
        'local_model': os.environ.get('LOCAL_LLM_MODEL', 'gemma3:4b'),
        'local_timeout': int(os.environ.get('LOCAL_LLM_TIMEOUT', '60')),
        'url': os.environ.get('LLM_BASE_URL', 'http://localhost:3001/v1').rstrip('/'),
        'key': os.environ.get('LLM_API_KEY', '').strip(),
        'model': os.environ.get('LLM_MODEL', 'auto'),
        'timeout': int(os.environ.get('LLM_TIMEOUT', '20')),
    }


def _enabled(provider, s):
    return bool(s['local_url']) if provider == 'local' else provider == 'proxy' and bool(s['key'])


def is_enabled():
    s = _settings()
    return any(_enabled(p, s) for p in s['providers'])


def model_name(provider):
    s = _settings()
    return s['local_model'] if provider == 'local' else s['model']


def chat(messages, provider='proxy'):
    s = _settings()
    if provider == 'local':
        r = requests.post(f"{s['local_url']}/api/chat", timeout=s['local_timeout'], json={
            'model': s['local_model'], 'messages': messages, 'stream': False,
            'format': SCHEMA,  # Ollama генерирует только JSON по этой схеме
            'options': {'temperature': 0, 'num_ctx': 2048}, 'keep_alive': '30m',
        })
        r.raise_for_status()
        return r.json()['message']['content'] or ''
    r = requests.post(f"{s['url']}/chat/completions", headers={'Authorization': f"Bearer {s['key']}"},
                      json={'model': s['model'], 'messages': messages, 'temperature': 0.2}, timeout=s['timeout'])
    r.raise_for_status()
    return r.json()['choices'][0]['message']['content'] or ''


def _russian(text):
    """Объяснение по-русски: без казахских букв вне кавычек («қ», «көңіл-күйімді» в кавычках можно)."""
    outside = re.sub(r'«[^»]*»|"[^"]*"|\'[^\']*\'', '', text)
    return sum(ch in KZ_ONLY for ch in outside) < 2


def parse(text, strict=False):
    """JSON из ответа модели.

    strict (локальная модель со схемой): ответ — ровно один JSON-объект, все поля нужных типов,
    объяснения по-русски; иначе ValueError. Нестрогий режим (прокси) прощает ``` вокруг JSON,
    оценку строкой и лишние ошибки сверх трёх.
    """
    if strict:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError('ответ не объект')
        missing = [k for k in SCHEMA['required'] if k not in data]
        if missing:
            raise ValueError(f'нет полей {missing}')
    else:
        m = re.search(r'\{.*\}', text, re.S)
        if not m:
            raise ValueError('в ответе нет JSON')
        data = json.loads(m.group(0))

    def score(key):
        v = data.get(key)
        if not strict and isinstance(v, str) and v.strip().isdigit():
            v = int(v)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f'нет оценки {key}')
        if strict and not 0 <= v <= 100:
            raise ValueError(f'{key} вне 0…100')
        return int(max(0, min(100, round(v))))

    raw_errors = data.get('errors') or []
    if strict and (not isinstance(raw_errors, list) or len(raw_errors) > MAX_ERRORS):
        raise ValueError('errors — не список до 3 элементов')
    errors = []
    for e in raw_errors:
        if strict and not (isinstance(e, dict) and all(isinstance(e.get(k), str) for k in ('wrong', 'right', 'why'))):
            raise ValueError(f'ошибка не по схеме: {e!r}')
        if isinstance(e, dict) and str(e.get('wrong', '')).strip() and str(e.get('right', '')).strip():
            errors.append({k: str(e.get(k, '')).strip()[:200] for k in ('wrong', 'right', 'why')})
    for k in ('corrected', 'comment'):
        if strict and not isinstance(data.get(k), str):
            raise ValueError(f'{k} — не строка')
    review = {
        'grammar': score('grammar'),
        'vocabulary': score('vocabulary'),
        'corrected': str(data.get('corrected') or '').strip()[:500],
        'errors': errors[:MAX_ERRORS],
        'comment': str(data.get('comment') or '').strip()[:300],
    }
    if strict:
        not_ru = [t for t in [review['comment'], *(e['why'] for e in review['errors'])] if t and not _russian(t)]
        if not_ru:
            raise ValueError(f'объяснение не по-русски: {not_ru[0][:60]}')
    return review


def _norm(text):
    return ' '.join(w.lower() for w in morph.words(text))


def verify(review, question, transcript):
    """Проверка исправлений: «wrong» есть в ответе, новые слова «right» и «corrected» знает apertium-kaz."""
    said = _norm(transcript)
    known_here = set(said.split()) | set(_norm(question).split())  # слова ученика и вопроса — не выдумка модели
    new_words = [w for e in review['errors'] for w in morph.words(e['right'])] + morph.words(review['corrected'])
    parsed = morph.analyze_words([w for w in new_words if w.lower() not in known_here])
    checked = parsed is not None

    def real(text):  # все новые слова — существующие словоформы (без apertium считаем, что да)
        return not checked or all(w.lower() in known_here or parsed.get(w.lower()) for w in morph.words(text))

    kept, dropped = [], []
    for e in review['errors']:
        wrong = _norm(e['wrong'])
        if not wrong or f' {wrong} ' not in f' {said} ':
            dropped.append({**e, 'reason': 'нет в ответе ученика'})
        elif _norm(e['right']) == wrong:
            dropped.append({**e, 'reason': 'исправление совпадает с ответом'})
        elif not real(e['right']):
            dropped.append({**e, 'reason': 'apertium-kaz не знает словоформу'})
        else:
            kept.append({**e, 'verified': True if checked else None})
    if dropped:
        log.info('LLM: отброшены исправления %s', [(d['wrong'], d['right'], d['reason']) for d in dropped])

    corrected = review['corrected']
    if not corrected or not real(corrected):  # «как говорят» с выдуманным словом — собираем из проверенных правок
        corrected = transcript
        for e in kept:
            corrected = re.sub(re.escape(e['wrong']), e['right'], corrected, count=1, flags=re.I)
    unknown = morph.unknown_words(transcript) if checked else None
    return {**review, 'errors': kept, 'corrected': corrected,
            'checker': {'morph': checked, 'dropped': len(dropped), 'unknown_in_answer': (unknown or [])[:10]}}


def check_answer(question, transcript):
    s = _settings()
    if not transcript.strip():
        return None
    messages = [{'role': 'system', 'content': SYSTEM},
                {'role': 'user', 'content': f'Вопрос: {question or "(не указан)"}\nОтвет ученика: {transcript}'}]
    for provider in s['providers']:
        if not _enabled(provider, s) or time.monotonic() < _paused_until.get(provider, 0.0):
            continue
        started = time.monotonic()
        for attempt in range(2):  # ответ не по схеме — вторая попытка
            try:
                review = parse(chat(messages, provider), strict=provider == 'local')
            except requests.RequestException as e:
                # таймаут, 429 (лимит), 503, модель не скачана — повтор только задержит разбор
                log.warning('LLM %s недоступна, следующие %s с без неё: %s', provider, PAUSE_S, e)
                _paused_until[provider] = time.monotonic() + PAUSE_S
                break
            except (ValueError, KeyError, IndexError, TypeError) as e:
                log.warning('LLM %s: ответ не по схеме (попытка %s): %s', provider, attempt + 1, e)
                continue
            review = verify(review, question, transcript)
            review['checker'].update(provider=provider, model=model_name(provider),
                                     seconds=round(time.monotonic() - started, 1))
            return review
    return None
