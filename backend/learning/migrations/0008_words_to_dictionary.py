"""Шаг 2 из 3: переносит words → dictionary_words + lesson_words и переводит прогресс на словарь.

• Одинаковые слова (тот же казахский текст и перевод, без учёта регистра, пробелов и знаков по краям) из разных
  уроков становятся одной записью словаря. Её id — наименьший id старого слова, у lesson_words id = id старого
  слова: ссылки в браузерах учеников и в панели не ломаются.
• Если одно слово в уроке встречалось дважды, остаётся первое.
• Прогресс по словам-дубликатам складывается в одну строку.
• SM-2 для уже изученных слов: всё, что ученик видел, ставится на повторение через день после последнего показа;
  «лёгкость» снижается на 0.2 за каждое «ещё раз» (не ниже 1.3, учитываются первые 6).
"""
from datetime import timedelta

from django.core.management.color import no_style
from django.db import migrations
from django.utils import timezone


def word_key(kz, ru):  # копия learning.models.word_key: миграция не должна зависеть от текущего кода
    def norm(x):
        return ' '.join((x or '').replace('ё', 'е').lower().split()).strip(' .,!?;:—-–«»"\'')
    return f'{norm(kz)}|{norm(ru)}'


EXTRA = ('transcription', 'part_of_speech', 'example_kz', 'example_ru', 'image_id', 'audio_id')


def forward(apps, schema_editor):
    Word = apps.get_model('learning', 'Word')
    Dict = apps.get_model('learning', 'DictionaryWord')
    LessonWord = apps.get_model('learning', 'LessonWord')
    Progress = apps.get_model('learning', 'UserWordProgress')
    CardAnswer = apps.get_model('learning', 'CardAnswer')

    by_key, to_dict, links = {}, {}, set()
    for w in Word.objects.order_by('id'):
        key = word_key(w.kz, w.ru)
        d = by_key.get(key)
        if d is None:
            d = Dict(id=w.id, kz=w.kz.strip(), ru=w.ru.strip(), key=key, **{f: getattr(w, f) for f in EXTRA})
            d.save()
            Dict.objects.filter(pk=d.pk).update(created_at=w.created_at)
            by_key[key] = d
        else:
            missing = {f: getattr(w, f) for f in EXTRA if not getattr(d, f) and getattr(w, f)}
            if missing:
                Dict.objects.filter(pk=d.pk).update(**missing)
                for f, v in missing.items():
                    setattr(d, f, v)
        to_dict[w.id] = d.id
        if (w.lesson_id, d.id) not in links:
            links.add((w.lesson_id, d.id))
            LessonWord.objects.create(id=w.id, lesson_id=w.lesson_id, word_id=d.id,
                                      sort_order=w.sort_order, status=w.status)

    now = timezone.now()
    kept = {}
    for p in Progress.objects.order_by('user_id', 'id'):
        target = to_dict.get(p.word_id)
        row = kept.get((p.user_id, target))
        if row is None:
            p.dict_word_id = target
            kept[(p.user_id, target)] = p
            continue
        row.learned_count += p.learned_count
        row.again_count += p.again_count
        if p.last_seen_at and (row.last_seen_at is None or p.last_seen_at > row.last_seen_at):
            row.last_seen_at, row.last_result = p.last_seen_at, p.last_result
        p.delete()
    for p in kept.values():
        p.ease = max(1.3, round(2.5 - 0.2 * min(p.again_count, 6), 2))
        p.repetitions = 1 if p.last_result == 'learned' else 0
        p.interval_days = 1
        p.due_at = (p.last_seen_at or now) + timedelta(days=1)
        p.save()

    for old, new in to_dict.items():
        CardAnswer.objects.filter(word_id=old).update(dict_word_id=new)

    # id вставлены явно — счётчики PostgreSQL надо сдвинуть, иначе следующая вставка упадёт
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        for sql in connection.ops.sequence_reset_sql(no_style(), [Dict, LessonWord]):
            cursor.execute(sql)


class Migration(migrations.Migration):

    dependencies = [
        ('learning', '0007_dictionary_words'),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
