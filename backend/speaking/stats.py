"""Прогресс речи ученика: user_daily_stats и отчёт GET /api/progress/speaking/.

    разбор звонка готов (services.build_report) ──► rebuild_day(user, день) ──► user_daily_stats
    GET /api/progress/speaking/?weeks=8 ──► темп по неделям, навыки по звонкам, слабые места

Строка дня всегда собирается заново из готовых разборов этого дня (а не прибавляется), поэтому повторный
вызов ничего не портит, а после правки формул достаточно manage.py rebuild_daily_stats.
"""
from collections import Counter
from datetime import datetime, time, timedelta

from django.db import transaction
from django.utils import timezone

from .models import CallReport, UserDailyStats
from .services import KZ_LETTERS, tip_title

WEEKS = 8
MAX_WEEKS = 26
RECENT_CALLS = 12
SKILL_WINDOW = 3          # навык: среднее за последние 3 звонка против 3 предыдущих
WEAK_DAYS = 30            # слабые места — по последним 30 дням
MIN_SOUND = 3             # звук попадает в слабые, если встречался не меньше 3 раз
WEAK_SOUNDS = 3
WEAK_FIXES = 3
RECENT_GRAMMAR = 5

SKILL_NAMES = {'vocabulary': 'Лексика', 'grammar': 'Грамматика', 'pronunciation': 'Произношение',
               'reading': 'Чтение вслух', 'fluency': 'Беглость', 'answers': 'Ответы на вопросы'}
# подсказки, которые не про ошибку ученика (общие советы и похвала) — в слабые места не идут
NOT_WEAK = {'tip_listen', 'tip_repeat'}


def day_of(dt):
    return timezone.localtime(dt).date()


def day_bounds(day):
    tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(day, time.min), tz)
    return start, start + timedelta(days=1)


def ready_reports(user, start=None, end=None):
    qs = (CallReport.objects.filter(session__user=user, status=CallReport.State.READY)
          .select_related('session__scenario__lesson'))
    if start:
        qs = qs.filter(session__started_at__gte=start)
    if end:
        qs = qs.filter(session__started_at__lt=end)
    return qs


@transaction.atomic
def rebuild_day(user, day):
    """Пересобирает строку дня из готовых разборов. Звонков нет — строка удаляется."""
    reports = list(ready_reports(user, *day_bounds(day)))
    if not reports:
        UserDailyStats.objects.filter(user=user, day=day).delete()
        return None
    row = UserDailyStats(user=user, day=day)
    skills, sounds, fixes = {}, {}, Counter()
    for r in reports:
        row.calls += 1
        row.score_sum += r.score or 0
        for s in r.skills or []:
            acc = skills.setdefault(s['key'], [0, 0])
            acc[0] += s['value']
            acc[1] += 1
        for letter, s in (r.sounds or {}).items():
            acc = sounds.setdefault(letter, {'total': 0, 'ok': 0})
            acc['total'] += s['total']
            acc['ok'] += s['ok']
        for t in r.turns or []:
            if t.get('status') == 'missed':
                row.missed += 1
            if t.get('status') != 'done':
                continue
            row.answers += 1
            row.words += len((t.get('transcript') or '').split())
            p = t.get('pace') or {}
            row.speech_s += p.get('speech_s') or 0
            row.pauses += p.get('pauses') or 0
            row.long_pauses += (p.get('longest_pause_s') or 0) >= 1.5
            if p.get('wpm'):
                row.wpm_sum += p['wpm']
                row.wpm_n += 1
            row.grammar_errors += len((t.get('review') or {}).get('errors') or [])
            for h in t.get('hints') or []:
                if h.get('kind') == 'fix' and h['code'] not in NOT_WEAK:
                    fixes[h['code']] += 1
    row.speech_s = round(row.speech_s, 1)
    row.skills, row.sounds, row.fixes = skills, sounds, dict(fixes)
    UserDailyStats.objects.filter(user=user, day=day).delete()
    row.save()
    return row


def on_report_ready(report):
    rebuild_day(report.session.user, day_of(report.session.started_at))


# ---------------------------------------------------------------- отчёт

def _mean(xs):
    return round(sum(xs) / len(xs)) if xs else None


def week_start(day):
    return day - timedelta(days=day.weekday())  # понедельник


def weekly(rows, weeks, today):
    """Последние weeks недель (пустые — тоже, чтобы на графике был разрыв), от старой к новой."""
    first = week_start(today) - timedelta(weeks=weeks - 1)
    by_week = {first + timedelta(weeks=k): [] for k in range(weeks)}
    for row in rows:
        w = week_start(row.day)
        if w in by_week:
            by_week[w].append(row)
    out = []
    for w, rs in by_week.items():
        wpm_n = sum(r.wpm_n for r in rs)
        answers = sum(r.answers for r in rs)
        calls = sum(r.calls for r in rs)
        out.append({
            'week_start': w,
            'calls': calls,
            'answers': answers,
            'wpm': round(sum(r.wpm_sum for r in rs) / wpm_n) if wpm_n else None,
            'speech_min': round(sum(r.speech_s for r in rs) / 60, 1),
            # паузы ≥ 1,5 с на 10 ответов — чем меньше, тем свободнее речь
            'long_pauses_per_10': round(sum(r.long_pauses for r in rs) * 10 / answers, 1) if answers else None,
            'score': round(sum(r.score_sum for r in rs) / calls) if calls else None,
        })
    return out


def calls_with_skills(user):
    """Последние звонки с навыками, от старого к новому — для графика «навыки по звонкам»."""
    reports = list(ready_reports(user).order_by('-session__started_at')[:RECENT_CALLS])[::-1]
    return [{
        'call_id': r.session_id,
        'lesson_id': r.session.scenario.lesson_id,
        'title': r.session.scenario.title,
        'date': r.session.started_at,
        'score': r.score,
        'skills': {s['key']: s['value'] for s in r.skills or []},
    } for r in reports]


def skill_trends(calls):
    """По каждому навыку: среднее за последние SKILL_WINDOW звонков и изменение к предыдущим."""
    out = []
    for key, name in SKILL_NAMES.items():
        values = [c['skills'][key] for c in calls if key in c['skills']]
        if not values:
            continue
        now = _mean(values[-SKILL_WINDOW:])
        before = _mean(values[-2 * SKILL_WINDOW:-SKILL_WINDOW])
        out.append({'key': key, 'name': name, 'value': now, 'change': None if before is None else now - before,
                    'calls': len(values)})
    return out


def weak_spots(user, rows, skills):
    sounds, fixes = {}, Counter()
    for row in rows:
        for letter, s in row.sounds.items():
            acc = sounds.setdefault(letter, {'total': 0, 'ok': 0})
            acc['total'] += s['total']
            acc['ok'] += s['ok']
        fixes.update(row.fixes)
    weak_sounds = sorted(
        ({'letter': k, 'total': s['total'], 'ok': s['ok'], 'rate': round(s['ok'] * 100 / s['total'])}
         for k, s in sounds.items() if k in KZ_LETTERS and s['total'] >= MIN_SOUND and s['ok'] < s['total']),
        key=lambda x: (x['rate'], -x['total']))[:WEAK_SOUNDS]
    top_fixes = [{'code': code, 'title': tip_title(code), 'count': n}
                 for code, n in fixes.most_common() if not code.startswith('letter:')][:WEAK_FIXES]
    weakest = min((s for s in skills if s['value'] is not None), key=lambda s: s['value'], default=None)

    grammar = []
    since = timezone.now() - timedelta(days=WEAK_DAYS)
    for r in ready_reports(user, start=since).order_by('-session__started_at'):
        for t in r.turns or []:
            for e in (t.get('review') or {}).get('errors') or []:
                if e.get('verified') is False:
                    continue
                grammar.append({'wrong': e['wrong'], 'right': e['right'], 'why': e.get('why', ''),
                                'date': r.session.started_at})
                if len(grammar) >= RECENT_GRAMMAR:
                    break
        if len(grammar) >= RECENT_GRAMMAR:
            break
    return {'sounds': weak_sounds, 'fixes': top_fixes, 'grammar': grammar,
            'skill': {'key': weakest['key'], 'name': weakest['name'], 'value': weakest['value']} if weakest else None}


def speaking_report(user, weeks=WEEKS):
    today = timezone.localdate()
    since = week_start(today) - timedelta(weeks=weeks - 1)
    rows = list(UserDailyStats.objects.filter(user=user, day__gte=min(since, today - timedelta(days=WEAK_DAYS))))
    period = [r for r in rows if r.day >= since]
    recent = [r for r in rows if r.day > today - timedelta(days=WEAK_DAYS)]
    calls = calls_with_skills(user)
    skills = skill_trends(calls)
    return {
        'weeks': weekly(period, weeks, today),
        'calls': calls,
        'skills': skills,
        'weak': weak_spots(user, recent, skills),
        'totals': {
            'calls': sum(r.calls for r in period),
            'answers': sum(r.answers for r in period),
            'speech_min': round(sum(r.speech_s for r in period) / 60, 1),
            'days': len(period),
        },
    }
