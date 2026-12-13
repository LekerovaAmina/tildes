"""Сериализация в формат, который ждёт фронтенд (frontend/src/store/content.jsx).

Фронтенд работает с «модулями» (темами): слова, грамматика, текст, вопросы. В базе этот материал
лежит в уроках модуля — здесь он собирается обратно в одну тему.
"""

from django.db.models import Prefetch
from rest_framework import serializers

from .models import (
    GrammarRule,
    Lesson,
    Quiz,
    QuizQuestion,
    Status,
    Text,
    LessonWord,
)

PUBLISHED = Status.PUBLISHED


# ---------- Запросы с подгрузкой связей ----------

def modules_with_content(qs):
    """Модули со всем опубликованным содержимым уроков — без запросов в цикле."""
    lessons = Lesson.objects.filter(status=PUBLISHED).order_by('sort_order').prefetch_related(
        Prefetch('words', LessonWord.objects.filter(status=PUBLISHED).select_related('word').order_by('sort_order')),
        Prefetch('texts', Text.objects.filter(status=PUBLISHED).order_by('id')),
        Prefetch(
            'grammar_rules',
            GrammarRule.objects.filter(status=PUBLISHED).order_by('sort_order').prefetch_related('table_rows', 'examples'),
        ),
        Prefetch(
            'quizzes',
            Quiz.objects.filter(status=PUBLISHED).order_by('id').prefetch_related(
                Prefetch('questions', QuizQuestion.objects.order_by('sort_order').prefetch_related('options')),
            ),
        ),
    )
    return qs.filter(status=PUBLISHED).select_related('level').prefetch_related(Prefetch('lessons', lessons))


def module_quiz(module):
    """Тест темы — первый опубликованный тест в её уроках (по порядку уроков)."""
    for lesson in module.lessons.all():
        quizzes = list(lesson.quizzes.all())
        if quizzes:
            return quizzes[0]
    return None


# ---------- Представления ----------

def level_data(level):
    return {
        'code': level.code,
        'title': level.title_kz,
        'title_ru': level.title_ru,
        'description': level.description,
        'available': level.is_published,
    }


def word_data(link, module_id):
    """Карточка ученика по слову урока (LessonWord). id — словарное слово: по нему ведётся прогресс."""
    return {'id': link.word_id, 'kz': link.word.kz, 'ru': link.word.ru, 'module_id': module_id}


def unique_words(links):
    """Слово, которое есть в нескольких уроках темы, — одна карточка."""
    seen, out = set(), []
    for link in links:
        if link.word_id not in seen:
            seen.add(link.word_id)
            out.append(link)
    return out


def grammar_data(rule):
    if rule is None:
        return {}
    return {
        'title': rule.title_kz,
        'titleRu': rule.title_ru,
        'explanation': rule.explanation,
        'table': [[r.form_label, r.pattern, r.example] for r in rule.table_rows.all()],
        'examples': [[e.text_kz, e.text_ru] for e in rule.examples.all()],
    }


def module_short(module):
    """Для списка модулей. Ожидает modules_with_content()."""
    quiz = module_quiz(module)
    lessons = list(module.lessons.all())
    return {
        'id': module.id,
        'number': module.number,
        'title': module.title_kz,
        'title_ru': module.title_ru,
        'emoji': module.emoji,
        'color': module.color,
        'lessons': [l.title_kz for l in lessons],
        'word_count': len(unique_words(w for l in lessons for w in l.words.all())),
        'question_count': len(quiz.questions.all()) if quiz else 0,
    }


def module_detail(module):
    """Полная тема. Правильные ответы не отдаём — проверка на сервере."""
    lessons = list(module.lessons.all())
    words = [word_data(w, module.id) for w in unique_words(w for l in lessons for w in l.words.all())]
    rule = next((r for l in lessons for r in l.grammar_rules.all()), None)
    text = next((t for l in lessons for t in l.texts.all()), None)
    quiz = module_quiz(module)
    return {
        'id': module.id,
        'number': module.number,
        'title': module.title_kz,
        'title_ru': module.title_ru,
        'emoji': module.emoji,
        'color': module.color,
        'lessons': [l.title_kz for l in lessons],
        'words': words,
        'grammar': grammar_data(rule),
        'text': {'title': text.title, 'paragraphs': text.paragraphs} if text else {'title': '', 'paragraphs': []},
        'questions': [
            {'id': q.id, 'text': q.prompt, 'options': [o.text for o in q.options.all()]}
            for q in (quiz.questions.all() if quiz else [])
        ],
    }


# ---------- Входные данные ----------

class CardAnswerSerializer(serializers.Serializer):
    word_id = serializers.IntegerField()
    result = serializers.ChoiceField(choices=['learned', 'again'])


class CardCompleteSerializer(serializers.Serializer):
    module_id = serializers.IntegerField(required=False, allow_null=True)  # null — режим «Повторение»


class QuizSubmitSerializer(serializers.Serializer):
    answers = serializers.ListField(child=serializers.IntegerField(allow_null=True))


class ReadSerializer(serializers.Serializer):
    module_id = serializers.IntegerField()
    section = serializers.ChoiceField(choices=['words', 'grammar', 'text'])


class ProfileUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False, allow_blank=True)
    level = serializers.CharField(max_length=4, required=False, help_text='Код уровня, например b2')


# ---------- Ответы (только для документации OpenAPI) ----------
# Представления выше собирают ответы словарями; эти сериализаторы описывают те же поля
# для drf-spectacular и в самих ответах не используются.

class LevelSerializer(serializers.Serializer):
    code = serializers.CharField()
    title = serializers.CharField(help_text='Название на казахском')
    title_ru = serializers.CharField()
    description = serializers.CharField()
    available = serializers.BooleanField(help_text='Уровень опубликован')


class WordSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    kz = serializers.CharField()
    ru = serializers.CharField()
    module_id = serializers.IntegerField()


class ReviewCardSerializer(WordSerializer):
    hard = serializers.BooleanField(help_text='Трудное слово: «ещё раз» не реже, чем «выучил», и хотя бы дважды')
    due_at = serializers.DateTimeField(help_text='Когда слово стало доступно для повторения (SM-2)')
    interval_days = serializers.IntegerField(help_text='Текущий интервал SM-2, дней')


class ReviewSummarySerializer(serializers.Serializer):
    due = serializers.IntegerField(help_text='Слов к повторению сейчас')
    next_due_at = serializers.DateTimeField(allow_null=True, help_text='Ближайший будущий срок')
    next_count = serializers.IntegerField(help_text='Сколько слов на ближайший срок')
    total = serializers.IntegerField(help_text='Слов в расписании всего')


class GrammarSerializer(serializers.Serializer):
    """Пустой объект {}, если в теме нет правила."""
    title = serializers.CharField(required=False)
    titleRu = serializers.CharField(required=False)
    explanation = serializers.CharField(required=False)
    table = serializers.ListField(
        child=serializers.ListField(child=serializers.CharField()), required=False,
        help_text='Строки таблицы: [форма, шаблон, пример]',
    )
    examples = serializers.ListField(
        child=serializers.ListField(child=serializers.CharField()), required=False,
        help_text='Примеры: [по-казахски, по-русски]',
    )


class TextSerializer(serializers.Serializer):
    title = serializers.CharField(allow_blank=True)
    paragraphs = serializers.ListField(child=serializers.CharField())


class QuestionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    text = serializers.CharField()
    options = serializers.ListField(child=serializers.CharField())


class ModuleBaseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    number = serializers.IntegerField()
    title = serializers.CharField(help_text='Название на казахском')
    title_ru = serializers.CharField()
    emoji = serializers.CharField()
    color = serializers.CharField()
    lessons = serializers.ListField(child=serializers.CharField(), help_text='Названия уроков')


class ModuleShortSerializer(ModuleBaseSerializer):
    word_count = serializers.IntegerField()
    question_count = serializers.IntegerField()


class ModuleDetailSerializer(ModuleBaseSerializer):
    words = WordSerializer(many=True)
    grammar = GrammarSerializer()
    text = TextSerializer()
    questions = QuestionSerializer(many=True, help_text='Без правильных ответов — проверка на сервере')


class LevelContentSerializer(serializers.Serializer):
    level = LevelSerializer()
    modules = ModuleDetailSerializer(many=True)


class CardAnswerResponseSerializer(serializers.Serializer):
    gained = serializers.IntegerField(help_text='Начислено баллов')
    points = serializers.IntegerField(help_text='Баллов всего')
    learned = serializers.IntegerField()
    again = serializers.IntegerField()
    due_at = serializers.DateTimeField(allow_null=True, help_text='Следующее повторение (SM-2)')
    interval_days = serializers.IntegerField(help_text='Интервал SM-2, дней')


class CardCompleteResponseSerializer(serializers.Serializer):
    gained = serializers.IntegerField()
    points = serializers.IntegerField()
    first = serializers.BooleanField(help_text='Тема пройдена впервые')


class QuizResultSerializer(serializers.Serializer):
    question_id = serializers.IntegerField()
    correct_answer = serializers.IntegerField(allow_null=True, help_text='Индекс правильного варианта')
    is_correct = serializers.BooleanField()


class QuizSubmitResponseSerializer(serializers.Serializer):
    correct = serializers.IntegerField()
    total = serializers.IntegerField()
    best = serializers.IntegerField()
    gained = serializers.IntegerField()
    points = serializers.IntegerField()
    results = QuizResultSerializer(many=True)


class WordStatSerializer(serializers.Serializer):
    learned = serializers.IntegerField()
    again = serializers.IntegerField()


class ReadTopicSerializer(serializers.Serializer):
    words = serializers.BooleanField()
    grammar = serializers.BooleanField()
    text = serializers.BooleanField()


class RankSerializer(serializers.Serializer):
    title = serializers.CharField(help_text='Звание на казахском')
    ru = serializers.CharField()
    next = serializers.CharField(allow_null=True, help_text='Следующее звание; null — уже высшее')
    to_next = serializers.IntegerField(help_text='Баллов до следующего звания')


class ProgressSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    level = serializers.CharField(allow_null=True)
    points = serializers.IntegerField()
    rank = RankSerializer()
    streak = serializers.IntegerField(help_text='Дней подряд')
    activeDays = serializers.ListField(child=serializers.CharField(), help_text='Даты активности, YYYY-MM-DD')
    wordStats = serializers.DictField(child=WordStatSerializer(), help_text='Ключ — id слова')
    completedCardTopics = serializers.ListField(child=serializers.IntegerField(), help_text='id тем')
    quizBest = serializers.DictField(child=serializers.IntegerField(), help_text='Ключ — id темы')
    readTopics = serializers.DictField(child=ReadTopicSerializer(), help_text='Ключ — id темы')


class LeaderboardRowSerializer(serializers.Serializer):
    place = serializers.IntegerField()
    name = serializers.CharField()
    points = serializers.IntegerField()
    region = serializers.CharField(allow_blank=True)
    region_label = serializers.CharField(allow_blank=True)
    me = serializers.BooleanField(help_text='Это текущий пользователь')


class LeaderboardMeSerializer(serializers.Serializer):
    place = serializers.IntegerField(help_text='Место в этом рейтинге (с учётом фильтра по региону)')
    points = serializers.IntegerField()
    name = serializers.CharField(help_text='имя для аватара')


class LeaderboardSerializer(serializers.Serializer):
    region = serializers.CharField(allow_null=True, help_text='Фильтр по региону; null — все')
    total = serializers.IntegerField(help_text='Сколько учеников в рейтинге')
    top = LeaderboardRowSerializer(many=True)
    me = LeaderboardMeSerializer(allow_null=True, help_text='null — пользователь не участвует в этом рейтинге')

