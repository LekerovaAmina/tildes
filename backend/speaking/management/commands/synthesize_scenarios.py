"""Заказывает озвучку вопросов персонажей во всех сценариях (ai-service, задача ai.synthesize_step).

Нужна один раз — для сценариев, сохранённых до появления озвучки, — и после смены голоса (TTS_MODEL):
    python manage.py synthesize_scenarios           # вопросы без озвучки, с изменённым текстом или зависшие
                                                    # «в очереди» (воркер был остановлен и задача потерялась)
    python manage.py synthesize_scenarios --force   # все вопросы заново
Дальше вопросы озвучиваются сами при сохранении сценария в панели.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from speaking.models import ScenarioStep
from speaking.tts import queue_tts


class Command(BaseCommand):
    help = 'Озвучить вопросы персонажей во всех сценариях'

    def add_arguments(self, parser):
        parser.add_argument('--force', action='store_true', help='озвучить заново и готовые')

    def handle(self, *args, force, **options):
        with transaction.atomic():
            steps = list(ScenarioStep.objects.filter(step_type=ScenarioStep.Type.QUESTION))
            queued = queue_tts(steps, force=force, retry_pending=True)
        self.stdout.write(self.style.SUCCESS(f'Озвучка заказана для {queued} из {len(steps)} вопросов'))
