"""Удаляет файлы записей ответов в звонках старше N дней (по умолчанию CALL_AUDIO_RETENTION_DAYS = 90).

Строки call_answers, транскрипты и оценки остаются — пропадает только аудио. Запускать раз в сутки (cron):
    python manage.py purge_call_audio            # удалить
    python manage.py purge_call_audio --dry-run  # только посчитать
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from speaking.models import CallAnswer


class Command(BaseCommand):
    help = 'Удалить аудио ответов в звонках старше N дней (по умолчанию 90)'

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=settings.CALL_AUDIO_RETENTION_DAYS)
        parser.add_argument('--dry-run', action='store_true', help='ничего не удалять, только посчитать')

    def handle(self, *args, days, dry_run, **options):
        if days < 1:
            self.stderr.write('--days должен быть не меньше 1')
            return
        cutoff = timezone.now() - timedelta(days=days)
        old = CallAnswer.objects.filter(created_at__lt=cutoff).exclude(audio='')
        total = old.count()
        if dry_run:
            self.stdout.write(f'Записей старше {days} дн.: {total} (--dry-run, ничего не удалено)')
            return
        deleted = 0
        for answer in old.iterator():
            answer.delete_audio()
            deleted += 1
        self.stdout.write(self.style.SUCCESS(f'Удалено записей старше {days} дн.: {deleted}'))
