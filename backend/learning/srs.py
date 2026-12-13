"""Интервальное повторение по SM-2 (SuperMemo-2, Wozniak 1990) для карточек слов.

У карточки два ответа, они переводятся в оценку SM-2 (0–5):
  «Выучил»       → 4 (вспомнил с небольшим усилием): лёгкость не меняется, интервал растёт;
  «Учить ещё раз» → 2 (не вспомнил): серия обнуляется, слово вернётся завтра, лёгкость −0.32.

Интервалы: 1 день → 6 дней → предыдущий × лёгкость. Лёгкость не ниже 1.3.
Срок (due_at) — полночь нужного дня по времени сайта (TIME_ZONE), поэтому слово доступно с утра этого дня.

Ответ «Выучил» по слову, срок которого ещё не пришёл (повтор в той же сессии, тренировка темы заранее),
расписание не двигает — только счётчики. Так же второе «ещё раз» подряд до срока не снижает лёгкость повторно.
"""
from datetime import datetime, time, timedelta

from django.utils import timezone

QUALITY = {'learned': 4, 'again': 2}
PASS = 3
MIN_EASE = 1.3
START_EASE = 2.5


def day_start(now, days=0):
    """Полночь (по времени сайта) через days дней от now."""
    local = timezone.localtime(now).date() + timedelta(days=days)
    return timezone.make_aware(datetime.combine(local, time.min))


def is_due(progress, now):
    return progress.due_at is None or progress.due_at <= now


def schedule(progress, result, now=None):
    """Обновляет due_at, interval_days, ease, repetitions. Возвращает True, если расписание сдвинулось."""
    now = now or timezone.now()
    q = QUALITY[result]
    due = is_due(progress, now)
    if q >= PASS and not due:
        return False
    if q < PASS and not due and progress.last_result == 'again':
        return False

    progress.ease = max(MIN_EASE, round(progress.ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02), 2))
    if q < PASS:
        progress.repetitions = 0
        progress.interval_days = 1
    else:
        progress.repetitions += 1
        if progress.repetitions == 1:
            progress.interval_days = 1
        elif progress.repetitions == 2:
            progress.interval_days = 6
        else:
            progress.interval_days = max(progress.interval_days + 1, round(progress.interval_days * progress.ease))
    progress.due_at = day_start(now, progress.interval_days)
    return True
