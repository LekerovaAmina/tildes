"""Логика звонков: длительность записи, отправка ответа на проверку ИИ, разбор звонка, согласие."""
import io
import wave
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from learning.ai import submit_answer
from learning.models import AiAnswer

from .models import CallAnswer, CallReport, CallSession, ScenarioStep, VoiceConsent

# question-шаг засчитан, если ответ не пустой и в нём хотя бы столько слов
MIN_QUESTION_WORDS = 2


def wav_duration(data):
    """Точная длительность для WAV; для webm/ogg/mp3 без декодера — None (берём из duration_s клиента)."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            return w.getnframes() / float(w.getframerate())
    except (wave.Error, EOFError, ZeroDivisionError):
        return None


@transaction.atomic
def save_answer(session, step, upload, duration):
    """Сохраняет запись шага (повтор заменяет прежнюю) и ставит её в очередь ИИ."""
    data = upload.read()
    upload.seek(0)

    old = CallAnswer.objects.select_for_update().filter(session=session, step=step).first()
    if old is not None:
        if old.audio:
            old.audio.delete(save=False)
        old.delete()  # связанный ai_answer остаётся в истории ai_answers

    ai_answer = submit_answer(session.user, step.reference, audio=data, max_audio_s=step.max_seconds,
                              task=step.step_type, prompt=step.text_kz)
    answer = CallAnswer.objects.create(
        session=session, step=step, step_type=step.step_type, prompt_kz=step.text_kz,
        audio=upload, mime_type=(upload.content_type or '')[:100], size_bytes=len(data),
        duration_sec=Decimal(f'{duration:.2f}'), ai_answer=ai_answer,
    )
    return answer


def answer_status(answer):
    return answer.ai_answer.status if answer.ai_answer else AiAnswer.State.FAILED


# Что из результата воркера попадает в разбор шага (app/analysis.py в ai-service)
TURN_FIELDS = ('hints', 'pace', 'words', 'letters', 'letter_errors', 'cer', 'review', 'phones', 'phones_score')
KZ_LETTERS = 'әғқңөұүһі'
TIPS = 3

# Заголовки подсказок в разборе звонка (коды — app/analysis.py в ai-service)
TIP_TITLES = {
    'missed_words': 'Пропущенные слова', 'wrong_word': 'Слово прозвучало иначе', 'short_answer': 'Длиннее ответы',
    'long_pause': 'Длинные паузы', 'late_start': 'Начинайте сразу', 'slow': 'Темп речи', 'fast': 'Темп речи',
    'all_words': 'Чтение без пропусков', 'letters_ok': 'Казахские звуки', 'full_answer': 'Полные ответы',
    'pace_ok': 'Ровный темп', 'tip_listen': 'Слушайте себя', 'tip_repeat': 'Повторяйте вслух',
    'grammar': 'Грамматика', 'grammar_ok': 'Грамматика',
}


def tip_title(code):
    return f'Звук «{code[7:]}»' if code.startswith('letter:') else TIP_TITLES.get(code, 'Совет')


def turn_for(step, answer):
    """Строка разбора по одному шагу."""
    turn = {'step_id': step.id if step else None, 'type': step.step_type if step else answer.step_type,
            'prompt_kz': step.text_kz if step else answer.prompt_kz, 'prompt_ru': step.text_ru if step else '',
            'status': 'missed', 'transcript': '', 'score': None, 'ok': False, 'hints': [], 'error': '',
            'examples': list(step.example_answers) if step and step.step_type == ScenarioStep.Type.QUESTION else []}
    if answer is None:
        return turn
    ai = answer.ai_answer
    turn['status'] = answer_status(answer)
    if ai and ai.status == AiAnswer.State.DONE:
        turn['transcript'] = ai.transcript
        turn.update({k: ai.result[k] for k in TURN_FIELDS if k in (ai.result or {})})
        if turn['type'] == ScenarioStep.Type.READ_ALOUD:
            turn['score'] = round((ai.score or 0) * 100)
            turn['ok'] = turn['score'] >= 70
        else:  # на вопрос нет единственно верного ответа — засчитываем осмысленный ответ
            turn['ok'] = len(ai.transcript.split()) >= MIN_QUESTION_WORDS
            turn['score'] = 100 if turn['ok'] else 0
    elif ai and ai.status == AiAnswer.State.FAILED:
        turn['error'] = ai.error[:300] or 'Ответ не удалось проверить.'
    return turn


def build_report(session):
    """Создаёт/обновляет разбор. Пока хоть один ответ в очереди ИИ — status=pending."""
    report, _ = CallReport.objects.get_or_create(session=session)
    if report.status == CallReport.State.READY:
        return report
    steps = list(session.scenario.steps.all())
    answers = {a.step_id: a for a in session.answers.select_related('ai_answer')}
    turns = [turn_for(step, answers.get(step.id)) for step in steps]
    pending = any(t['status'] == AiAnswer.State.PENDING for t in turns)
    scored = [t['score'] for t in turns if t['score'] is not None]
    report.turns = turns
    report.sounds, report.pace = call_sounds(turns), call_pace(turns)
    report.tips = call_tips(turns, report.sounds, report.pace)
    report.skills = call_skills(turns, report.sounds)
    report.total = len(steps)
    report.answered = sum(1 for t in turns if t['status'] != 'missed')
    # пропущенный шаг — 0 баллов: оценка делится на все шаги сценария
    report.score = round(sum(scored) / len(steps)) if steps and not pending else None
    if not pending:
        report.status = CallReport.State.READY
        report.ready_at = timezone.now()
    report.save()
    if report.status == CallReport.State.READY:
        from .stats import on_report_ready  # stats импортирует отсюда подсказки и буквы
        on_report_ready(report)  # статистика дня для отчёта о прогрессе
    return report


def wpm_text(n):
    m10, m100 = n % 10, n % 100
    word = 'слово' if m10 == 1 and m100 != 11 else 'слова' if 2 <= m10 <= 4 and not 12 <= m100 <= 14 else 'слов'
    return f'{n} {word} в минуту'


def call_tips(turns, sounds=None, pace=None):
    """3 подсказки на весь звонок: сначала что исправить — чаще встречавшееся в ответах выше,
    потом что получилось. У одинаковых подсказок (одна и та же буква) берётся первая формулировка."""
    seen = {}
    for t in turns:
        for h in t.get('hints') or []:
            if h['code'] in seen:
                seen[h['code']]['count'] += 1
            else:
                seen[h['code']] = {**h, 'count': 1}
    # «что получилось» про весь звонок, а не про первый ответ
    right = [k for k, s in (sounds or {}).items() if s['ok'] == s['total']]
    if 'letters_ok' in seen and right:
        seen['letters_ok']['text'] = f"Звуки {', '.join('«' + k + '»' for k in right)} — верно."
    if 'pace_ok' in seen and (pace or {}).get('wpm'):
        seen['pace_ok']['text'] = f"Ровный темп ({wpm_text(pace['wpm'])}), без долгих пауз."
    rank = {'fix': 0, 'good': 1, 'tip': 2}
    ordered = sorted(seen.values(), key=lambda h: (rank.get(h['kind'], 3), -h['count']))
    return [{**{k: h[k] for k in ('code', 'kind', 'text', 'count')}, 'title': tip_title(h['code'])}
            for h in ordered[:TIPS]]


QUESTION_FULL_WORDS = 6  # ответ на вопрос из 6+ слов — развёрнутый


def fluency(p):
    """Беглость одного ответа 0…100: штрафы за паузы, долгий старт и слишком медленный/быстрый темп."""
    v = 100 - 8 * p.get('pauses', 0)
    v -= 15 if p.get('longest_pause_s', 0) >= 1.5 else 0
    v -= 10 if (p.get('start_s') or 0) >= 3 else 0
    v -= {'slow': 20, 'fast': 10}.get(p.get('tempo'), 0)
    return max(0, min(100, v))


def call_skills(turns, sounds):
    """Навыки звонка 0…100 по тому, что умеет мерить ИИ-воркер. Нет данных — навык не показывается.
    Пропущенный шаг — 0; непроверенный (failed) не считается — ученик не виноват."""
    def mean(xs):
        return round(sum(xs) / len(xs)) if xs else None

    read = [t for t in turns if t['type'] == ScenarioStep.Type.READ_ALOUD and t['status'] in ('done', 'missed')]
    questions = [t for t in turns if t['type'] == ScenarioStep.Type.QUESTION and t['status'] in ('done', 'missed')]
    done = [t for t in turns if t['status'] == 'done']

    letters_total = sum(s['total'] for s in sounds.values())
    letters = sum(s['ok'] for s in sounds.values()) / letters_total * 100 if letters_total else None
    chars = mean([max(0, 1 - t['cer']) * 100 for t in read if t.get('cer') is not None])
    # оценка каждого звука фонемной моделью точнее, чем «буква совпала в распознанном тексте»
    phones = mean([t['phones_score'] for t in read if t.get('phones_score') is not None])
    pron = [x for x in (phones if phones is not None else letters, chars) if x is not None]

    # грамматика и лексика — из проверки LLM (review); нет ни одной проверки — навыков нет, пропуск — 0
    reviewed = [t for t in questions if t.get('review')]
    def by_review(key):
        if not reviewed:
            return None
        return mean([t['review'][key] for t in reviewed] + [0 for t in questions if t['status'] == 'missed'])

    skills = [
        ('vocabulary', 'Лексика', by_review('vocabulary')),
        ('grammar', 'Грамматика', by_review('grammar')),
        ('pronunciation', 'Произношение', mean(pron)),
        ('reading', 'Чтение вслух', mean([t['score'] or 0 for t in read])),
        ('fluency', 'Беглость', mean([fluency(t['pace']) for t in done if t.get('pace')])),
        ('answers', 'Ответы на вопросы',
         mean([min(100, len(t['transcript'].split()) * 100 // QUESTION_FULL_WORDS) for t in questions])),
    ]
    return [{'key': k, 'name': n, 'value': v} for k, n, v in skills if v is not None]


def call_sounds(turns):
    """Казахские звуки по всем прочитанным вслух фразам: {буква: {total, ok[, score]}} в порядке алфавита.
    score — средний балл звука 0…100 от фонемной модели (есть, только если она оценивала все фразы с буквой)."""
    out, sums = {}, {}
    for t in turns:
        for letter, s in (t.get('letters') or {}).items():
            acc = out.setdefault(letter, {'total': 0, 'ok': 0})
            acc['total'] += s['total']
            acc['ok'] += s['ok']
            if 'score' in s and sums.get(letter, 0) is not None:
                sums[letter] = sums.get(letter, 0) + s['score'] * s['total']
            else:
                sums[letter] = None
    for letter, total in sums.items():
        if total is not None:
            out[letter]['score'] = round(total / out[letter]['total'])
    return {k: out[k] for k in KZ_LETTERS if k in out}


def call_pace(turns):
    paces = [t['pace'] for t in turns if t.get('pace')]
    wpm = [p['wpm'] for p in paces if p.get('wpm')]
    return {
        'wpm': round(sum(wpm) / len(wpm)) if wpm else None,
        'pauses': sum(p.get('pauses', 0) for p in paces),
        'longest_pause_s': max((p.get('longest_pause_s', 0) for p in paces), default=0),
        'speech_s': round(sum(p.get('speech_s', 0) for p in paces), 1),
    } if paces else {}


def finish(session):
    if session.status != CallSession.State.FINISHED:
        session.status = CallSession.State.FINISHED
        session.finished_at = timezone.now()
        session.save(update_fields=['status', 'finished_at'])
    return build_report(session)


def accept_consent(user, request):
    consent = VoiceConsent.active_for(user)
    if consent is None:
        consent = VoiceConsent.objects.create(
            user=user, version=settings.VOICE_CONSENT_VERSION,
            ip=request.META.get('REMOTE_ADDR') or None,
            user_agent=request.headers.get('User-Agent', '')[:300])
    return consent


@transaction.atomic
def revoke_consent(user):
    """Отзыв согласия: удаляем все записи голоса ученика (оценки и транскрипты остаются)."""
    now = timezone.now()
    VoiceConsent.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
    answers = CallAnswer.objects.filter(session__user=user).exclude(audio='')
    count = 0
    for answer in answers:
        answer.delete_audio()
        count += 1
    return count
