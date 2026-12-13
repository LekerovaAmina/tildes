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

from .models import CallAnswer, CallReport, CallSession, Character, ScenarioStep, SpeakingScenario, UserDailyStats, VoiceConsent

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


class TtsTests(SpeakingTestCase):
    """Вопросы персонажа озвучиваются при сохранении сценария: задача в очередь → mp3 от воркера → ученику."""
    MP3 = b'ID3\x03\x00fake mp3 frames'

    def put(self, steps, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client_for(self.teacher).put(f'/api/panel/lessons/{self.lesson.pk}/scenario/',
                                                 {'status': 'published', 'steps': steps, **extra}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def tts_tasks(self):
        return [c.kwargs['kwargs'] for c in self.send.call_args_list if c.args[0] == 'ai.synthesize_step']

    def result(self, step_id, text, status='done', **extra):
        import base64
        body = {'status': status, 'text': text, 'audio_b64': base64.b64encode(self.MP3).decode(), 'duration_s': 2.2,
                'model': 'facebook/mms-tts-kaz', **extra}
        return APIClient().post(f'/api/internal/tts-results/{step_id}/', body, format='json',
                                HTTP_X_INTERNAL_KEY='internal-secret')

    def test_questions_voiced_on_save(self):
        d = self.put([{'type': 'read_aloud', 'text_kz': 'Сәлем!'}, {'type': 'question', 'text_kz': 'Қалайсыз?'}])
        read, question = d['steps']
        self.assertEqual(self.tts_tasks(), [{'step_id': question['id'], 'text': 'Қалайсыз?'}])  # только вопрос
        self.assertEqual((read['tts_status'], question['tts_status']), ('', 'pending'))
        self.assertIsNone(question['voice_url'])

        # воркер прислал mp3 → ученик получает audio_url
        self.assertEqual(APIClient().post(f'/api/internal/tts-results/{question["id"]}/', {}, format='json').status_code, 403)
        r = self.result(question['id'], 'Қалайсыз?')
        self.assertEqual(r.json(), {'accepted': True, 'tts_status': 'ready'})
        step = ScenarioStep.objects.get(pk=question['id'])
        self.assertEqual((step.tts_audio.mime_type, step.tts_audio.size_bytes), ('audio/mpeg', len(self.MP3)))
        steps = self.client_for(self.student).get(f'/api/lessons/{self.lesson.pk}/scenario/').json()['steps']
        self.assertIsNone(steps[0]['audio_url'])
        self.assertTrue(steps[1]['audio_url'].endswith('.mp3'))
        old_media = step.tts_audio_id

        # то же сохранение — повторно не озвучивается; изменили текст — новая озвучка, старый звук ученику не идёт
        self.send.reset_mock()
        self.put([{'id': read['id'], 'type': 'read_aloud', 'text_kz': 'Сәлем!'},
                  {'id': question['id'], 'type': 'question', 'text_kz': 'Қалайсыз?'}])
        self.assertEqual(self.tts_tasks(), [])
        d = self.put([{'id': question['id'], 'type': 'question', 'text_kz': 'Қалайсыз, досым?'}])
        self.assertEqual(self.tts_tasks(), [{'step_id': question['id'], 'text': 'Қалайсыз, досым?'}])
        self.assertIsNone(d['steps'][0]['voice_url'])
        # запоздавший ответ на старый текст отбрасывается
        self.assertEqual(self.result(question['id'], 'Қалайсыз?').json()['accepted'], False)
        self.assertEqual(self.result(question['id'], 'Қалайсыз, досым?').json()['accepted'], True)
        from learning.models import MediaFile
        self.assertFalse(MediaFile.objects.filter(pk=old_media).exists())  # старая озвучка удалена
        # шаг удалили — его озвучка тоже
        new_path = ScenarioStep.objects.get(pk=question['id']).tts_audio.file.path
        self.put([{'type': 'read_aloud', 'text_kz': 'Сау болыңыз!'}])
        self.assertFalse(os.path.exists(new_path))

    def test_failed_and_teacher_audio(self):
        d = self.put([{'type': 'question', 'text_kz': 'Қалайсыз?'}])
        sid = d['steps'][0]['id']
        self.assertEqual(self.result(sid, 'Қалайсыз?', status='failed', error='нет модели').json()['tts_status'], 'failed')
        self.send.reset_mock()
        d = self.put([{'id': sid, 'type': 'question', 'text_kz': 'Қалайсыз?'}])  # неудачный — заказывается снова
        self.assertEqual(len(self.tts_tasks()), 1)
        # аудио учителя важнее синтеза: синтез не заказывается, ученик слышит запись учителя
        from learning.models import MediaFile
        media = MediaFile.objects.create(kind='audio', file=SimpleUploadedFile('t.mp3', self.MP3), mime_type='audio/mpeg')
        self.send.reset_mock()
        d = self.put([{'id': sid, 'type': 'question', 'text_kz': 'Қайдан келдіңіз?', 'audio_id': media.pk}])
        self.assertEqual(self.tts_tasks(), [])
        self.assertTrue(d['steps'][0]['voice_url'].endswith('.mp3'))
        self.assertEqual(d['steps'][0]['tts_status'], '')

    def test_queue_down_and_force(self):
        self.send.side_effect = ConnectionError('redis down')
        d = self.put([{'type': 'question', 'text_kz': 'Қалайсыз?'}])
        self.assertEqual(ScenarioStep.objects.get(pk=d['steps'][0]['id']).tts_status, 'failed')
        self.send.side_effect = None
        self.result(d['steps'][0]['id'], 'Қалайсыз?')
        self.send.reset_mock()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client_for(self.teacher).post(f'/api/panel/lessons/{self.lesson.pk}/scenario/tts/')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(len(self.tts_tasks()), 1)  # «озвучить заново» — даже готовые
        out = io.StringIO()
        call_command('synthesize_scenarios', stdout=out)
        self.assertIn('1 из 1', out.getvalue())  # «в очереди» могла потеряться — команда заказывает снова
        self.result(ScenarioStep.objects.get().pk, 'Қалайсыз?')
        call_command('synthesize_scenarios', stdout=out)
        self.assertIn('0 из 1', out.getvalue())  # готовые не трогает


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
        self.assertIn('озвучка заказана для', out.getvalue())
        self.assertEqual(question.tts_status, 'pending')  # вопросы озвучиваются сразу при загрузке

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
        self.assertIsNone(d['grammar'])  # ответ на вопрос не проверялся LLM

        first.ai_answer.refresh_from_db()
        result = first.ai_answer.result
        result['review'] = {'grammar': 80, 'vocabulary': 90, 'corrected': 'x', 'errors': [], 'comment': '',
                            'checker': {'provider': 'local', 'model': 'gemma3:4b', 'morph': True, 'dropped': 2}}
        AiAnswer.objects.filter(pk=first.ai_answer_id).update(result=result)
        g = self.api.get('/api/panel/ai/').json()['grammar']
        self.assertEqual((g['checked'], g['local'], g['model'], g['morph'], g['dropped']), (1, 1, 'gemma3:4b', True, 2))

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
        self.assertNotIn('phones', d['turns'][0])  # фонемной модели не было — буквы по тексту
        self.assertNotIn('score', d['sounds']['ң'])
        self.assertEqual(d['character']['name'], 'Әсем')

        # готовый разбор → статистика дня: 2 ответа, 5 слов, темп (80 + 100) / 2, пауза ≥ 1,5 с одна
        row = UserDailyStats.objects.get()
        self.assertEqual((row.calls, row.answers, row.words, row.wpm_sum, row.wpm_n, row.long_pauses, row.score_sum),
                         (1, 2, 6, 180, 2, 1, 95))
        self.assertEqual(row.sounds, {'ң': {'total': 1, 'ok': 0}, 'ү': {'total': 1, 'ok': 1}})
        self.assertEqual(row.fixes, {'letter:ң': 1, 'long_pause': 2})
        self.assertEqual((row.grammar_errors, row.skills['grammar']), (1, [70, 1]))

        # после завершения ответы не принимаются; в списке звонков — оценка
        self.assertEqual(self.upload(call['id'], self.read).status_code, 409)
        self.assertEqual(self.api.get('/api/calls/', **self.dev).json()[0]['score'], 95)

    def test_phone_scores_in_report(self):  # оценка каждого звука фонемной моделью → разбор и «Произношение»
        call = self.start()
        self.upload(call['id'], self.read)
        self.api.post(f'/api/calls/{call["id"]}/finish/', **self.dev)
        phone = lambda ipa, letter, word, w, pos, score: {'ipa': ipa, 'letter': letter, 'word': word, 'w': w,  # noqa: E731
                                                          'pos': pos, 'score': score, 'heard_letter': None}
        self.ai_result(CallAnswer.objects.get(), 'менің атым айгүл', 1.0, {
            'letters': {'ң': {'total': 1, 'ok': 0, 'score': 20}, 'ү': {'total': 1, 'ok': 1, 'score': 90}},
            'letter_errors': [{'letter': 'ң', 'got': 'н', 'word': 'менің', 'said': 'менің', 'score': 20}],
            'phones': [phone('m', 'м', 'менің', 0, 0, 98), phone('ŋ', 'ң', 'менің', 0, 4, 20)],
            'phones_score': 59, 'cer': 0.0, 'phoneme_model': {'model': 'x'}})
        d = self.api.get(f'/api/calls/{call["id"]}/report/', **self.dev).json()
        turn = d['turns'][0]
        self.assertEqual([p['score'] for p in turn['phones']], [98, 20])
        self.assertEqual(turn['phones_score'], 59)
        self.assertEqual(turn['letter_errors'][0]['score'], 20)  # ASR написала «менің», но звук — ошибка
        self.assertNotIn('phoneme_model', turn)
        self.assertEqual(d['sounds'], {'ң': {'total': 1, 'ok': 0, 'score': 20}, 'ү': {'total': 1, 'ok': 1, 'score': 90}})
        # произношение: средний балл звуков 59 и буквы без ошибок 100 → 80 (вместо «1 из 2 букв» = 50)
        self.assertEqual(dict((k['key'], k['value']) for k in d['skills'])['pronunciation'], 80)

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


class SpeakingProgressTests(SpeakingTestCase):
    """Отчёт о прогрессе: темп по неделям, навыки по звонкам, слабые места."""

    def call(self, days_ago, score, skills, wpm, sounds, hints=(), errors=(), status='ready'):
        sc = SpeakingScenario.objects.filter(lesson=self.lesson).first() or self.make_scenario()
        started = timezone.now() - timedelta(days=days_ago)
        session = CallSession.objects.create(user=self.student, scenario=sc, status='finished', started_at=started)
        turn = {'status': 'done', 'transcript': 'мен алматыдан келдім', 'hints': [{'code': c, 'kind': 'fix'} for c in hints],
                'pace': {'wpm': wpm, 'pauses': 1, 'longest_pause_s': 2.0, 'speech_s': 3.0},
                'review': {'errors': [{'wrong': w, 'right': r, 'why': 'потому что'} for w, r in errors]}}
        report = CallReport.objects.create(session=session, status=status, score=score, turns=[turn, {'status': 'missed'}],
                                           sounds=sounds, skills=[{'key': k, 'name': k, 'value': v} for k, v in skills.items()])
        if status == 'ready':
            from .stats import on_report_ready
            on_report_ready(report)
        return report

    def test_report(self):
        api = self.client_for(self.student)
        empty = api.get('/api/progress/speaking/').json()
        self.assertEqual(len(empty['weeks']), 8)
        self.assertTrue(all(w['wpm'] is None and w['calls'] == 0 for w in empty['weeks']))
        self.assertEqual((empty['calls'], empty['skills'], empty['weak']['sounds'], empty['weak']['skill']), ([], [], [], None))

        # 3 недели назад — медленно, сейчас — быстрее; навыки растут; «қ» — 1 из 4
        self.call(21, 60, {'fluency': 50, 'grammar': 60}, 60, {'қ': {'total': 2, 'ok': 0}}, ['long_pause'])
        self.call(21, 64, {'fluency': 54, 'grammar': 62}, 70, {'қ': {'total': 2, 'ok': 1}, 'ү': {'total': 3, 'ok': 3}})
        self.call(14, 70, {'fluency': 60, 'grammar': 64}, 80, {}, ['long_pause', 'tip_listen'])
        self.call(1, 80, {'fluency': 70, 'grammar': 70}, 90, {'ң': {'total': 4, 'ok': 3}}, ['slow'],
                  errors=[('алматыдан келдім', 'Алматыданмын')])
        self.call(0, 84, {'fluency': 74, 'grammar': 80}, 100, {'қ': {'total': 2, 'ok': 1}}, ['long_pause'])
        self.call(0, 90, {'fluency': 80, 'grammar': 90}, 110, {}, status='pending')  # не готов — не считается
        self.call(400, 10, {'fluency': 10}, 20, {'қ': {'total': 9, 'ok': 0}})  # давно — вне отчёта

        d = api.get('/api/progress/speaking/?weeks=4').json()
        weeks = d['weeks']
        self.assertEqual(len(weeks), 4)
        self.assertEqual(sum(w['calls'] for w in weeks), 5)
        wpm = [w['wpm'] for w in weeks if w['wpm']]
        self.assertEqual(wpm[0], 65)  # неделя 3-недельной давности: (60 + 70) / 2
        self.assertEqual(wpm[-1], 100 if weeks[-1]['calls'] == 1 else 95)  # сегодня понедельник — вчера в прошлой неделе
        self.assertEqual(d['totals']['calls'], 5)
        self.assertEqual(d['totals']['answers'], 5)

        # навыки по звонкам: старый звонок 400 дней назад тоже в истории (последние 12), от старого к новому
        self.assertEqual([c['score'] for c in d['calls']], [10, 60, 64, 70, 80, 84])
        fluency = next(s for s in d['skills'] if s['key'] == 'fluency')
        self.assertEqual((fluency['value'], fluency['change']), (round((60 + 70 + 74) / 3), round((60 + 70 + 74) / 3) - round((10 + 50 + 54) / 3)))
        self.assertEqual(fluency['name'], 'Беглость')

        weak = d['weak']
        self.assertEqual([x['letter'] for x in weak['sounds']], ['қ', 'ң'])  # «ү» без ошибок, «қ» 2/6 за 30 дней
        self.assertEqual(weak['sounds'][0], {'letter': 'қ', 'total': 6, 'ok': 2, 'rate': 33})
        self.assertEqual(weak['fixes'][0], {'code': 'long_pause', 'title': 'Длинные паузы', 'count': 3})
        self.assertNotIn('tip_listen', [f['code'] for f in weak['fixes']])
        self.assertEqual(weak['grammar'][0]['right'], 'Алматыданмын')
        self.assertEqual(weak['skill']['key'], 'fluency')

        self.assertEqual(api.get('/api/progress/speaking/?weeks=0').status_code, 400)
        self.assertEqual(api.get('/api/progress/speaking/?weeks=x').status_code, 400)
        # чужая статистика не видна
        other = User.objects.create_user('other2@b.kz', 'Qazaq-Til-2026')
        self.assertEqual(self.client_for(other).get('/api/progress/speaking/').json()['calls'], [])

    def test_rebuild_command(self):
        self.call(2, 70, {'fluency': 60}, 80, {})
        UserDailyStats.objects.all().delete()
        UserDailyStats.objects.create(user=self.student, day=timezone.localdate() - timedelta(days=50), calls=3)  # мусор
        out = io.StringIO()
        call_command('rebuild_daily_stats', stdout=out)
        self.assertIn('Дней пересчитано: 1', out.getvalue())
        self.assertEqual(list(UserDailyStats.objects.values_list('calls', 'answers', 'missed')), [(1, 1, 1)])


class ExportSoundRatingsTests(SpeakingTestCase):
    def test_export_only_named_students_with_consent(self):
        sc = self.make_scenario()
        step = sc.steps.first()  # «Менің атым Айгүл.»
        other = User.objects.create_user('other@b.kz', 'Qazaq-Til-2026')
        VoiceConsent.objects.create(user=self.student, version='v1')
        VoiceConsent.objects.create(user=other, version='v1')

        def answer(user):
            ai = AiAnswer.objects.create(user=user, kind='speech', expected_text=step.text_kz, status='done',
                                         result={'phones': [{'w': 0, 'pos': 4, 'letter': 'ң', 'score': 31}]})
            return CallAnswer.objects.create(session=CallSession.objects.create(user=user, scenario=sc), step=step,
                                             step_type=step.step_type, prompt_kz=step.text_kz, audio=wav(),
                                             duration_sec=1, ai_answer=ai)

        mine, _ = answer(self.student), answer(other)
        out_dir = tempfile.mkdtemp(prefix='tildes-ratings-')
        self.addCleanup(shutil.rmtree, out_dir, True)
        call_command('export_sound_ratings', '--user', 'kid@b.kz', '--out', out_dir, stdout=io.StringIO())
        self.assertEqual(os.listdir(os.path.join(out_dir, 'audio')), [f'{mine.pk}.wav'])  # чужой ученик не выгружен
        import csv
        with open(os.path.join(out_dir, 'ratings.csv'), encoding='utf-8-sig') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([(r['word'], r['letter'], r['model_score'], r['teacher_score']) for r in rows],
                         [('менің', 'і', '', ''), ('менің', 'ң', '31', ''), ('айгүл', 'ү', '', '')])

        VoiceConsent.objects.filter(user=self.student).update(revoked_at=timezone.now())
        empty = tempfile.mkdtemp(prefix='tildes-ratings-')
        self.addCleanup(shutil.rmtree, empty, True)
        err = io.StringIO()
        call_command('export_sound_ratings', '--user', 'kid@b.kz', '--out', empty, stdout=io.StringIO(), stderr=err)
        self.assertIn('нет действующего согласия', err.getvalue())
        self.assertEqual(os.listdir(os.path.join(empty, 'audio')), [])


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

