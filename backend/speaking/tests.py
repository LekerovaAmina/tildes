"""Приложение speaking: сценарии (учитель), согласие, звонок, ответы, разбор (ученик), удаление аудио.

Очередь Celery подменяется (Redis не нужен), файлы пишутся во временную папку.
"""
import io
import os
import shutil
import tempfile
import wave
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from learning.models import AiAnswer, AuditLog, Lesson, Status, User

from .models import CallAnswer, CallSession, Character, ScenarioStep, SpeakingScenario, VoiceConsent

MEDIA = tempfile.mkdtemp(prefix='tildes-speaking-tests-')


def wav(seconds=1.0, sr=16000):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b'\x00\x00' * int(sr * seconds))
    return SimpleUploadedFile('answer.wav', buf.getvalue(), content_type='audio/wav')


@override_settings(MEDIA_ROOT=MEDIA, AI_INTERNAL_KEY='internal-secret', VOICE_CONSENT_VERSION='v1')
class SpeakingTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command('load_content', verbosity=0)
        cls.teacher = User.objects.create_superuser('teacher@b.kz', 'Qazaq-Til-2026')
        cls.student = User.objects.create_user('kid@b.kz', 'Qazaq-Til-2026')
        cls.lesson = Lesson.objects.filter(status=Status.PUBLISHED).order_by('id').first()
        cls.character = Character.objects.create(name='Әсем', description='подруга из Алматы')

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.send = mock.Mock()
        patcher = mock.patch('learning.ai.celery_app', return_value=mock.Mock(send_task=self.send))
        patcher.start()
        self.addCleanup(patcher.stop)

    def client_for(self, user):
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION=f'Token {Token.objects.get_or_create(user=user)[0].key}')
        return c

    def make_scenario(self, status=Status.PUBLISHED):
        sc = SpeakingScenario.objects.create(lesson=self.lesson, character=self.character, title='Танысу',
                                             status=status)
        ScenarioStep.objects.create(scenario=sc, sort_order=0, step_type='read_aloud',
                                    text_kz='Менің атым Айгүл.', text_ru='Меня зовут Айгүл.')
        ScenarioStep.objects.create(scenario=sc, sort_order=1, step_type='question',
                                    text_kz='Сіз қайдан келдіңіз?', text_ru='Откуда вы?', max_seconds=30)
        return sc


class TeacherScenarioTests(SpeakingTestCase):
    def url(self, pk=None):
        return f'/api/panel/lessons/{pk or self.lesson.pk}/scenario/'

    def test_only_teachers(self):
        self.assertEqual(APIClient().get(self.url()).status_code, 401)
        self.assertEqual(self.client_for(self.student).get(self.url()).status_code, 403)

    def test_example_answers_only_for_questions(self):
        api = self.client_for(self.teacher)
        d = api.put(self.url(), {'steps': [
            {'type': 'question', 'text_kz': 'Қалайсыз?', 'example_answers': [' Жақсымын. ', '', 'Рахмет, жақсы.']},
            {'type': 'read_aloud', 'text_kz': 'Сәлем!', 'example_answers': ['лишнее']},
        ]}, format='json').json()
        self.assertEqual([s['example_answers'] for s in d['steps']], [['Жақсымын.', 'Рахмет, жақсы.'], []])
        r = api.put(self.url(), {'steps': [{'type': 'question', 'text_kz': 'А?', 'example_answers': ['x'] * 6}]}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_readiness_call_item(self):
        api = self.client_for(self.teacher)
        call = lambda: next(i for i in api.get(f'/api/panel/lessons/{self.lesson.pk}/').json()['readiness']['items']  # noqa: E731
                            if i['key'] == 'call')
        self.assertFalse(call()['ok'])
        self.make_scenario(status=Status.DRAFT)
        self.assertEqual((call()['ok'], call()['label']), (False, 'Звонок: сценарий в черновике'))
        SpeakingScenario.objects.filter(lesson=self.lesson).update(status=Status.PUBLISHED)
        self.assertEqual((call()['ok'], call()['label']), (True, 'Звонок: 2 реплики у персонажа'))

    def test_list_and_lesson_head(self):
        api = self.client_for(self.teacher)
        self.assertEqual(api.get('/api/panel/scenarios/').json(), [])
        head = api.get(self.url()).json()['lesson']
        self.assertEqual(head['id'], self.lesson.pk)
        self.assertIn('level_code', head)
        api.put(self.url(), {'character_id': self.character.pk, 'steps': [{'type': 'question', 'text_kz': 'Қалайсыз?'}]}, format='json')
        [row] = api.get('/api/panel/scenarios/').json()
        self.assertEqual((row['lesson_id'], row['steps'], row['status'], row['character']), (self.lesson.pk, 1, 'draft', 'Әсем'))
        self.assertEqual(self.client_for(self.student).get('/api/panel/scenarios/').status_code, 403)

    def test_create_update_and_remove_steps(self):
        api = self.client_for(self.teacher)
        d = api.get(self.url()).json()
        self.assertFalse(d['exists'])
        self.assertEqual(d['characters'][0]['name'], 'Әсем')

        r = api.put(self.url(), {'title': '', 'character_id': self.character.pk, 'status': 'draft', 'steps': [
            {'type': 'read_aloud', 'text_kz': 'Сәлем!', 'text_ru': 'Привет!'},
            {'type': 'question', 'text_kz': 'Қалайсыз?', 'max_seconds': 20},
        ]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertTrue(d['exists'])
        self.assertEqual(d['title'], self.lesson.title_kz)  # пустое название — по уроку
        self.assertEqual([s['type'] for s in d['steps']], ['read_aloud', 'question'])
        self.assertEqual(ScenarioStep.objects.get(pk=d['steps'][0]['id']).reference, 'Сәлем!')
        first, second = d['steps']

        # изменить второй шаг и поставить первым, первый удалить, добавить новый; опубликовать
        r = api.put(self.url(), {'status': 'published', 'character_id': None, 'steps': [
            {'id': second['id'], 'type': 'question', 'text_kz': 'Қалайсыз, досым?', 'max_seconds': 25},
            {'type': 'read_aloud', 'text_kz': 'Рахмет.', 'expected_text': 'Рахмет'},
        ]}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual(d['status'], 'published')
        self.assertIsNone(d['character_id'])
        self.assertEqual(d['steps'][0]['id'], second['id'])
        self.assertEqual(d['steps'][0]['text_kz'], 'Қалайсыз, досым?')
        self.assertFalse(ScenarioStep.objects.filter(pk=first['id']).exists())
        self.assertEqual(AuditLog.objects.filter(entity_type='speaking_scenarios').count(), 2)
        self.assertTrue(AuditLog.objects.filter(entity_type='speaking_scenarios', action='publish').exists())

    def test_validation(self):
        api = self.client_for(self.teacher)
        bad = [
            {'status': 'published', 'steps': []},
            {'steps': [{'type': 'song', 'text_kz': 'x'}]},
            {'steps': [{'type': 'question', 'text_kz': 'x', 'max_seconds': 90}]},
            {'character_id': 9999, 'steps': []},
            {'steps': [{'id': 9999, 'type': 'question', 'text_kz': 'x'}]},
        ]
        for body in bad:
            with self.subTest(body=body):
                self.assertEqual(api.put(self.url(), body, format='json').status_code, 400)
        self.assertEqual(api.get(self.url(999999)).status_code, 404)


class LoadScenariosTests(SpeakingTestCase):
    def test_load_skip_and_force(self):
        out = io.StringIO()
        call_command('load_scenarios', stdout=out)
        self.assertIn('создано 10', out.getvalue())
        first = SpeakingScenario.objects.get(lesson__module__level__code='B2', lesson__code='1.1')
        self.assertEqual((first.status, first.character.name, first.steps.count()), (Status.PUBLISHED, 'Әсем', 5))
        question = first.steps.get(sort_order=1)
        self.assertEqual(question.step_type, 'question')
        self.assertEqual(len(question.example_answers), 2)
        self.assertEqual(first.steps.get(sort_order=0).example_answers, [])

        first.steps.filter(sort_order=4).delete()  # правка учителя
        call_command('load_scenarios', stdout=out)
        self.assertIn('уже были 10', out.getvalue())
        self.assertEqual(first.steps.count(), 4)
        call_command('load_scenarios', '--force', stdout=out)
        self.assertIn('перезаписано 10', out.getvalue())
        self.assertEqual(first.steps.count(), 5)

    def test_examples_in_report_turn(self):
        from speaking.services import turn_for
        sc = self.make_scenario()
        q = sc.steps.get(step_type='question')
        q.example_answers = ['Жақсымын.']
        q.save()
        self.assertEqual(turn_for(q, None)['examples'], ['Жақсымын.'])
        self.assertEqual(turn_for(sc.steps.get(sort_order=0), None)['examples'], [])


class StudentCallTests(SpeakingTestCase):
    def setUp(self):
        super().setUp()
        self.scenario = self.make_scenario()
        self.read, self.question = self.scenario.steps.all()
        self.api = APIClient()
        self.dev = {'HTTP_X_DEVICE_ID': 'call-device'}

    def consent(self):
        return self.api.post('/api/speaking/consent/', **self.dev)

    def start(self):
        self.consent()
        r = self.api.post('/api/calls/', {'lesson_id': self.lesson.pk}, format='json', **self.dev)
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def upload(self, call_id, step, audio=None, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return self.api.post(f'/api/calls/{call_id}/answers/',
                                 {'step_id': step.pk, 'audio': audio or wav(), **extra}, format='multipart', **self.dev)

    def ai_result(self, call_answer, transcript, score, result=None):
        r = self.api.post(f'/api/internal/ai-results/{call_answer.ai_answer_id}/',
                          {'status': 'done', 'transcript': transcript, 'score': score, 'result': result or {}},
                          format='json',
                          HTTP_X_INTERNAL_KEY='internal-secret')
        self.assertEqual(r.status_code, 200, r.content)

    def test_panel_ai_queue(self):  # панель: сводка ИИ-проверки и последние звонки
        call = self.start()
        self.upload(call['id'], self.read)
        self.upload(call['id'], self.question)
        self.api.post(f'/api/calls/{call["id"]}/finish/', **self.dev)
        first, second = CallAnswer.objects.order_by('created_at')
        self.ai_result(first, 'менің атым айгүл', 1.0)
        self.api.post(f'/api/internal/ai-results/{second.ai_answer_id}/',
                      {'status': 'failed', 'error': 'В записи не слышно речи.'}, format='json',
                      HTTP_X_INTERNAL_KEY='internal-secret')
        self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev)

        self.assertIn(self.api.get('/api/panel/ai/', **self.dev).status_code, (401, 403))  # ученику нельзя
        teacher = User.objects.create_user('t@example.test', 'x', role='teacher')
        self.api.force_authenticate(teacher)
        d = self.api.get('/api/panel/ai/').json()
        self.assertEqual((d['pending'], d['done_today'], d['failed_today'], d['stuck']), (0, 1, 1, 0))
        self.assertEqual(d['avg_score_today'], 50)
        row = d['calls'][0]
        self.assertEqual((row['report_status'], row['answers'], row['total'], row['failed']), ('ready', 2, 2, 1))
        self.assertEqual(row['error'], 'В записи не слышно речи.')
        self.assertEqual(row['score'], 50)

        CallAnswer.objects.filter(pk=first.pk).update(ai_answer=None)  # остался только непроверенный ответ
        AiAnswer.objects.filter(pk=first.ai_answer_id).update(status=AiAnswer.State.FAILED)
        d = self.api.get('/api/panel/ai/').json()
        self.assertIsNone(d['avg_score_today'])  # оценки нет — не 0

    def test_scenario_for_student(self):
        d = self.api.get(f'/api/lessons/{self.lesson.pk}/scenario/', **self.dev).json()
        self.assertEqual(d['character']['name'], 'Әсем')
        self.assertEqual([s['type'] for s in d['steps']], ['read_aloud', 'question'])
        self.assertNotIn('expected_text', d['steps'][0])
        self.scenario.status = Status.DRAFT
        self.scenario.save()
        self.assertEqual(self.api.get(f'/api/lessons/{self.lesson.pk}/scenario/', **self.dev).status_code, 404)

    def test_consent_required(self):
        self.assertFalse(self.api.get('/api/speaking/consent/', **self.dev).json()['accepted'])
        r = self.api.post('/api/calls/', {'lesson_id': self.lesson.pk}, format='json', **self.dev)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'consent_required')
        d = self.consent().json()
        self.assertTrue(d['accepted'])
        self.assertEqual(d['version'], 'v1')
        self.consent()  # повторное согласие не плодит строк
        self.assertEqual(VoiceConsent.objects.count(), 1)

    def test_full_call(self):
        call = self.start()
        self.assertEqual(call['status'], 'active')
        self.assertEqual(len(call['scenario']['steps']), 2)

        r = self.upload(call['id'], self.read, wav(2.5))
        self.assertEqual(r.status_code, 202, r.content)
        self.assertEqual(r.json()['duration_s'], 2.5)
        kwargs = self.send.call_args.kwargs['kwargs']
        self.assertEqual(kwargs['expected_text'], 'Менің атым Айгүл.')
        self.assertEqual(kwargs['max_audio_s'], 60)
        self.assertEqual(kwargs['kind'], 'speech')
        self.assertEqual(kwargs['task'], 'read_aloud')  # воркер сравнит с эталоном по словам и буквам

        # webm: длительность от браузера
        webm = SimpleUploadedFile('a.webm', b'\x1aE\xdf\xa3 fake webm', content_type='audio/webm')
        self.assertEqual(self.upload(call['id'], self.question, webm, duration_s=4.2).status_code, 202)
        self.assertEqual(self.send.call_args.kwargs['kwargs']['max_audio_s'], 30)
        self.assertEqual(self.send.call_args.kwargs['kwargs']['task'], 'question')
        self.assertEqual(self.send.call_args.kwargs['kwargs']['prompt'], self.question.text_kz)  # для проверки LLM

        self.assertEqual(self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev).status_code, 409)
        r = self.api.post(f'/api/calls/{call["id"]}/finish/', **self.dev)
        self.assertEqual(r.json()['status'], 'pending')
        self.assertEqual(self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev).status_code, 202)

        a_read, a_question = CallAnswer.objects.order_by('created_at')
        hint = lambda code, kind='fix', text='': {'code': code, 'kind': kind, 'text': text or code}  # noqa: E731
        self.ai_result(a_read, 'менің атым айгүл', 0.9, {
            'hints': [hint('letter:ң', text='«ң» — носовой звук'), hint('long_pause'), hint('all_words', 'good')],
            'letters': {'ң': {'total': 1, 'ok': 0}, 'ү': {'total': 1, 'ok': 1}},
            'letter_errors': [{'letter': 'ң', 'got': 'н', 'word': 'менің', 'said': 'менин'}],
            'words': [{'op': 'sub', 'ref': 'менің', 'hyp': 'менин'}],
            'pace': {'wpm': 80, 'pauses': 1, 'longest_pause_s': 1.7, 'speech_s': 2.0, 'tempo': 'normal'},
            'wer': 0.33})
        self.ai_result(a_question, 'мен алматыдан келдім', None, {
            'review': {'grammar': 70, 'vocabulary': 90, 'corrected': 'Мен Алматыданмын.', 'comment': 'Жақсы',
                       'errors': [{'wrong': 'алматыдан келдім', 'right': 'Алматыданмын', 'why': 'Так короче.'}]},
            'hints': [hint('long_pause', text='вторая формулировка'), hint('full_answer', 'good'), hint('tip_listen', 'tip')],
            'pace': {'wpm': 100, 'pauses': 2, 'longest_pause_s': 0.8, 'speech_s': 3.0, 'tempo': 'normal'}})
        r = self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev)
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((d['status'], d['answered'], d['total']), ('ready', 2, 2))
        self.assertEqual([t['score'] for t in d['turns']], [90, 100])  # вопрос: осмысленный ответ засчитан
        self.assertEqual(d['score'], 95)
        self.assertEqual(d['turns'][0]['transcript'], 'менің атым айгүл')
        self.assertEqual(d['turns'][0]['letter_errors'][0]['got'], 'н')
        self.assertNotIn('wer', d['turns'][0])  # в разбор идёт только нужное ученику
        # на весь звонок: сначала что исправить (пауза встретилась дважды — выше), потом что получилось
        self.assertEqual([(t['code'], t['count']) for t in d['tips']], [('long_pause', 2), ('letter:ң', 1), ('all_words', 1)])
        self.assertEqual(d['tips'][0]['text'], 'long_pause')
        self.assertEqual(d['tips'][2]['text'], 'all_words')
        self.assertEqual(list(d['sounds']), ['ң', 'ү'])
        self.assertEqual(d['pace'], {'wpm': 90, 'pauses': 3, 'longest_pause_s': 1.7, 'speech_s': 5.0})
        self.assertEqual(d['tips'][1]['title'], 'Звук «ң»')
        # произношение: ң 0/1, ү 1/1; беглость: (100−8−15 + 100−16) / 2; ответ из 3 слов — половина от 6
        self.assertEqual([(k['key'], k['value']) for k in d['skills']],
                         [('vocabulary', 90), ('grammar', 70), ('pronunciation', 50), ('reading', 90),
                          ('fluency', 80), ('answers', 50)])
        self.assertEqual(d['turns'][1]['review']['corrected'], 'Мен Алматыданмын.')
        self.assertNotIn('review', d['turns'][0])
        self.assertEqual(d['character']['name'], 'Әсем')

        # после завершения ответы не принимаются; в списке звонков — оценка
        self.assertEqual(self.upload(call['id'], self.read).status_code, 409)
        self.assertEqual(self.api.get('/api/calls/', **self.dev).json()[0]['score'], 95)

    def test_missed_step_and_ai_error(self):
        call = self.start()
        self.upload(call['id'], self.read)
        self.api.post(f'/api/calls/{call["id"]}/finish/', **self.dev)
        ai = CallAnswer.objects.get().ai_answer
        self.api.post(f'/api/internal/ai-results/{ai.pk}/', {
            'status': 'failed', 'error': 'В записи не слышно речи.', 'result': {'error_code': 'no_speech'}},
            format='json', HTTP_X_INTERNAL_KEY='internal-secret')
        d = self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev).json()
        self.assertEqual([t['status'] for t in d['turns']], ['failed', 'missed'])
        self.assertEqual(d['turns'][0]['error'], 'В записи не слышно речи.')
        self.assertEqual((d['tips'], d['sounds'], d['pace'].get('wpm')), ([], {}, None))
        self.assertEqual([k['key'] for k in d['skills']], ['answers'])  # непроверенный ответ в навыки не идёт
        self.assertEqual((d['status'], d['score'], d['answered']), ('ready', 0, 1))

    def test_upload_validation(self):
        call = self.start()
        too_long = self.upload(call['id'], self.read, wav(61))
        self.assertEqual(too_long.status_code, 400)
        no_duration = self.upload(call['id'], self.read, SimpleUploadedFile('a.ogg', b'OggS...', content_type='audio/ogg'))
        self.assertEqual(no_duration.status_code, 400)
        over_step_limit = self.upload(call['id'], self.question, SimpleUploadedFile('a.ogg', b'OggS', 'audio/ogg'),
                                      duration_s=40)  # у вопроса предел 30 с
        self.assertEqual(over_step_limit.status_code, 400)
        other = self.make_other_step()
        self.assertEqual(self.upload(call['id'], other).status_code, 400)
        self.assertFalse(CallAnswer.objects.exists())
        self.assertEqual(self.api.get(f'/api/calls/{call["id"]}/', HTTP_X_DEVICE_ID='other').status_code, 404)

    def make_other_step(self):
        lesson = Lesson.objects.exclude(pk=self.lesson.pk).first()
        sc = SpeakingScenario.objects.create(lesson=lesson, status=Status.PUBLISHED)
        return ScenarioStep.objects.create(scenario=sc, step_type='read_aloud', text_kz='Басқа.')

    def test_rerecord_replaces_answer(self):
        call = self.start()
        self.upload(call['id'], self.read)
        old = CallAnswer.objects.get()
        old_path = old.audio.path
        self.upload(call['id'], self.read, wav(3))
        answer = CallAnswer.objects.get()
        self.assertNotEqual(answer.pk, old.pk)
        self.assertEqual(float(answer.duration_sec), 3.0)
        self.assertFalse(os.path.exists(old_path))
        self.assertEqual(AiAnswer.objects.count(), 2)  # прошлая проверка остаётся в истории

    def test_revoke_consent_deletes_audio(self):
        call = self.start()
        self.upload(call['id'], self.read)
        path = CallAnswer.objects.get().audio.path
        d = self.api.delete('/api/speaking/consent/', **self.dev).json()
        self.assertEqual((d['accepted'], d['deleted_recordings']), (False, 1))
        answer = CallAnswer.objects.get()
        self.assertEqual(answer.audio.name, '')
        self.assertIsNotNone(answer.audio_deleted_at)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.upload(call['id'], self.question).status_code, 403)


class PurgeAudioTests(SpeakingTestCase):
    def test_purge_old_audio(self):

        sc = self.make_scenario()
        step = sc.steps.first()
        user = self.student
        VoiceConsent.objects.create(user=user, version='v1')

        def answer(days_ago):
            call = CallSession.objects.create(user=user, scenario=sc)
            return CallAnswer.objects.create(session=call, step=step, step_type=step.step_type,
                                             prompt_kz=step.text_kz, audio=wav(), duration_sec=1,
                                             created_at=timezone.now() - timedelta(days=days_ago))

        old, fresh = answer(91), answer(10)
        out = io.StringIO()
        call_command('purge_call_audio', '--dry-run', stdout=out)
        self.assertIn(': 1', out.getvalue())
        self.assertTrue(os.path.exists(old.audio.path))

        old_path = old.audio.path
        call_command('purge_call_audio', stdout=io.StringIO())
        old.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(old.audio.name, '')
        self.assertIsNotNone(old.audio_deleted_at)
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(fresh.audio.path))
        self.assertIsNone(fresh.audio_deleted_at)


class CallTipsTests(TestCase):
    def test_good_tips_describe_whole_call(self):
        from .services import call_tips
        h = lambda code, kind='good': {'code': code, 'kind': kind, 'text': 'из первого ответа'}  # noqa: E731
        turns = [{'hints': [h('letters_ok'), h('pace_ok')]}, {'hints': [h('pace_ok'), h('tip_listen', 'tip')]}]
        tips = call_tips(turns, {'қ': {'total': 2, 'ok': 2}, 'ң': {'total': 1, 'ok': 0}}, {'wpm': 122})
        self.assertEqual([t['text'] for t in tips],
                         ['Ровный темп (122 слова в минуту), без долгих пауз.', 'Звуки «қ» — верно.', 'из первого ответа'])

