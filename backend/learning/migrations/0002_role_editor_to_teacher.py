"""Роль editor («Редактор контента») переименована в teacher («Учитель»)."""

from django.db import migrations, models


def editor_to_teacher(apps, schema_editor):
    apps.get_model('learning', 'User').objects.filter(role='editor').update(role='teacher')


def teacher_to_editor(apps, schema_editor):
    apps.get_model('learning', 'User').objects.filter(role='teacher').update(role='editor')


class Migration(migrations.Migration):

    dependencies = [
        ('learning', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(editor_to_teacher, teacher_to_editor),
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.CharField(
                choices=[('student', 'Ученик'), ('teacher', 'Учитель'), ('admin', 'Администратор')],
                default='student',
                max_length=10,
                verbose_name='Роль',
            ),
        ),
    ]
