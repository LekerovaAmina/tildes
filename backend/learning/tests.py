from django.core.management import call_command
from django.db import connection
from django.core.management.base import CommandError
from django.test import Client, TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from .models import (
    AuditLog,
    CardAnswer,
    CardSession,
    Module,
    PointTransaction,
    QuizAttempt,
    QuizAttemptAnswer,
    User,
    UserActivityDay,
    DictionaryWord,
    LessonWord,
    UserLessonProgress,
    UserWordProgress,
)

SCHEMA_TABLES = {
    # Пользователи и контент
    'levels', 'users', 'modules', 'media_files', 'lessons', 'lesson_blocks', 'dictionary_words', 'lesson_words',
    'texts',
    'grammar_rules', 'grammar_table_rows', 'grammar_examples', 'quizzes', 'quiz_questions', 'quiz_options',
    # Админка
    'audit_log',
    # Прогресс ученика
    'point_transactions', 'user_activity_days', 'user_word_progress', 'user_lesson_progress',
    'user_step_progress', 'card_sessions', 'card_answers', 'quiz_attempts', 'quiz_attempt_answers',
    # ИИ-проверка
    'ai_answers',
    # Звонки с персонажем (приложение speaking)
    'characters', 'speaking_scenarios', 'scenario_steps', 'call_sessions', 'call_answers', 'call_reports',
    'voice_consents', 'user_daily_stats',
}


class SchemaTests(TestCase):
    def test_all_34_tables_exist(self):
        self.assertEqual(len(SCHEMA_TABLES), 34)
        self.assertNotIn('words', set(connection.introspection.table_names()))
        self.assertLessEqual(SCHEMA_TABLES, set(connection.introspection.table_names()))

    def test_reserved_tables_not_created_yet(self):
        tables = set(connection.introspection.table_names())
        self.assertFalse({'listening_tasks', 'speaking_tasks', 'writing_tasks'} & tables)


class ApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_content', verbosity=0)

    def setUp(self):
        self.client = APIClient(HTTP_X_DEVICE_ID='test-device')
        self.module = Module.objects.get(level__code='B2', number=1)
        self.words = list(DictionaryWord.objects.filter(lesson_links__lesson__module=self.module).distinct())

    def answers(self):
        detail = self.client.get(f'/api/modules/{self.module.id}/').json()
        from .models import QuizQuestion
        return [
            next(i for i, o in enumerate(QuizQuestion.objects.get(pk=q['id']).options.all()) if o.is_correct)
            for q in detail['questions']
        ]

    def test_content_structure(self):
        self.assertEqual(self.module.lessons.count(), 4)
        main = self.module.lessons.first()
        self.assertEqual(main.code, '1.1')
        self.assertEqual(
            list(main.blocks.values_list('block_type', flat=True)), ['words', 'cards', 'grammar', 'text', 'quiz'],
        )
        self.assertEqual(LessonWord.objects.count(), 225)
        self.assertEqual(DictionaryWord.objects.count(), 225)

    def test_content_api(self):
        self.assertEqual(len(self.client.get('/api/levels/').json()), 5)
        self.assertEqual(len(self.client.get('/api/levels/b2/modules/').json()), 10)
        content = self.client.get('/api/levels/b2/content/').json()
        self.assertEqual(len(content['modules']), 10)
        detail = self.client.get(f'/api/modules/{self.module.id}/').json()
        self.assertEqual(len(detail['words']), len(self.words))
        self.assertEqual(len(detail['lessons']), 4)
        self.assertTrue(detail['grammar']['table'])
        self.assertTrue(detail['text']['paragraphs'])
        self.assertNotIn('answer', detail['questions'][0])
        self.assertEqual(len(detail['questions'][0]['options']), 4)

    def test_unpublished_content_hidden(self):
        Module.objects.filter(pk=self.module.pk).update(status='draft')
        self.assertEqual(len(self.client.get('/api/levels/b2/modules/').json()), 9)
        self.assertEqual(self.client.get(f'/api/modules/{self.module.id}/').status_code, 404)

    def test_cards_points_and_session(self):
        r = self.client.post('/api/cards/answer/', {'word_id': self.words[0].id, 'result': 'learned'}, format='json').json()
        self.assertEqual(r['points'], 10)
        self.client.post('/api/cards/answer/', {'word_id': self.words[1].id, 'result': 'again'}, format='json')
        r = self.client.post('/api/cards/complete/', {'module_id': self.module.id}, format='json').json()
        self.assertEqual((r['gained'], r['first'], r['points']), (30, True, 42))

        session = CardSession.objects.get()
        self.assertEqual((session.mode, session.module_id, session.cards_total), ('topic', self.module.id, 2))
        self.assertEqual((session.learned_count, session.again_count, session.points_earned), (1, 1, 42))
        self.assertIsNotNone(session.finished_at)
        self.assertEqual(CardAnswer.objects.filter(session=session).count(), 2)

        r = self.client.post('/api/cards/complete/', {'module_id': self.module.id}, format='json').json()
        self.assertEqual((r['gained'], r['first']), (10, False))
        # SM-2: оба слова теперь ждут завтрашнего дня — сегодня повторять нечего
        self.assertEqual(self.client.get('/api/cards/review/').json(), [])
        summary = self.client.get('/api/cards/review/summary/').json()
        self.assertEqual((summary['due'], summary['next_count'], summary['total']), (0, 2, 2))

        user = User.objects.get()
        self.assertEqual(sum(PointTransaction.objects.values_list('amount', flat=True)), user.points)
        self.assertTrue(user.is_device)
        self.assertEqual(UserActivityDay.objects.count(), 1)

    def test_quiz_only_rewards_improvement(self):
        answers = self.answers()
        wrong = [(a + 1) % 4 for a in answers]
        r = self.client.post(f'/api/modules/{self.module.id}/quiz/', {'answers': wrong[:2] + answers[2:]}, format='json').json()
        self.assertEqual((r['correct'], r['gained']), (3, 15))
        r = self.client.post(f'/api/modules/{self.module.id}/quiz/', {'answers': answers}, format='json').json()
        self.assertEqual((r['correct'], r['gained'], r['best']), (5, 10, 5))
        r = self.client.post(f'/api/modules/{self.module.id}/quiz/', {'answers': answers}, format='json').json()
        self.assertEqual(r['gained'], 0)
        self.assertEqual(QuizAttempt.objects.count(), 3)
        self.assertEqual(QuizAttemptAnswer.objects.count(), 15)

    def test_progress_and_reset(self):
        self.client.patch('/api/progress/', {'name': 'Амина', 'level': 'b2'}, format='json')
        self.client.post('/api/topics/read/', {'module_id': self.module.id, 'section': 'grammar'}, format='json')
        self.client.post('/api/cards/answer/', {'word_id': self.words[0].id, 'result': 'again'}, format='json')
        self.client.post('/api/cards/complete/', {'module_id': self.module.id}, format='json')
        self.client.post(f'/api/modules/{self.module.id}/quiz/', {'answers': self.answers()}, format='json')

        p = self.client.get('/api/progress/').json()
        self.assertEqual((p['name'], p['level'], p['points'], p['streak']), ('Амина', 'B2', 57, 1))
        self.assertEqual(p['completedCardTopics'], [self.module.id])
        self.assertEqual(p['quizBest'], {str(self.module.id): 5})
        self.assertEqual(p['readTopics'][str(self.module.id)], {'words': False, 'grammar': True, 'text': False})
        self.assertEqual(p['wordStats'][str(self.words[0].id)], {'learned': 0, 'again': 1})

        lb = self.client.get('/api/leaderboard/').json()
        self.assertEqual((lb['top'][0]['name'], lb['top'][0]['me']), ('Амина', True))
        self.assertEqual(lb['me'], {'place': 1, 'points': 57, 'name': 'Амина'})

        self.client.post('/api/progress/reset/')
        p = self.client.get('/api/progress/').json()
        self.assertEqual((p['points'], p['wordStats'], p['completedCardTopics']), (0, {}, []))
        self.assertFalse(PointTransaction.objects.exists())

    def test_reload_keeps_progress(self):
        self.client.post('/api/cards/answer/', {'word_id': self.words[0].id, 'result': 'learned'}, format='json')
        self.client.post('/api/cards/complete/', {'module_id': self.module.id}, format='json')
        call_command('load_content', verbosity=0)
        self.assertTrue(LessonWord.objects.filter(word=self.words[0]).exists())
        self.assertEqual(UserWordProgress.objects.get().word_id, self.words[0].id)
        self.assertEqual(UserLessonProgress.objects.get().cards_completions, 1)
        self.assertEqual(self.client.get('/api/progress/').json()['completedCardTopics'], [self.module.id])

    def test_device_id_required(self):
        self.assertEqual(APIClient().get('/api/progress/').status_code, 400)


class AdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_content', verbosity=0)

    def test_roles(self):
        student = User.objects.create_user('s@example.com', 'pass-12345')
        editor = User.objects.create_user('e@example.com', 'pass-12345', role=User.Role.TEACHER)
        admin = User.objects.create_superuser('a@example.com', 'pass-12345')
        self.assertFalse(student.is_staff)
        self.assertTrue(editor.has_perm('learning.change_word'))
        self.assertFalse(editor.has_perm('learning.change_user'))
        self.assertTrue(admin.has_perm('learning.change_user'))

    def test_teacher_and_admin_permissions(self):
        from types import SimpleNamespace

        from .permissions import IsAdmin, IsTeacher

        student = User.objects.create_user('s2@example.com', 'pass-12345')
        teacher = User.objects.create_user('t2@example.com', 'pass-12345', role=User.Role.TEACHER)
        admin = User.objects.create_user('a2@example.com', 'pass-12345', role=User.Role.ADMIN)
        superuser = User.objects.create_superuser('su@example.com', 'pass-12345')
        allowed = lambda perm, user: perm().has_permission(SimpleNamespace(user=user), None)  # noqa: E731

        self.assertEqual([allowed(IsTeacher, u) for u in (student, teacher, admin, superuser)],
                         [False, True, True, True])
        self.assertEqual([allowed(IsAdmin, u) for u in (student, teacher, admin, superuser)],
                         [False, False, True, True])
        teacher.is_active = False
        self.assertFalse(allowed(IsTeacher, teacher))

    def test_migration_moves_editors_to_teachers(self):
        from importlib import import_module

        from django.apps import apps

        migration = import_module('learning.migrations.0002_role_editor_to_teacher')
        old = User.objects.create_user('old-editor@example.com', 'pass-12345')
        User.objects.filter(pk=old.pk).update(role='editor')
        migration.editor_to_teacher(apps, None)
        old.refresh_from_db()
        self.assertEqual(old.role, User.Role.TEACHER)
        migration.teacher_to_editor(apps, None)
        old.refresh_from_db()
        self.assertEqual(old.role, 'editor')

    def test_edit_writes_audit_log(self):
        admin = User.objects.create_superuser('a@example.com', 'pass-12345')
        self.client.force_login(admin)
        word = DictionaryWord.objects.first()
        link = word.lesson_links.get()
        r = self.client.post(f'/django-admin/learning/dictionaryword/{word.id}/change/', {
            'kz': word.kz, 'ru': 'новый перевод', 'transcription': '',
            'part_of_speech': '', 'example_kz': '', 'example_ru': '',
            'lesson_links-TOTAL_FORMS': '1', 'lesson_links-INITIAL_FORMS': '1',
            'lesson_links-0-id': link.id, 'lesson_links-0-word': word.id, 'lesson_links-0-lesson': link.lesson_id,
            'lesson_links-0-sort_order': link.sort_order, 'lesson_links-0-status': 'published',
        })
        self.assertEqual(r.status_code, 302)
        log = AuditLog.objects.get()
        self.assertEqual((log.action, log.entity_type, log.entity_id, log.actor),
                         ('update', 'dictionary_words', word.id, admin))
        self.assertEqual(log.changes['ru'][1], 'новый перевод')

    def test_admin_pages_open(self):
        self.client.force_login(User.objects.create_superuser('a@example.com', 'pass-12345'))
        for path in ['', 'learning/user/', 'learning/user/add/', 'learning/module/', 'learning/lesson/1/change/',
                     'learning/grammarrule/1/change/', 'learning/quizquestion/1/change/', 'learning/auditlog/',
                     'learning/mediafile/add/', 'learning/pointtransaction/']:
            self.assertEqual(self.client.get('/django-admin/' + path).status_code, 200, path)


class AuthApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_register_login_me_logout(self):
        r = self.client.post('/api/auth/register/', {'email': 'Aru@Example.kz', 'password': 'Qazaq-Til-2026', 'name': 'Ару'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.data['user']['email'], 'aru@example.kz')
        user = User.objects.get(email='aru@example.kz')
        self.assertTrue(user.check_password('Qazaq-Til-2026'))

        r = self.client.post('/api/auth/login/', {'email': 'aru@example.kz', 'password': 'wrong-pass-1'}, format='json')
        self.assertEqual(r.status_code, 401, r.content)  # не 403
        self.assertEqual(r.data['detail'], 'Неверный email или пароль.')
        self.assertEqual(r['WWW-Authenticate'], 'Token')

        r = self.client.post('/api/auth/login/', {'email': 'ARU@example.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        self.assertEqual(r.status_code, 200)
        token = r.data['token']

        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        r = self.client.get('/api/auth/me/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['user']['name'], 'Ару')
        # Остальной API видит вошедшего пользователя без X-Device-Id
        self.assertEqual(self.client.get('/api/progress/').status_code, 200)

        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 200)
        self.assertEqual(self.client.get('/api/auth/me/').status_code, 401)

    def test_register_validation(self):
        self.client.post('/api/auth/register/', {'email': 'a@b.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        r = self.client.post('/api/auth/register/', {'email': 'A@b.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('email', r.data)
        r = self.client.post('/api/auth/register/', {'email': 'c@b.kz', 'password': '123'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('password', r.data)

    def test_register_keeps_device_progress(self):
        self.client.get('/api/progress/', HTTP_X_DEVICE_ID='dev-1')
        device_user = User.objects.get(email='dev-1@' + User.DEVICE_EMAIL_DOMAIN)
        r = self.client.post('/api/auth/register/', {'email': 'd@b.kz', 'password': 'Qazaq-Til-2026'}, format='json', HTTP_X_DEVICE_ID='dev-1')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['user']['id'], device_user.id)
        self.assertFalse(User.objects.filter(email='dev-1@' + User.DEVICE_EMAIL_DOMAIN).exists())

    def test_staff_login_opens_admin(self):
        User.objects.create_superuser('boss@b.kz', 'Qazaq-Til-2026')
        r = self.client.post('/api/auth/login/', {'email': 'boss@b.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['redirect'], '/django-admin/')
        self.assertTrue(r.data['user']['is_staff'])
        # Сессия открыта — админка пускает без повторного входа
        self.assertEqual(self.client.get('/django-admin/').status_code, 200)

    def test_student_login_has_no_redirect(self):
        self.client.post('/api/auth/register/', {'email': 's@b.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        r = self.client.post('/api/auth/login/', {'email': 's@b.kz', 'password': 'Qazaq-Til-2026'}, format='json')
        self.assertNotIn('redirect', r.data)
        self.assertFalse(r.data['user']['is_staff'])
        self.assertEqual(self.client.get('/django-admin/').status_code, 302)  # на страницу входа админки

    def test_admin_login_through_frontend_address(self):
        """Админка через прокси Vite: форма входа приходит с Origin http://localhost:5173 — не 403."""
        User.objects.create_superuser('boss@b.kz', 'Qazaq-Til-2026')
        browser = Client(enforce_csrf_checks=True)
        browser.get('/django-admin/login/')
        r = browser.post(
            '/django-admin/login/?next=/django-admin/',
            {'username': 'boss@b.kz', 'password': 'Qazaq-Til-2026', 'csrfmiddlewaretoken': browser.cookies['csrftoken'].value},
            HTTP_ORIGIN='http://localhost:5173',
        )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r.url, '/django-admin/')

    @override_settings(DEBUG=True)
    def test_ensure_admin_creates_default_admin(self):
        call_command('ensure_admin', verbosity=0)
        call_command('ensure_admin', verbosity=0)  # повторный запуск ничего не ломает
        admin = User.objects.get(email='admin@admin.com')
        self.assertTrue(admin.is_superuser and admin.is_staff)
        self.assertTrue(admin.check_password('admin123'))
        r = self.client.post('/api/auth/login/', {'email': 'admin@admin.com', 'password': 'admin123'}, format='json')
        self.assertEqual(r.data['redirect'], '/django-admin/')

    def test_ensure_admin_refuses_default_password_in_production(self):
        with self.assertRaises(CommandError):
            call_command('ensure_admin', verbosity=0)  # в тестах DEBUG=False, как в продакшене
        self.assertFalse(User.objects.filter(email='admin@admin.com').exists())



class PanelApiTests(TestCase):
    """API админ-панели (learning/panel_api.py)."""

    @classmethod
    def setUpTestData(cls):
        call_command('load_content', verbosity=0)
        cls.admin = User.objects.create_superuser('boss@b.kz', 'Qazaq-Til-2026')
        cls.student = User.objects.create_user('kid@b.kz', 'Qazaq-Til-2026')

    def client_for(self, user):
        from rest_framework.authtoken.models import Token
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.get_or_create(user=user)[0].key}')
        return c

    def setUp(self):
        self.api = self.client_for(self.admin)
        self.module = Module.objects.get(level__code='B2', number=1)

    def test_only_staff(self):
        self.assertEqual(APIClient().get('/api/panel/dashboard/').status_code, 401)
        self.assertEqual(self.client_for(self.student).get('/api/panel/dashboard/').status_code, 403)
        editor = User.objects.create_user('ed@b.kz', 'Qazaq-Til-2026', role=User.Role.TEACHER)
        self.assertEqual(self.client_for(editor).get('/api/panel/dashboard/').status_code, 200)

    def test_dashboard_hides_activity_and_audit_from_teacher(self):
        teacher = User.objects.create_user('teach@b.kz', 'Qazaq-Til-2026', role=User.Role.TEACHER)
        d = self.client_for(teacher).get('/api/panel/dashboard/').json()
        self.assertEqual(set(d), {'level', 'stats', 'coverage', 'drafts'})
        d = self.api.get('/api/panel/dashboard/').json()
        self.assertIn('activity', d)
        self.assertIn('recent', d)

    def test_dashboard_and_levels(self):
        d = self.api.get('/api/panel/dashboard/').json()
        self.assertEqual(d['stats'], {'modules': 10, 'lessons': 40, 'words': 225, 'questions': 50})
        self.assertEqual(len(d['coverage']), 5)
        r = self.api.get('/api/panel/levels/b2/modules/').json()
        self.assertEqual(len(r['modules']), 10)
        self.assertEqual(r['modules'][0]['lessons'][0]['letter'], 'А')
        self.assertEqual(r['modules'][0]['lessons'][0]['blocks'], ['cards', 'grammar', 'text', 'quiz'])

    def test_lesson_from_draft_to_published(self):
        lesson = self.api.post(f'/api/panel/modules/{self.module.id}/lessons/', {'title_kz': 'Жаңа сабақ'}, format='json').json()
        lid = lesson['id']
        self.assertEqual(lesson['status'], 'draft')
        self.assertEqual(lesson['letter'], 'Г')  # пятый урок модуля

        # пустой урок публиковать нельзя; ok в readiness — булевы, а не строки "True"/"False"
        r = self.api.post(f'/api/panel/lessons/{lid}/publish/')
        self.assertEqual(r.status_code, 400)
        body = r.json()
        self.assertEqual(body['detail'], 'Урок не готов к публикации')
        self.assertIs(body['readiness']['ok'], False)
        self.assertTrue(all(isinstance(i['ok'], bool) for i in body['readiness']['items']), body['readiness'])

        self.api.patch(f'/api/panel/lessons/{lid}/', {'title_ru': 'Новый урок'}, format='json')
        csv_rows = '\n'.join(f'сөз{i};слово {i};зат есім' for i in range(9))
        self.assertEqual(self.api.post(f'/api/panel/lessons/{lid}/words/import/', {'csv': csv_rows}, format='json').json()['count'], 9)
        w = self.api.post(f'/api/panel/lessons/{lid}/words/', {'kz': 'көңіл', 'ru': 'душа'}, format='json')
        self.assertEqual(w.status_code, 201)
        self.api.put(f'/api/panel/lessons/{lid}/grammar/', {
            'title_kz': 'Ереже', 'title_ru': 'Правило', 'explanation': 'Түсініктеме',
            'table': [{'form': 'А', 'pattern': 'Б', 'example': 'В'}], 'examples': [{'kz': 'Мысал', 'ru': 'Пример'}],
        }, format='json')
        r = self.api.put(f'/api/panel/lessons/{lid}/text-quiz/', {
            'text': {'title': 'Мәтін', 'paragraphs': ['Бірінші абзац.', 'Екінші абзац.']},
            'questions': [{'prompt': 'Сұрақ?', 'options': ['Иә', 'Жоқ'], 'correct': 1}],
        }, format='json').json()
        self.assertEqual(r['questions'][0]['correct'], 1)

        # последний пункт готовности — опубликованный сценарий звонка
        detail = self.api.get(f'/api/panel/lessons/{lid}/').json()
        call = next(i for i in detail['readiness']['items'] if i['key'] == 'call')
        self.assertEqual((call['ok'], call['label']), (False, 'Звонок: сценария нет'))
        self.assertEqual(self.api.put(f'/api/panel/lessons/{lid}/scenario/', {'status': 'published', 'steps': [
            {'type': 'question', 'text_kz': 'Қалайсыз?'}]}, format='json').status_code, 200)

        detail = self.api.get(f'/api/panel/lessons/{lid}/').json()
        self.assertTrue(detail['readiness']['ok'], detail['readiness'])
        self.assertEqual([b['type'] for b in detail['blocks']], ['cards', 'grammar', 'text', 'quiz'])

        # пока урок черновик, ученики его слов не видят
        student_words = lambda: len(APIClient().get(f'/api/modules/{self.module.id}/').json()['words'])  # noqa: E731
        before = student_words()
        self.assertEqual(self.api.post(f'/api/panel/lessons/{lid}/publish/').status_code, 200)
        self.assertEqual(student_words(), before + 10)
        self.assertTrue(AuditLog.objects.filter(action='publish', entity_type='lessons', entity_id=lid).exists())

    def test_words_bulk_and_blocks(self):
        lid = self.api.post(f'/api/panel/modules/{self.module.id}/lessons/', {}, format='json').json()['id']
        self.assertEqual(self.api.post(f'/api/panel/lessons/{lid}/blocks/', {'type': 'text'}, format='json').status_code, 201)
        self.assertEqual(self.api.post(f'/api/panel/lessons/{lid}/blocks/', {'type': 'text'}, format='json').status_code, 400)
        ids = [self.api.post(f'/api/panel/lessons/{lid}/words/', {'kz': f'a{i}', 'ru': f'b{i}'}, format='json').json()['id']
               for i in range(3)]
        self.api.post(f'/api/panel/lessons/{lid}/words/bulk/', {'ids': ids[:2], 'action': 'delete'}, format='json')
        self.assertEqual(len(self.api.get(f'/api/panel/lessons/{lid}/words/').json()['words']), 1)
        r = self.api.delete(f'/api/panel/lessons/{lid}/blocks/cards/').json()
        self.assertEqual([b['type'] for b in r['blocks']], ['text'])
        self.assertEqual(LessonWord.objects.filter(lesson_id=lid).count(), 0)

    def test_search(self):
        r = self.api.get('/api/panel/search/', {'q': 'көңіл'}).json()
        self.assertTrue(r['lessons'] and r['words'])

    def test_search_case_insensitive_cyrillic(self):
        # PostgreSQL (ILIKE) сам ищет без учёта регистра кириллицы — отдельная ветка для SQLite больше не нужна
        r = self.api.get('/api/panel/search/', {'q': 'КӨҢІЛ'}).json()
        self.assertTrue(r['lessons'] and r['words'])


class ProfileApiTests(TestCase):
    """PATCH /api/me/ — страница «Профиль»."""

    @classmethod
    def setUpTestData(cls):
        call_command('load_content', verbosity=0)

    def setUp(self):
        from rest_framework.authtoken.models import Token
        self.user = User.objects.create_user('me@b.kz', 'Qazaq-Til-2026', display_name='Ару')
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}')

    def test_get_and_patch(self):
        r = self.api.get('/api/me/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.data['user']['region'], r.data['user']['region_label']), ('', ''))

        r = self.api.patch('/api/me/', {'name': '  Әсем ', 'level': 'b2', 'region': 'karaganda'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data['user']['name'], 'Әсем')
        self.assertEqual(r.data['user']['level'], 'B2')
        self.assertEqual(r.data['user']['region_label'], 'Карагандинская область')

        # Меняются только переданные поля
        r = self.api.patch('/api/me/', {'region': 'other'}, format='json')
        self.user.refresh_from_db()
        self.assertEqual((self.user.display_name, self.user.region, self.user.current_level.code), ('Әсем', 'other', 'B2'))
        self.assertEqual(r.data['user']['region_label'], 'Другая страна')

    def test_validation_and_auth(self):
        r = self.api.patch('/api/me/', {'region': 'mars', 'level': 'z9'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.data), {'region', 'level'})
        self.assertEqual(APIClient().patch('/api/me/', {'name': 'x'}, format='json').status_code, 401)


class LastSeenTests(TestCase):
    """learning/middleware.py: last_seen_at обновляется не чаще раза в минуту."""

    def setUp(self):
        from django.core.cache import cache
        from rest_framework.authtoken.models import Token
        cache.clear()
        self.user = User.objects.create_user('seen@b.kz', 'Qazaq-Til-2026')
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.user).key}')

    def seen(self):
        self.user.refresh_from_db()
        return self.user.last_seen_at

    def test_token_user_once_per_minute(self):
        from datetime import timedelta
        from unittest import mock

        from django.core.cache import cache
        from django.utils import timezone

        self.assertIsNone(self.seen())
        self.api.get('/api/me/')
        first = self.seen()
        self.assertIsNotNone(first)

        self.api.get('/api/me/')  # та же минута — не трогаем
        self.assertEqual(self.seen(), first)

        # Кеш сброшен, но минута не прошла — UPDATE всё равно не срабатывает
        cache.clear()
        self.api.get('/api/me/')
        self.assertEqual(self.seen(), first)

        # Прошло больше минуты
        cache.clear()
        later = timezone.now() + timedelta(minutes=2)
        with mock.patch('learning.middleware.timezone.now', return_value=later):
            self.api.get('/api/me/')
        self.assertEqual(self.seen(), later)

    def test_device_user_and_non_api(self):
        from . import services

        c = APIClient()
        c.get('/api/progress/', HTTP_X_DEVICE_ID='dev-seen-1')
        device_user = User.objects.get(email=services.device_email('dev-seen-1'))
        self.assertIsNotNone(device_user.last_seen_at)

        self.api.get('/django-admin/login/')  # не /api/ — не считается
        self.assertIsNone(self.seen())


class PasswordResetTests(TestCase):
    """POST /api/auth/password/reset/ и …/confirm/."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # счётчик попыток AuthThrottle
        self.api = APIClient()
        self.user = User.objects.create_user('reset@b.kz', 'Old-Qazaq-2026', display_name='Ару')

    def request_link(self, email='reset@b.kz'):
        import re

        from django.core import mail

        mail.outbox.clear()
        r = self.api.post('/api/auth/password/reset/', {'email': email}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data, {'ok': True})
        if not mail.outbox:
            return None
        m = re.search(r'/reset\?uid=([\w-]+)&token=([\w-]+)', mail.outbox[0].body)
        return {'uid': m.group(1), 'token': m.group(2)}

    def confirm(self, link, password='New-Qazaq-2026'):
        return self.api.post('/api/auth/password/reset/confirm/', {**link, 'password': password}, format='json')

    def test_full_flow(self):
        from django.core import mail
        from rest_framework.authtoken.models import Token

        Token.objects.create(user=self.user)
        link = self.request_link('RESET@b.kz')
        self.assertEqual(mail.outbox[0].to, ['reset@b.kz'])
        self.assertIn('http://localhost:5173/reset?uid=', mail.outbox[0].body)

        r = self.confirm(link)
        self.assertEqual(r.status_code, 200, r.content)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('New-Qazaq-2026'))
        self.assertFalse(Token.objects.filter(user=self.user).exists())  # выход на всех устройствах

        # Ссылка одноразовая
        r = self.confirm(link, 'Third-Qazaq-2026')
        self.assertEqual(r.status_code, 400)
        self.assertIn('detail', r.data)

    def test_unknown_email_and_device_users_get_no_mail(self):
        self.assertIsNone(self.request_link('nobody@b.kz'))
        User.objects.create_user('dev-1@' + User.DEVICE_EMAIL_DOMAIN)
        self.assertIsNone(self.request_link('dev-1@' + User.DEVICE_EMAIL_DOMAIN))

    def test_link_expires_after_an_hour(self):
        from datetime import datetime, timedelta
        from unittest import mock

        link = self.request_link()
        later = datetime.now() + timedelta(hours=1, minutes=1)
        with mock.patch('django.contrib.auth.tokens.PasswordResetTokenGenerator._now', return_value=later):
            r = self.confirm(link)
        self.assertEqual(r.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('Old-Qazaq-2026'))

    def test_bad_link_and_weak_password(self):
        self.assertEqual(self.confirm({'uid': 'xx', 'token': 'bad'}).status_code, 400)
        r = self.confirm(self.request_link(), '123')
        self.assertEqual(r.status_code, 400)
        self.assertIn('password', r.data)


@override_settings(GOOGLE_CLIENT_ID='test-client.apps.googleusercontent.com')
class GoogleLoginTests(TestCase):
    """POST /api/auth/google/ — проверка токена Google подменяется (сеть в тестах не нужна)."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()  # счётчик попыток AuthThrottle
        self.api = APIClient()

    def google(self, claims=None, error=None, **headers):
        from unittest import mock

        claims = claims or {'email': 'Aru@Gmail.com', 'email_verified': True, 'name': 'Ару Google'}
        with mock.patch('learning.auth.verify_google_token', side_effect=error, return_value=claims):
            return self.api.post('/api/auth/google/', {'id_token': 'jwt'}, format='json', **headers)

    def test_config(self):
        self.assertEqual(self.api.get('/api/auth/google/').data, {'client_id': 'test-client.apps.googleusercontent.com'})
        with override_settings(GOOGLE_CLIENT_ID=''):
            self.assertEqual(self.api.get('/api/auth/google/').data, {'client_id': None})
            self.assertEqual(self.google().status_code, 503)

    def test_new_then_existing_account(self):
        r = self.google()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.data['created'])
        user = User.objects.get(email='aru@gmail.com')
        self.assertEqual(user.display_name, 'Ару Google')
        self.assertFalse(user.has_usable_password())

        r = self.google()
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['created'])
        self.assertEqual(r.data['user']['id'], user.id)
        self.assertEqual(User.objects.filter(email='aru@gmail.com').count(), 1)

        # Пароля нет, но через «Забыли пароль?» его можно задать
        from django.core import mail
        self.api.post('/api/auth/password/reset/', {'email': 'aru@gmail.com'}, format='json')
        self.assertEqual(len(mail.outbox), 1)

    def test_existing_password_account_and_staff(self):
        teacher = User.objects.create_user('aru@gmail.com', 'Qazaq-Til-2026', role=User.Role.TEACHER)
        r = self.google()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['user']['id'], teacher.id)
        self.assertEqual(r.data['redirect'], '/django-admin/')
        teacher.refresh_from_db()
        self.assertTrue(teacher.check_password('Qazaq-Til-2026'))  # пароль не трогаем

    def test_device_progress_moves_to_new_account(self):
        from . import services

        device = User.objects.create_user(services.device_email('dev-google'))
        User.objects.filter(pk=device.pk).update(points=120)
        r = self.google(HTTP_X_DEVICE_ID='dev-google')
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['user']['id'], device.id)
        self.assertEqual(r.data['user']['points'], 120)

    def test_rejections(self):
        self.assertEqual(self.google(error=ValueError('bad')).status_code, 400)
        r = self.google({'email': 'x@gmail.com', 'email_verified': False})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(email='x@gmail.com').exists())
        User.objects.create_user('off@gmail.com', is_active=False)
        self.assertEqual(self.google({'email': 'off@gmail.com', 'email_verified': True}).status_code, 403)
        self.assertEqual(self.api.post('/api/auth/google/', {}, format='json').status_code, 400)


class OpenApiTests(TestCase):
    def test_schema_and_swagger(self):
        r = self.client.get('/api/schema/', {'format': 'json'})
        self.assertEqual(r.status_code, 200)
        schema = r.json()
        login = schema['paths']['/api/auth/login/']['post']
        self.assertEqual(login['tags'], ['auth'])
        self.assertIn('401', login['responses'])
        self.assertNotIn('403', login['responses'])
        publish = schema['paths']['/api/panel/lessons/{id}/publish/']['post']  # drf-spectacular называет pk → id
        readiness = schema['components']['schemas']['Readiness']['properties']
        self.assertEqual(readiness['ok']['type'], 'boolean')
        self.assertIn('400', publish['responses'])
        self.assertEqual(self.client.get('/api/docs/').status_code, 200)


class PanelUsersTests(TestCase):
    """Разделы «Пользователи» и «Онлайн»: /api/panel/users/…, /api/panel/online/ — только admin."""

    def setUp(self):
        from datetime import timedelta

        from django.core.cache import cache
        from django.utils import timezone
        from rest_framework.authtoken.models import Token
        cache.clear()
        now = timezone.now()
        self.admin = User.objects.create_user('boss@b.kz', 'Qazaq-Til-2026', role=User.Role.ADMIN, display_name='Амина')
        self.teacher = User.objects.create_user('teach@b.kz', 'Qazaq-Til-2026', role=User.Role.TEACHER)
        self.student = User.objects.create_user('aigul@b.kz', 'Qazaq-Til-2026', display_name='Айгүл',
                                                region='almaty', last_seen_at=now - timedelta(minutes=2))
        self.old = User.objects.create_user('old@b.kz', 'Qazaq-Til-2026', last_seen_at=now - timedelta(minutes=30))
        self.guest = User.objects.create_user('dev1@' + User.DEVICE_EMAIL_DOMAIN, None, last_seen_at=now)
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.admin).key}')
        self.teacher_api = APIClient()
        self.teacher_api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.teacher).key}')

    def test_only_admin(self):
        for url in ['/api/panel/users/', f'/api/panel/users/{self.student.id}/', '/api/panel/online/']:
            self.assertEqual(self.teacher_api.get(url).status_code, 403, url)
            self.assertEqual(APIClient().get(url).status_code, 401, url)
        r = self.teacher_api.patch(f'/api/panel/users/{self.student.id}/role/', {'role': 'admin'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_list_search_and_role_filter(self):
        r = self.api.get('/api/panel/users/')
        self.assertEqual(r.status_code, 200)
        emails = [u['email'] for u in r.data['results']]
        self.assertNotIn(self.guest.email, emails)  # гости устройств — не аккаунты
        self.assertEqual(r.data['count'], 4)
        self.assertEqual(emails[0], 'aigul@b.kz')  # сначала те, кто заходил недавно
        aigul = next(u for u in r.data['results'] if u['id'] == self.student.id)
        self.assertTrue(aigul['online'])
        self.assertEqual(aigul['region_label'], 'Алматы')

        r = self.api.get('/api/panel/users/', {'q': 'айгүл'})
        self.assertEqual([u['id'] for u in r.data['results']], [self.student.id])
        r = self.api.get('/api/panel/users/', {'role': 'teacher'})
        self.assertEqual([u['id'] for u in r.data['results']], [self.teacher.id])
        self.assertEqual(self.api.get('/api/panel/users/', {'role': 'editor'}).status_code, 400)

    def test_card(self):
        r = self.api.get(f'/api/panel/users/{self.student.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['name'], 'Айгүл')
        self.assertTrue(r.data['has_password'])
        self.assertEqual(r.data['history'], [])
        self.assertEqual(self.api.get(f'/api/panel/users/{self.guest.id}/').status_code, 404)

    def test_change_role_writes_audit(self):
        from .models import AuditLog
        r = self.api.patch(f'/api/panel/users/{self.student.id}/role/', {'role': 'teacher'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['role'], 'teacher')
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, User.Role.TEACHER)
        log = AuditLog.objects.get(entity_type='users', entity_id=self.student.id)
        self.assertEqual(log.actor, self.admin)
        self.assertEqual((log.changes['old'], log.changes['new']), ('student', 'teacher'))
        self.assertEqual(r.data['history'][0]['what'], 'Айгүл: ученик → учитель')
        # Учитель сразу получает доступ к панели контента
        from rest_framework.authtoken.models import Token
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.student).key}')
        self.assertEqual(c.get('/api/panel/levels/').status_code, 200)

    def test_change_role_refusals(self):
        r = self.api.patch(f'/api/panel/users/{self.admin.id}/role/', {'role': 'student'}, format='json')
        self.assertEqual(r.status_code, 400)  # себя понизить нельзя
        r = self.api.patch(f'/api/panel/users/{self.student.id}/role/', {'role': 'editor'}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.api.patch(f'/api/panel/users/{self.guest.id}/role/', {'role': 'admin'}, format='json')
        self.assertEqual(r.status_code, 404)
        r = self.api.patch(f'/api/panel/users/{self.student.id}/role/', {'role': 'student'}, format='json')
        self.assertEqual(r.status_code, 200)  # та же роль — без записи в журнал
        from .models import AuditLog
        self.assertFalse(AuditLog.objects.filter(entity_type='users').exists())

    def test_online(self):
        r = self.api.get('/api/panel/online/')
        self.assertEqual(r.status_code, 200)
        ids = [u['id'] for u in r.data['users']]
        self.assertIn(self.student.id, ids)
        self.assertNotIn(self.old.id, ids)  # 30 минут назад — уже не онлайн
        self.assertEqual(r.data['anonymous'], 1)
        self.assertEqual(r.data['by_role']['student'], 1)
        self.assertEqual(r.data['count'], len(ids))


class LessonPathTests(TestCase):
    """Путь по урокам (learning/path.py): статусы уроков и прохождение шагов по порядку."""

    @classmethod
    def setUpTestData(cls):
        from .models import Lesson, LessonBlock, Level, Status
        pub = Status.PUBLISHED
        cls.level = Level.objects.create(code='T1', title_kz='Тест', title_ru='Тест', is_published=True)
        m1 = Module.objects.create(level=cls.level, number=1, title_kz='Бір', title_ru='Один', status=pub, sort_order=1)
        m2 = Module.objects.create(level=cls.level, number=2, title_kz='Екі', title_ru='Два', status=pub, sort_order=2)
        cls.l1 = Lesson.objects.create(module=m1, code='1.1', title_kz='Сәлем', status=pub, sort_order=1)
        cls.l2 = Lesson.objects.create(module=m1, code='1.2', title_kz='Отбасы', status=pub, sort_order=2)
        cls.draft = Lesson.objects.create(module=m1, code='1.3', title_kz='Черновик', sort_order=3)
        cls.l3 = Lesson.objects.create(module=m2, code='2.1', title_kz='Үй', status=pub, sort_order=1)
        T = LessonBlock.Type
        cls.b_words = LessonBlock.objects.create(lesson=cls.l1, block_type=T.WORDS, sort_order=1)
        cls.b_quiz = LessonBlock.objects.create(lesson=cls.l1, block_type=T.QUIZ, sort_order=2)
        LessonBlock.objects.create(lesson=cls.l1, block_type=T.TEXT, sort_order=3, is_enabled=False)  # выключен — не шаг
        cls.b_text2 = LessonBlock.objects.create(lesson=cls.l2, block_type=T.TEXT, sort_order=1)
        cls.b_draft = LessonBlock.objects.create(lesson=cls.draft, block_type=T.TEXT, sort_order=1)
        cls.b_l3 = LessonBlock.objects.create(lesson=cls.l3, block_type=T.GRAMMAR, sort_order=1)
        LessonWord.objects.create(lesson=cls.l1, word=DictionaryWord.objects.create(kz='сәлем', ru='привет'), status=pub)
        # не опубликовано — ученик не видит
        LessonWord.objects.create(lesson=cls.l1, word=DictionaryWord.objects.create(kz='черновик', ru='черновик'))

    def setUp(self):
        self.api = APIClient(HTTP_X_DEVICE_ID='path-test-device')

    def statuses(self, api=None):
        r = (api or self.api).get('/api/levels/t1/path/')
        self.assertEqual(r.status_code, 200)
        return {l['code']: l['status'] for m in r.data['modules'] for l in m['lessons']}, r.data

    def complete(self, lesson, block, api=None):
        return (api or self.api).post(f'/api/lessons/{lesson.id}/steps/{block.id}/complete/')

    def test_first_lesson_available_rest_locked(self):
        st, data = self.statuses()
        self.assertEqual(st, {'1.1': 'available', '1.2': 'locked', '2.1': 'locked'})  # черновика нет
        self.assertEqual(data['current_lesson_id'], self.l1.id)
        self.assertEqual(data['lessons_total'], 3)
        self.assertEqual([m['number'] for m in data['modules']], [1, 2])

    def test_lesson_detail(self):
        r = self.api.get(f'/api/lessons/{self.l1.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual([s['type'] for s in r.data['steps']], ['words', 'quiz'])
        self.assertEqual([s['status'] for s in r.data['steps']], ['current', 'locked'])
        self.assertEqual([w['kz'] for w in r.data['words']], ['сәлем'])
        self.assertEqual(r.data['next_lesson']['status'], 'locked')
        r = self.api.get(f'/api/lessons/{self.l2.id}/')
        self.assertEqual((r.status_code, r.data['status']), (403, 'locked'))
        self.assertEqual(self.api.get(f'/api/lessons/{self.draft.id}/').status_code, 404)

    def test_steps_in_order_unlock_next_lesson(self):
        r = self.complete(self.l1, self.b_quiz)  # тест раньше слов
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data['step_id'], self.b_words.id)
        self.assertEqual(self.complete(self.l2, self.b_text2).status_code, 400)  # урок закрыт
        self.assertEqual(self.complete(self.l1, self.b_text2).status_code, 404)  # шаг другого урока

        r = self.complete(self.l1, self.b_words)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['lesson']['status'], 'in_progress')
        self.assertFalse(r.data['lesson_completed'])
        self.assertEqual(self.statuses()[0]['1.1'], 'in_progress')

        r = self.complete(self.l1, self.b_quiz)
        self.assertTrue(r.data['lesson_completed'])
        self.assertEqual(r.data['next_lesson']['status'], 'available')
        st, data = self.statuses()
        self.assertEqual(st, {'1.1': 'completed', '1.2': 'available', '2.1': 'locked'})
        self.assertEqual(data['current_lesson_id'], self.l2.id)

        r = self.complete(self.l1, self.b_quiz)  # повторно — без изменений
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data['lesson_completed'])

        self.complete(self.l2, self.b_text2)
        self.assertEqual(self.statuses()[0]['2.1'], 'available')  # следующий модуль открывается тоже

    def test_teacher_sees_everything(self):
        from rest_framework.authtoken.models import Token
        teacher = User.objects.create_user('t@b.kz', 'Qazaq-Til-2026', role=User.Role.TEACHER)
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=teacher).key}')
        st, data = self.statuses(api)
        self.assertEqual(st, {'1.1': 'available', '1.2': 'available', '1.3': 'available', '2.1': 'available'})
        self.assertTrue(data['sees_everything'])
        r = api.get(f'/api/lessons/{self.draft.id}/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data['is_draft'])
        self.assertEqual(len(r.data['words']), 0)
        self.assertEqual(len(api.get(f'/api/lessons/{self.l1.id}/').data['words']), 2)  # и неопубликованное
        self.assertEqual(self.complete(self.l3, self.b_l3, api).status_code, 200)

    def test_started_lesson_stays_open_and_reset(self):
        from .models import UserStepProgress
        self.complete(self.l1, self.b_words)
        self.complete(self.l1, self.b_quiz)
        self.complete(self.l2, self.b_text2)
        # Учитель добавил новый шаг в первый урок — он снова «в процессе», но второй урок не закрывается
        from .models import LessonBlock
        LessonBlock.objects.create(lesson=self.l1, block_type=LessonBlock.Type.GRAMMAR, sort_order=4)
        st, _ = self.statuses()
        self.assertEqual((st['1.1'], st['1.2']), ('in_progress', 'completed'))

        self.assertEqual(self.api.post('/api/progress/reset/').status_code, 200)
        self.assertFalse(UserStepProgress.objects.exists())
        self.assertEqual(self.statuses()[0]['1.2'], 'locked')



class LeaderboardTests(TestCase):
    """GET /api/leaderboard/?region=&limit= → {top, me}."""

    def setUp(self):
        from rest_framework.authtoken.models import Token
        mk = lambda email, points, region='', **kw: User.objects.create_user(  # noqa: E731
            email, 'Qazaq-Til-2026', points=points, region=region, display_name=email.split('@')[0], **kw)
        self.a = mk('a@b.kz', 300, 'almaty')
        self.b = mk('b@b.kz', 200, 'astana')
        self.c = mk('c@b.kz', 200, 'almaty')  # те же баллы, что у b, но зарегистрирован позже
        self.d = mk('d@b.kz', 50, 'almaty')
        mk('t@b.kz', 999, 'almaty', role=User.Role.TEACHER)  # учителя в рейтинге нет
        mk('off@b.kz', 999, 'almaty', is_active=False)
        self.api = APIClient()
        self.api.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.create(user=self.d).key}')

    def test_top_and_my_place_outside_top(self):
        r = self.api.get('/api/leaderboard/', {'limit': 2})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([u['name'] for u in r.data['top']], ['a', 'b'])
        self.assertEqual(r.data['total'], 4)
        self.assertEqual(r.data['me'], {'place': 4, 'points': 50, 'name': 'd'})  # не в top, но место известно
        self.assertFalse(any(u['me'] for u in r.data['top']))

    def test_region_filter(self):
        r = self.api.get('/api/leaderboard/', {'region': 'almaty'})
        self.assertEqual([u['name'] for u in r.data['top']], ['a', 'c', 'd'])
        self.assertEqual(r.data['me'], {'place': 3, 'points': 50, 'name': 'd'})
        self.assertTrue(r.data['top'][2]['me'])
        self.assertEqual(r.data['top'][0]['region_label'], 'Алматы')
        r = self.api.get('/api/leaderboard/', {'region': 'astana'})
        self.assertEqual([u['name'] for u in r.data['top']], ['b'])
        self.assertIsNone(r.data['me'])  # ученик из другого региона

    def test_bad_params_and_anonymous(self):
        self.assertEqual(self.api.get('/api/leaderboard/', {'region': 'mars'}).status_code, 400)
        self.assertEqual(self.api.get('/api/leaderboard/', {'limit': 'x'}).status_code, 400)
        self.assertEqual(len(self.api.get('/api/leaderboard/', {'limit': 1000}).data['top']), 4)  # не больше 100
        r = APIClient().get('/api/leaderboard/')
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.data['me'])


@override_settings(LLM_API_KEY='freellmapi-test', LLM_BASE_URL='http://llm:3001/v1', LLM_MODEL='auto', LLM_TIMEOUT=60)
class LLMClientTests(TestCase):
    """learning/llm.py — HTTP-запрос подменяется (сеть в тестах не нужна)."""

    def post(self, status=200, json_body=None, error=None, **kwargs):
        from unittest import mock

        from . import llm

        resp = mock.Mock(status_code=status, text='err', headers={'X-Routed-Via': 'groq/llama'})
        resp.json.return_value = json_body if json_body is not None else {
            'choices': [{'message': {'role': 'assistant', 'content': 'Сәлем!'}}]}
        with mock.patch('learning.llm.requests.post', return_value=resp, side_effect=error) as post:
            result = llm.chat([{'role': 'user', 'content': 'hi'}], **kwargs)
        return result, post

    def test_chat(self):
        answer, post = self.post(model='auto:fast', max_tokens=50)
        self.assertEqual(answer, 'Сәлем!')
        args, kwargs = post.call_args
        self.assertEqual(args[0], 'http://llm:3001/v1/chat/completions')
        self.assertEqual(kwargs['headers'], {'Authorization': 'Bearer freellmapi-test'})
        self.assertEqual(kwargs['json']['model'], 'auto:fast')
        self.assertEqual(kwargs['json']['max_tokens'], 50)
        self.assertEqual(kwargs['timeout'], 60)

    def test_default_model(self):
        _, post = self.post()
        self.assertEqual(post.call_args.kwargs['json']['model'], 'auto')
        self.assertNotIn('max_tokens', post.call_args.kwargs['json'])

    def test_disabled(self):
        from . import llm

        with override_settings(LLM_API_KEY=''):
            self.assertFalse(llm.is_enabled())
            with self.assertRaises(llm.LLMUnavailable):
                llm.chat([{'role': 'user', 'content': 'hi'}])

    def test_errors(self):
        import requests

        from . import llm

        for kwargs in ({'status': 429}, {'json_body': {'error': 'x'}},
                       {'error': requests.ConnectionError('refused')}):
            with self.subTest(**{k: str(v) for k, v in kwargs.items()}), self.assertRaises(llm.LLMError):
                self.post(**kwargs)


@override_settings(AI_INTERNAL_KEY='internal-secret', AI_QUEUE='ai')
class AiAnswerTests(TestCase):
    """learning/ai.py — очередь Celery подменяется (Redis в тестах не нужен)."""

    def setUp(self):
        self.api = APIClient()
        self.dev = {'HTTP_X_DEVICE_ID': 'ai-device'}

    def submit(self, data, fmt='json', error=None):
        from unittest import mock

        app = mock.Mock()
        app.send_task.side_effect = error
        with mock.patch('learning.ai.celery_app', return_value=app), self.captureOnCommitCallbacks(execute=True):
            r = self.api.post('/api/ai/answers/', data, format=fmt, **self.dev)
        return r, app.send_task

    def result(self, pk, body, key='internal-secret'):
        headers = {'HTTP_X_INTERNAL_KEY': key} if key is not None else {}
        return self.api.post(f'/api/internal/ai-results/{pk}/', body, format='json', **headers)

    def test_text_answer_goes_to_queue(self):
        r, send = self.submit({'expected_text': 'Сәлем', 'text': 'сәлем'})
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()['status'], 'pending')
        self.assertEqual(r.json()['kind'], 'text')
        args, kwargs = send.call_args
        self.assertEqual(args, ('ai.process_answer',))
        self.assertEqual(kwargs['queue'], 'ai')
        self.assertEqual(kwargs['task_id'], r.json()['id'])
        self.assertEqual(kwargs['kwargs'], {'answer_id': r.json()['id'], 'kind': 'text', 'expected_text': 'Сәлем',
                                            'text': 'сәлем', 'audio_b64': None})

    def test_audio_answer_sent_as_base64(self):
        import base64

        from django.core.files.uploadedfile import SimpleUploadedFile

        audio = SimpleUploadedFile('a.webm', b'RIFF-fake-audio', content_type='audio/webm')
        r, send = self.submit({'expected_text': 'Сәлем', 'audio': audio}, fmt='multipart')
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()['kind'], 'speech')
        self.assertEqual(base64.b64decode(send.call_args.kwargs['kwargs']['audio_b64']), b'RIFF-fake-audio')

    def test_validation(self):
        r, send = self.submit({'expected_text': 'Сәлем'})
        self.assertEqual(r.status_code, 400)
        send.assert_not_called()

    def test_broker_down_marks_error(self):
        r, _ = self.submit({'expected_text': 'Сәлем', 'text': 'x'}, error=ConnectionError('redis down'))
        self.assertEqual(r.status_code, 202)
        d = self.api.get(f'/api/ai/answers/{r.json()["id"]}/', **self.dev).json()
        self.assertEqual(d['status'], 'failed')
        self.assertIn('недоступен', d['error'])  # ученику — понятный текст, причина — в result
        self.assertEqual(d['result'], {'error_code': 'queue_unavailable', 'error_detail': 'redis down'})

    def test_legacy_error_status_saved_as_failed(self):
        pk = self.submit({'expected_text': 'Сәлем', 'text': 'сәлем'})[0].json()['id']
        self.assertEqual(self.result(pk, {'status': 'error', 'error': 'x'}).status_code, 200)
        from learning.models import AiAnswer
        self.assertEqual(AiAnswer.objects.get(pk=pk).status, 'failed')

    def test_result_flow_and_owner_only(self):
        pk = self.submit({'expected_text': 'Сәлем', 'text': 'сәлем'})[0].json()['id']

        self.assertEqual(self.result(pk, {'status': 'done'}, key=None).status_code, 403)
        self.assertEqual(self.result(pk, {'status': 'done'}, key='wrong').status_code, 403)
        with override_settings(AI_INTERNAL_KEY=''):
            self.assertEqual(self.result(pk, {'status': 'done'}, key='').status_code, 403)
        self.assertEqual(self.result(pk, {'status': 'maybe'}).status_code, 400)

        r = self.result(pk, {'status': 'done', 'transcript': 'сәлем', 'score': 1.0, 'result': {'wer': 0.0}})
        self.assertEqual(r.status_code, 200, r.content)
        # повторная доставка ничего не меняет
        self.result(pk, {'status': 'failed', 'error': 'late duplicate'})

        d = self.api.get(f'/api/ai/answers/{pk}/', **self.dev).json()
        self.assertEqual((d['status'], d['transcript'], d['score'], d['result']), ('done', 'сәлем', 1.0, {'wer': 0.0}))
        self.assertIsNotNone(d['completed_at'])
        self.assertEqual(self.api.get(f'/api/ai/answers/{pk}/', HTTP_X_DEVICE_ID='other').status_code, 404)
        self.assertEqual(self.result('00000000-0000-0000-0000-000000000000', {'status': 'done'}).status_code, 404)


class SrsTests(TestCase):
    """SM-2 (learning/srs.py)."""

    def test_schedule(self):
        from datetime import datetime, timedelta
        from django.utils import timezone
        from . import srs
        now = timezone.make_aware(datetime(2026, 12, 13, 15, 0))
        p = UserWordProgress(ease=2.5)

        self.assertTrue(srs.schedule(p, 'learned', now))
        self.assertEqual((p.repetitions, p.interval_days, p.ease), (1, 1, 2.5))
        self.assertEqual(timezone.localtime(p.due_at).isoformat()[:19], '2026-12-14T00:00:00')

        # повтор в той же сессии, срок не пришёл — расписание не двигается
        self.assertFalse(srs.schedule(p, 'learned', now + timedelta(hours=1)))
        self.assertEqual(p.interval_days, 1)

        self.assertTrue(srs.schedule(p, 'learned', now + timedelta(days=1)))
        self.assertEqual((p.repetitions, p.interval_days), (2, 6))
        self.assertTrue(srs.schedule(p, 'learned', now + timedelta(days=7)))
        self.assertEqual((p.repetitions, p.interval_days), (3, 15))

        p.last_result = 'learned'
        self.assertTrue(srs.schedule(p, 'again', now + timedelta(days=8)))  # забыл раньше срока — сброс
        self.assertEqual((p.repetitions, p.interval_days, p.ease), (0, 1, 2.18))
        p.last_result = 'again'
        self.assertFalse(srs.schedule(p, 'again', now + timedelta(days=8, hours=1)))  # второе «ещё раз» подряд
        self.assertEqual(p.ease, 2.18)

        for _ in range(10):
            p.due_at = None
            srs.schedule(p, 'again', now)
        self.assertEqual(p.ease, 1.3)


class DictionaryTests(TestCase):
    """Общий словарь (dictionary_words + lesson_words) и колода «Повторение» по due_at."""

    @classmethod
    def setUpTestData(cls):
        from .models import Lesson, Level, Status
        pub = Status.PUBLISHED
        level = Level.objects.create(code='D1', title_kz='Тест', title_ru='Тест', is_published=True)
        cls.m1 = Module.objects.create(level=level, number=1, title_kz='Бір', title_ru='Один', status=pub, sort_order=1)
        cls.m2 = Module.objects.create(level=level, number=2, title_kz='Екі', title_ru='Два', status=pub, sort_order=2)
        cls.l1 = Lesson.objects.create(module=cls.m1, code='1.1', title_kz='А', status=pub, sort_order=1)
        cls.l2 = Lesson.objects.create(module=cls.m2, code='2.1', title_kz='Б', status=pub, sort_order=1)
        cls.hidden = Lesson.objects.create(module=cls.m2, code='2.2', title_kz='В', sort_order=2)
        cls.admin = User.objects.create_superuser('t@example.com', 'pass-12345')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.student = APIClient(HTTP_X_DEVICE_ID='dict-device')

    def add(self, lesson, kz, ru):
        r = self.api.post(f'/api/panel/lessons/{lesson.id}/words/', {'kz': kz, 'ru': ru}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_same_word_in_two_lessons_is_one_dictionary_word(self):
        a = self.add(self.l1, 'Сәлем', 'привет')
        b = self.add(self.l2, ' сәлем ', 'Привет!')
        self.assertNotEqual(a['id'], b['id'])
        self.assertEqual(a['word_id'], b['word_id'])
        self.assertEqual(DictionaryWord.objects.count(), 1)
        self.assertEqual(self.api.get(f'/api/panel/lessons/{self.l1.id}/words/').json()['words'][0]['used_in'], 2)
        # дважды в один урок нельзя
        r = self.api.post(f'/api/panel/lessons/{self.l1.id}/words/', {'kz': 'сәлем', 'ru': 'привет'}, format='json')
        self.assertEqual(r.status_code, 400)

        # ученик учит слово один раз: прогресс общий для обеих тем
        ids = {m.id: [w['id'] for w in self.student.get(f'/api/modules/{m.id}/').json()['words']] for m in (self.m1, self.m2)}
        self.assertEqual(ids[self.m1.id], ids[self.m2.id])
        self.student.post('/api/cards/answer/', {'word_id': a['word_id'], 'result': 'learned'}, format='json')
        self.assertEqual(UserWordProgress.objects.get().word_id, a['word_id'])

        # правка карточки меняет слово в словаре — значит, в обоих уроках
        self.api.patch(f"/api/panel/words/{b['id']}/", {'ru': 'здравствуй'}, format='json')
        self.assertEqual(DictionaryWord.objects.get().ru, 'здравствуй')
        # удаление карточки урока слово из словаря не удаляет
        self.api.delete(f"/api/panel/words/{a['id']}/")
        self.assertEqual((DictionaryWord.objects.count(), LessonWord.objects.count()), (1, 1))

    def test_edit_onto_existing_word_relinks(self):
        a = self.add(self.l1, 'үй', 'дом')
        b = self.add(self.l2, 'үй', 'дом')
        c = self.add(self.l2, 'бала', 'ребёнок')
        r = self.api.patch(f"/api/panel/words/{c['id']}/", {'kz': 'үй', 'ru': 'дом'}, format='json')
        self.assertEqual(r.status_code, 400)  # такое слово в уроке уже есть
        self.api.delete(f"/api/panel/words/{b['id']}/")
        r = self.api.patch(f"/api/panel/words/{c['id']}/", {'kz': 'үй', 'ru': 'дом'}, format='json').json()
        self.assertEqual(r['word_id'], a['word_id'])

    def test_review_deck_by_due_at(self):
        from datetime import timedelta
        from django.utils import timezone
        words = [self.add(self.l1, f'сөз{i}', f'слово{i}')['word_id'] for i in range(3)]
        hidden = DictionaryWord.objects.create(kz='жасырын', ru='скрытое')
        LessonWord.objects.create(lesson=self.hidden, word=hidden, status='published')  # урок — черновик
        self.student.get('/api/progress/')
        user = User.objects.get(email__endswith=User.DEVICE_EMAIL_DOMAIN)
        now = timezone.now()
        for wid, days in zip(words, (-3, -1, 2)):
            UserWordProgress.objects.create(user=user, word_id=wid, due_at=now + timedelta(days=days), interval_days=1)
        UserWordProgress.objects.create(user=user, word=hidden, due_at=now - timedelta(days=5))

        deck = self.student.get('/api/cards/review/').json()
        self.assertEqual([c['id'] for c in deck], words[:2])  # самое просроченное первым, будущее и скрытое — нет
        self.assertEqual(deck[0]['module_id'], self.m1.id)
        s = self.student.get('/api/cards/review/summary/').json()
        self.assertEqual((s['due'], s['next_count'], s['total']), (2, 1, 3))

        r = self.student.post('/api/cards/answer/', {'word_id': words[0], 'result': 'learned'}, format='json').json()
        self.assertEqual(r['interval_days'], 1)
        self.assertEqual(len(self.student.get('/api/cards/review/').json()), 1)

    def test_load_content_keeps_dictionary_ids(self):
        call_command('load_content', verbosity=0)
        before = dict(LessonWord.objects.values_list('id', 'word_id'))
        call_command('load_content', verbosity=0)
        self.assertEqual(dict(LessonWord.objects.values_list('id', 'word_id')), before)


class WordsMigrationTests(TransactionTestCase):
    """0007–0009: words → dictionary_words + lesson_words, прогресс и ответы — на словарь."""

    def test_forward(self):
        from django.db.migrations.executor import MigrationExecutor
        executor = MigrationExecutor(connection)
        old = [('learning', '0006_ai_answer_failed')]
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        Level, Module_, Lesson = (apps.get_model('learning', n) for n in ('Level', 'Module', 'Lesson'))
        Word, Progress = apps.get_model('learning', 'Word'), apps.get_model('learning', 'UserWordProgress')
        User_, CardSession_, CardAnswer_ = (apps.get_model('learning', n) for n in ('User', 'CardSession', 'CardAnswer'))
        level = Level.objects.create(code='M1', title_kz='т', title_ru='т')
        module = Module_.objects.create(level=level, number=1, title_kz='т', title_ru='т')
        l1 = Lesson.objects.create(module=module, code='1.1', title_kz='а')
        l2 = Lesson.objects.create(module=module, code='1.2', title_kz='б')
        w1 = Word.objects.create(lesson=l1, kz='Сәлем', ru='привет', status='published', transcription='')
        w2 = Word.objects.create(lesson=l2, kz='сәлем ', ru='Привет', status='published', transcription='[sæˈlem]')
        w3 = Word.objects.create(lesson=l2, kz='үй', ru='дом', status='draft', sort_order=1)
        user = User_.objects.create(email='m@example.com', password='!')
        Progress.objects.create(user=user, word=w1, learned_count=2, again_count=1, last_result='learned')
        Progress.objects.create(user=user, word=w2, again_count=2, last_result='again')
        session = CardSession_.objects.create(user=user)
        CardAnswer_.objects.create(session=session, word=w2, result='again')

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(latest)

        d = DictionaryWord.objects.get(kz='Сәлем')
        self.assertEqual((d.id, d.transcription), (w1.id, '[sæˈlem]'))
        self.assertEqual(DictionaryWord.objects.count(), 2)
        self.assertEqual(sorted(LessonWord.objects.values_list('id', 'word_id', 'status')),
                         [(w1.id, d.id, 'published'), (w2.id, d.id, 'published'), (w3.id, w3.id, 'draft')])
        p = UserWordProgress.objects.get()
        self.assertEqual((p.word_id, p.learned_count, p.again_count, p.interval_days, p.ease), (d.id, 2, 3, 1, 1.9))
        self.assertIsNotNone(p.due_at)
        self.assertEqual(CardAnswer.objects.get().word_id, d.id)
        # счётчик id сдвинут: новое слово создаётся без конфликта
        self.assertGreater(DictionaryWord.objects.create(kz='жаңа', ru='новый').id, w3.id)


class E2eCleanupTests(TestCase):
    def test_deletes_only_e2e_students(self):
        User.objects.create_user('pw-1@e2e.test', 'pass-12345')
        User.objects.create_user('kid@b.kz', 'pass-12345')
        User.objects.create_superuser('boss@e2e.test', 'pass-12345')  # сотрудников не трогаем
        call_command('delete_e2e_users', verbosity=0)
        self.assertEqual(sorted(User.objects.values_list('email', flat=True)), ['boss@e2e.test', 'kid@b.kz'])
