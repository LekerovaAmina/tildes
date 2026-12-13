"""Пересобирает user_daily_stats из готовых разборов звонков.

Нужна один раз — для звонков до появления статистики — и после изменения формул в speaking/stats.py:
    python manage.py rebuild_daily_stats
"""
from django.core.management.base import BaseCommand

from speaking.models import CallReport, UserDailyStats
from speaking.stats import day_of, rebuild_day


class Command(BaseCommand):
    help = 'Пересобрать статистику речи по дням из готовых разборов звонков'

    def handle(self, *args, **options):
        days = {(r.session.user, day_of(r.session.started_at))
                for r in CallReport.objects.filter(status=CallReport.State.READY).select_related('session__user')}
        UserDailyStats.objects.exclude(
            pk__in=[row.pk for user, day in days if (row := rebuild_day(user, day))]).delete()
        self.stdout.write(self.style.SUCCESS(
            f'Дней пересчитано: {len(days)}, учеников: {len({u.pk for u, _ in days})}'))
