"""Выгрузка записей «прочитайте вслух» для оценки звуков учителем → калибровка фонемной модели.

    python manage.py export_sound_ratings --user ученик@почта --user ... --out /app/media/sound_ratings

Создаёт в --out:
  audio/<id>.webm  — записи ответов (только перечисленных учеников, только с аудио);
  ratings.csv      — по строке на каждую казахскую букву в прочитанной фразе: что читал, слово, буква,
                     балл модели и ПУСТАЯ колонка teacher_score — её заполняет учитель (1–5, 3 — спорно);
  README.txt       — как оценивать.
Заполненный ratings.csv переводит в набор для калибровки
ai-service/experiments/phoneme_calibration/csv_to_jsonl.py.

Ученики перечисляются явно (--user): текст согласия на запись голоса (VoiceConsent) не говорит о калибровке
модели, поэтому записи берутся только у тех, кто отдельно согласился (например, добровольцы с урока).
Без активного согласия на запись ученик пропускается.
"""
import csv
import shutil
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from learning.models import User
from speaking.models import CallAnswer, ScenarioStep, VoiceConsent
from speaking.services import KZ_LETTERS

README = """Оценка казахских звуков учителем

1. Откройте ratings.csv (Excel / LibreOffice, кодировка UTF-8, разделитель — запятая).
2. Для каждой строки прослушайте запись audio/<file> и оцените букву letter в слове word:
   5 — звук правильный, 4 — почти, 3 — спорно, 2 — заметная ошибка, 1 — другой звук (қ как «к» и т. п.).
   model_score — балл модели (0–100), для справки; не подстраивайтесь под него.
3. Оценку ставьте в колонку teacher_score, имя — в rater. Пустые строки не учитываются.
4. Отдайте файл разработчику: csv_to_jsonl.py → calibrate.py --write.
"""


class Command(BaseCommand):
    help = 'Выгрузить записи чтения вслух выбранных учеников для оценки звуков учителем'

    def add_arguments(self, parser):
        parser.add_argument('--user', action='append', required=True, help='email ученика (можно несколько раз)')
        parser.add_argument('--out', required=True, help='папка для выгрузки (создаётся)')
        parser.add_argument('--limit', type=int, default=200, help='не больше N записей')

    def handle(self, *args, user, out, limit, **options):
        users = list(User.objects.filter(email__in=user))
        missing = set(user) - {u.email for u in users}
        if missing:
            raise CommandError(f'нет таких пользователей: {", ".join(sorted(missing))}')
        allowed = [u for u in users if VoiceConsent.active_for(u)]
        for u in set(users) - set(allowed):
            self.stderr.write(f'{u.email}: нет действующего согласия на запись голоса — пропущен')

        out = Path(out)
        (out / 'audio').mkdir(parents=True, exist_ok=True)
        answers = (CallAnswer.objects
                   .filter(session__user__in=allowed, step_type=ScenarioStep.Type.READ_ALOUD,
                           ai_answer__status='done')
                   .exclude(audio='').select_related('ai_answer').order_by('-created_at')[:limit])
        rows, files = [], 0
        for a in answers:
            result = a.ai_answer.result or {}
            ext = Path(a.audio.name).suffix or '.webm'
            name = f'{a.pk}{ext}'
            with a.audio.open('rb') as src, open(out / 'audio' / name, 'wb') as dst:
                shutil.copyfileobj(src, dst)
            files += 1
            scores = {(p['w'], p['pos']): p['score'] for p in result.get('phones', []) if 'w' in p}
            for w, word in enumerate(_words(a.prompt_kz)):
                for pos, ch in enumerate(word):
                    if ch in KZ_LETTERS:
                        rows.append({'file': name, 'text': a.prompt_kz, 'word_index': w, 'word': word,
                                     'pos': pos, 'letter': ch, 'model_score': scores.get((w, pos), ''),
                                     'teacher_score': '', 'rater': ''})
        with open(out / 'ratings.csv', 'w', newline='', encoding='utf-8-sig') as f:
            writer = csv.DictWriter(f, fieldnames=['file', 'text', 'word_index', 'word', 'pos', 'letter',
                                                   'model_score', 'teacher_score', 'rater'])
            writer.writeheader()
            writer.writerows(rows)
        (out / 'README.txt').write_text(README, encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(f'Записей: {files}, строк для оценки: {len(rows)} → {out}'))


def _words(text):
    """Так же, как ai-service (app/scoring.normalize): нижний регистр, без пунктуации, ё → е."""
    import re
    import unicodedata
    text = unicodedata.normalize('NFC', text or '').lower().replace('ё', 'е')
    return re.sub(r'[^\w\s]', ' ', text).split()
