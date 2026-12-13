"""Морфологический разбор казахских слов через apertium-kaz — проверка исправлений LLM.

LLM иногда «исправляет» на несуществующую форму (выдуманное окончание, слово с опечаткой).
apertium-kaz — конечный автомат морфологии казахского: для каждой словоформы он либо даёт
разбор (лемма + теги), либо помечает её неизвестной (`*`). Исправление, где есть неизвестная
форма, ученику не показываем.

    analyze_words(['отбасым', 'келмедi'])
    → {'отбасым': ['отбасы<n><px1sg><nom>', …], 'келмедi': []}     # [] — форма неизвестна
    → None, если apertium не установлен (тогда проверка просто пропускается)

Установка: пакет apertium-kaz (Dockerfile ставит его из apt-репозитория Apertium).
APERTIUM_MODE — режим анализа (по умолчанию kaz-morph), APERTIUM_BIN — путь к apertium.
"""
import functools
import logging
import os
import re
import shutil
import subprocess

log = logging.getLogger(__name__)

WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*", re.U)  # слово; «көңіл-күй» — одно слово
UNIT = re.compile(r'\^((?:\\.|[^$\\])*)\$')            # ^форма/разбор1/разбор2$ в потоке apertium
TIMEOUT_S = 10
CACHE_MAX = 20000
_cached = {}  # форма → разборы: словарь учеников небольшой, apertium вызываем только на новые слова


def words(text):
    return WORD.findall(text or '')


@functools.lru_cache(maxsize=1)
def _command():
    binary = os.environ.get('APERTIUM_BIN') or shutil.which('apertium')
    if not binary:
        return None
    return [binary, '-n', os.environ.get('APERTIUM_MODE', 'kaz-morph')]


def is_available():
    return _command() is not None


def parse_stream(out):
    """Поток apertium → {форма в нижнем регистре: [разборы]}; неизвестная форма — пустой список."""
    result = {}
    for unit in UNIT.findall(out):
        surface, *analyses = unit.split('/')
        surface = surface.replace('\\', '').lower()
        known = [a for a in analyses if a and not a.startswith(('*', '@', '#'))]
        result[surface] = result.get(surface, []) + known
    return result


def _run(text):
    cmd = _command()
    if cmd is None:
        return None
    try:
        p = subprocess.run(cmd, input=text, capture_output=True, text=True, encoding='utf-8', timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning('apertium-kaz не ответил: %s', e)
        return None
    if p.returncode != 0:
        log.warning('apertium-kaz: код %s: %s', p.returncode, p.stderr[:200])
        return None
    return p.stdout


def analyze_words(items):
    """Разборы для каждого слова; None — apertium недоступен."""
    ws = sorted({w.lower() for w in items if w})
    if not ws:
        return {}
    if not is_available():
        return None
    todo = [w for w in ws if w not in _cached]
    if todo:  # один вызов apertium на все новые слова — быстрее, чем по слову
        parts = {p for w in todo if '-' in w for p in w.split('-') if p}
        forms = sorted(set(todo) | parts)
        # распознавание пишет всё строчными, а имена в словаре apertium — с заглавной («Алматыдан»):
        # подаём оба варианта, parse_stream сводит их разборы к одной форме в нижнем регистре
        out = _run('\n'.join(forms + [f[:1].upper() + f[1:] for f in forms]))
        if out is None:
            return None
        parsed = parse_stream(out)
        if len(_cached) > CACHE_MAX:
            _cached.clear()
        for w in todo:
            found = parsed.get(w, [])
            if not found and '-' in w:  # «көңіл-күйімді»: apertium мог разобрать части по отдельности
                pieces = [parsed.get(p, []) for p in w.split('-') if p]
                found = [a for piece in pieces for a in piece] if pieces and all(pieces) else []
            _cached[w] = tuple(dict.fromkeys(found))  # без повторов, порядок разборов сохраняется
    return {w: list(_cached[w]) for w in ws}


def unknown_words(text):
    """Слова текста, которых apertium-kaz не знает; None — apertium недоступен."""
    ws = words(text)
    parsed = analyze_words(ws)
    if parsed is None:
        return None
    return [w for w in ws if not parsed.get(w.lower())]
