"""Удаляет учеников, которых создали сквозные тесты Playwright (frontend/e2e): только email на @e2e.test.

    python manage.py delete_e2e_users
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from learning.models import User

DOMAIN = 'e2e.test'  # зарезервированный домен .test — настоящих адресов на нём не бывает


class Command(BaseCommand):
    help = 'Удаляет тестовых пользователей Playwright (email на @e2e.test) вместе с их прогрессом.'

    @transaction.atomic
    def handle(self, *args, **opts):
        users = User.objects.filter(email__iendswith='@' + DOMAIN, role=User.Role.STUDENT, is_superuser=False)
        n = users.count()
        for user in users:
            # записи голоса — файлы на диске, каскадное удаление строк их не стирает
            for call in user.call_sessions.prefetch_related('answers'):
                for answer in call.answers.all():
                    answer.delete_audio()
            user.delete()
        self.stdout.write(f'Удалено тестовых пользователей: {n}')
