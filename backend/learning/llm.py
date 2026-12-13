"""Клиент LLM: OpenAI-совместимый /v1/chat/completions прокси FreeLLMAPI.

    from learning.llm import chat, LLMError

    try:
        answer = chat([
            {'role': 'system', 'content': 'Ты помощник по казахскому языку.'},
            {'role': 'user', 'content': text},
        ])
    except LLMError:
        ...  # LLM выключен или все провайдеры недоступны: вернуть 503 / запасной ответ

Настройки — LLM_* в config/settings.py. В тестах подменяйте learning.llm.chat (сеть не нужна).
"""
import logging

import requests
from django.conf import settings

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Ответа нет: ошибка сети, провайдера или неожиданный формат ответа."""


class LLMUnavailable(LLMError):
    """LLM не настроен (пустой LLM_API_KEY)."""


def is_enabled():
    return bool(settings.LLM_API_KEY)


def chat(messages, *, model=None, temperature=0.7, max_tokens=None, timeout=None, **extra):
    """Отправляет диалог и возвращает текст ответа модели.

    messages — [{'role': 'system' | 'user' | 'assistant', 'content': '…'}].
    extra — прочие поля запроса OpenAI (response_format, top_p, …).
    """
    if not is_enabled():
        raise LLMUnavailable('LLM_API_KEY не задан')

    body = {'model': model or settings.LLM_MODEL, 'messages': messages, 'temperature': temperature, **extra}
    if max_tokens is not None:
        body['max_tokens'] = max_tokens

    try:
        resp = requests.post(
            f'{settings.LLM_BASE_URL}/chat/completions',
            headers={'Authorization': f'Bearer {settings.LLM_API_KEY}'},
            json=body,
            timeout=timeout or settings.LLM_TIMEOUT,
        )
    except requests.RequestException as e:
        log.warning('LLM: нет связи с %s: %s', settings.LLM_BASE_URL, e)
        raise LLMError(f'нет связи с LLM: {e}') from e

    if resp.status_code != 200:
        log.warning('LLM: %s %s', resp.status_code, resp.text[:300])
        raise LLMError(f'LLM ответил {resp.status_code}: {resp.text[:300]}')

    try:
        content = resp.json()['choices'][0]['message']['content']
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise LLMError(f'неожиданный ответ LLM: {resp.text[:300]}') from e

    log.debug('LLM: ответила %s', resp.headers.get('X-Routed-Via', '?'))
    return content or ''
