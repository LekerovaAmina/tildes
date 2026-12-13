"""Загружает демо-сценарии звонков из speaking/fixtures/demo_scenarios.json.

Урок ищется по уровню и коду («B2», «1.1»), а не по id: id уроков в разных базах разные.
Сценарий, который у урока уже есть, не трогается — правки учителя не теряются; --force перезаписывает.
Персонаж создаётся по имени, если его ещё нет.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from learning.models import Lesson, Status
from speaking.models import Character, ScenarioStep, SpeakingScenario
from speaking.tts import queue_tts

DEFAULT_FILE = Path(__file__).resolve().parents[2] / 'fixtures' / 'demo_scenarios.json'
DEFAULT_SECONDS = {ScenarioStep.Type.READ_ALOUD: 20, ScenarioStep.Type.QUESTION: 30}


class Command(BaseCommand):
    help = 'Загружает демо-сценарии звонков (персонаж и реплики) для уроков.'

    def add_arguments(self, parser):
        parser.add_argument('--file', default=str(DEFAULT_FILE), help='JSON со сценариями')
        parser.add_argument('--force', action='store_true', help='перезаписать сценарии, которые уже есть у уроков')

    @transaction.atomic
    def handle(self, *args, file, force, **options):
        path = Path(file)
        if not path.exists():
            raise CommandError(f'Нет файла {path}')
        data = json.loads(path.read_text(encoding='utf-8'))

        characters = {}
        for c in data.get('characters', []):
            characters[c['name']], _ = Character.objects.get_or_create(
                name=c['name'], defaults={'description': c.get('description', '')})

        created = updated = skipped = missing = voiced = 0
        for sc in data['scenarios']:
            lesson = Lesson.objects.filter(module__level__code=sc['level'], code=sc['lesson']).first()
            if lesson is None:
                missing += 1
                self.stdout.write(self.style.WARNING(f"  нет урока {sc['level']} {sc['lesson']} — пропущен"))
                continue
            scenario = SpeakingScenario.objects.filter(lesson=lesson).first()
            if scenario and not force:
                skipped += 1
                continue
            if scenario:
                updated += 1
                scenario.steps.all().delete()  # ответы прошлых звонков остаются (step = NULL)
            else:
                created += 1
                scenario = SpeakingScenario(lesson=lesson)
            scenario.title = sc.get('title') or lesson.title_kz
            scenario.intro = sc.get('intro', '')
            scenario.character = characters.get(sc.get('character'))
            scenario.status = Status.PUBLISHED
            scenario.save()
            steps = ScenarioStep.objects.bulk_create(
                ScenarioStep(
                    scenario=scenario, sort_order=i, step_type=st['type'], text_kz=st['kz'], text_ru=st.get('ru', ''),
                    expected_text=st.get('expected', ''),
                    example_answers=st.get('examples', []) if st['type'] == ScenarioStep.Type.QUESTION else [],
                    max_seconds=st.get('seconds', DEFAULT_SECONDS[st['type']]),
                )
                for i, st in enumerate(sc['steps'])
            )
            voiced += queue_tts(steps)  # голос персонажа — заранее, в очереди ИИ-сервиса

        self.stdout.write(self.style.SUCCESS(
            f'Сценарии звонков: создано {created}, перезаписано {updated}, уже были {skipped}, нет урока {missing}; '
            f'озвучка заказана для {voiced} реплик'))
