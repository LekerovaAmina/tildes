"""Общий словарь: поиск/создание словарного слова и его привязка к урокам (панель, загрузка контента)."""
from django.db.models import Count
from rest_framework.exceptions import ValidationError

from .models import DictionaryWord, LessonWord, word_key

TEXT_FIELDS = ('transcription', 'part_of_speech', 'example_kz', 'example_ru')


def find_or_create(kz, ru, **extra):
    """Слово словаря с таким же написанием и переводом или новое. Пустые поля найденного дополняются из extra."""
    kz, ru = (kz or '').strip(), (ru or '').strip()
    if not kz or not ru:
        raise ValidationError({'kz' if not kz else 'ru': 'Обязательное поле'})
    word = DictionaryWord.objects.filter(key=word_key(kz, ru)).first()
    if word is None:
        return DictionaryWord.objects.create(kz=kz, ru=ru, **{k: v for k, v in extra.items() if v})
    missing = {k: v for k, v in extra.items() if v and not getattr(word, k)}
    if missing:
        for k, v in missing.items():
            setattr(word, k, v)
        word.save()
    return word


def link(lesson, word, sort_order, status):
    """Добавляет слово в урок; если оно там уже есть — ошибка (одно слово в уроке — одна карточка)."""
    if LessonWord.objects.filter(lesson=lesson, word=word).exists():
        raise ValidationError({'kz': f'Слово «{word.kz}» уже есть в этом уроке'})
    return LessonWord.objects.create(lesson=lesson, word=word, sort_order=sort_order, status=status)


def edit(lesson_word, data):
    """Правка карточки урока. Поля слова меняются в словаре — значит, во всех уроках, где оно есть.
    Если новое написание+перевод совпали с другим словом словаря, карточка переключается на него."""
    word = lesson_word.word
    kz = (data['kz'] if 'kz' in data else word.kz) or ''
    ru = (data['ru'] if 'ru' in data else word.ru) or ''
    kz, ru = kz.strip(), ru.strip()
    if not kz or not ru:
        raise ValidationError({'kz' if not kz else 'ru': 'Обязательное поле'})
    key = word_key(kz, ru)
    if key != word.key:
        other = DictionaryWord.objects.filter(key=key).first()
        if other is not None:
            if LessonWord.objects.filter(lesson_id=lesson_word.lesson_id, word=other).exists():
                raise ValidationError({'kz': f'Слово «{other.kz}» уже есть в этом уроке'})
            lesson_word.word = word = other
    word.kz, word.ru = kz, ru
    for f in TEXT_FIELDS:
        if f in data:
            setattr(word, f, (data[f] or '').strip())
    return word


def with_usage(qs):
    """Карточки урока + в скольких уроках слово встречается (подсказка в панели: правка меняет слово везде)."""
    return qs.select_related('word__image').annotate(used_in=Count('word__lesson_links'))
