"""Шаг 3 из 3: прогресс и ответы ссылаются на словарь, старая таблица words удаляется."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('learning', '0008_words_to_dictionary'),
    ]

    operations = [
        migrations.RemoveConstraint(model_name='userwordprogress', name='user_word_progress_uniq'),
        migrations.RemoveField(model_name='userwordprogress', name='word'),
        migrations.RemoveField(model_name='cardanswer', name='word'),
        migrations.RenameField(model_name='userwordprogress', old_name='dict_word', new_name='word'),
        migrations.RenameField(model_name='cardanswer', old_name='dict_word', new_name='word'),
        migrations.AlterField(model_name='userwordprogress', name='word', field=models.ForeignKey(
            on_delete=django.db.models.deletion.CASCADE, related_name='+', to='learning.dictionaryword')),
        migrations.AlterField(model_name='cardanswer', name='word', field=models.ForeignKey(
            on_delete=django.db.models.deletion.CASCADE, related_name='+', to='learning.dictionaryword')),
        migrations.AddConstraint(model_name='userwordprogress', constraint=models.UniqueConstraint(
            fields=('user', 'word'), name='user_word_progress_uniq')),
        migrations.DeleteModel(name='Word'),
        migrations.AlterField(model_name='lessonword', name='lesson', field=models.ForeignKey(
            on_delete=django.db.models.deletion.CASCADE, related_name='words', to='learning.lesson',
            verbose_name='Урок')),
    ]
