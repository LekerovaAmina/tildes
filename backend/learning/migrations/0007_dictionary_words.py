"""Общий словарь (dictionary_words) и слова уроков (lesson_words); поля SM-2 в user_word_progress.

Шаг 1 из 3: только новые таблицы и поля. Перенос данных — 0008, удаление старой таблицы words — 0009.
"""
import django.db.models.deletion
from django.db import migrations, models

STATUS = [('draft', 'Черновик'), ('review', 'На проверке'), ('published', 'Опубликовано'), ('archived', 'В архиве')]


class Migration(migrations.Migration):

    dependencies = [
        ('learning', '0006_ai_answer_failed'),
    ]

    operations = [
        migrations.CreateModel(
            name='DictionaryWord',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создано')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Изменено')),
                ('kz', models.CharField(max_length=200, verbose_name='Слово (каз.)')),
                ('ru', models.CharField(max_length=300, verbose_name='Перевод')),
                ('key', models.CharField(editable=False, max_length=510, unique=True, verbose_name='Ключ')),
                ('transcription', models.CharField(blank=True, max_length=200, verbose_name='Транскрипция')),
                ('part_of_speech', models.CharField(blank=True, max_length=30, verbose_name='Часть речи')),
                ('example_kz', models.TextField(blank=True, verbose_name='Пример (каз.)')),
                ('example_ru', models.TextField(blank=True, verbose_name='Пример (рус.)')),
                ('audio', models.ForeignKey(blank=True, limit_choices_to={'kind': 'audio'}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='learning.mediafile', verbose_name='Аудио')),
                ('image', models.ForeignKey(blank=True, limit_choices_to={'kind': 'image'}, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='learning.mediafile', verbose_name='Картинка')),
            ],
            options={
                'verbose_name': 'Слово словаря',
                'verbose_name_plural': 'Словарь',
                'db_table': 'dictionary_words',
                'ordering': ['kz'],
            },
        ),
        migrations.CreateModel(
            name='LessonWord',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='Создано')),
                ('updated_at', models.DateTimeField(auto_now=True, verbose_name='Изменено')),
                ('sort_order', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                ('status', models.CharField(choices=STATUS, db_index=True, default='draft', max_length=10, verbose_name='Статус')),
                ('lesson', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lesson_words_new', to='learning.lesson', verbose_name='Урок')),
                ('word', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='lesson_links', to='learning.dictionaryword', verbose_name='Слово')),
            ],
            options={
                'verbose_name': 'Слово урока',
                'verbose_name_plural': 'Слова уроков',
                'db_table': 'lesson_words',
                'ordering': ['lesson', 'sort_order'],
                'constraints': [models.UniqueConstraint(fields=('lesson', 'word'), name='lesson_words_uniq')],
            },
        ),
        migrations.AddField(model_name='userwordprogress', name='due_at',
                            field=models.DateTimeField(blank=True, db_index=True, null=True)),
        migrations.AddField(model_name='userwordprogress', name='interval_days',
                            field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name='userwordprogress', name='ease', field=models.FloatField(default=2.5)),
        migrations.AddField(model_name='userwordprogress', name='repetitions',
                            field=models.PositiveIntegerField(default=0)),
        migrations.AddIndex(model_name='userwordprogress',
                            index=models.Index(fields=['user', 'due_at'], name='user_word_due_idx')),
        # Временные ссылки на словарь; в 0009 старые word удаляются, а эти получают имя word
        migrations.AddField(model_name='userwordprogress', name='dict_word', field=models.ForeignKey(
            null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='learning.dictionaryword')),
        migrations.AddField(model_name='cardanswer', name='dict_word', field=models.ForeignKey(
            null=True, on_delete=django.db.models.deletion.CASCADE, related_name='+', to='learning.dictionaryword')),
    ]
