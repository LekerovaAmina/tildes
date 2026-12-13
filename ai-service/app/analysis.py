"""Разбор устного ответа: слова, казахские буквы, паузы и темп, подсказки по шаблонам.

Всё здесь — чистые функции без моделей: на вход эталон, распознанный текст и участки речи из VAD.

Казахские звуки оцениваются фонемной моделью (app/phonemes.py): балл каждого звука 0…100 и что прозвучало
вместо него. Если её нет — по распознанному тексту: модель услышала «куаныш» вместо «қуаныш», значит «қ»
прозвучало как «к» (грубее: ASR сама иногда «исправляет» произношение).
"""
from .scoring import normalize

KZ_LETTERS = 'әғқңөұүһі'

PAUSE_S = 0.5        # пауза внутри ответа — от 0,5 с
LONG_PAUSE_S = 1.5   # длинная — о ней подсказка
LATE_START_S = 3.0   # начали говорить позже — подсказка
SLOW_WPM = 60        # слов в минуту (казахские слова длинные: обычное чтение ~80–130)
FAST_WPM = 160
HINTS = 3


# ---------------------------------------------------------------- выравнивание

def _align(ref, hyp, sub_cost):
    """Левенштейн с обратным ходом: [(op, ref_item, hyp_item)], op — ok | sub | del | ins."""
    n, m = len(ref), len(hyp)
    d = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + sub_cost(ref[i - 1], hyp[j - 1]))
    ops, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + sub_cost(ref[i - 1], hyp[j - 1]):
            ops.append(('ok' if ref[i - 1] == hyp[j - 1] else 'sub', ref[i - 1], hyp[j - 1]))
            i, j = i - 1, j - 1
        elif i and d[i][j] == d[i - 1][j] + 1:
            ops.append(('del', ref[i - 1], None))
            i -= 1
        else:
            ops.append(('ins', None, hyp[j - 1]))
            j -= 1
    return ops[::-1]


def _char_distance(a, b):
    return sum(op != 'ok' for op, _, _ in _align(list(a), list(b), lambda x, y: int(x != y)))


def _word_cost(a, b):
    """Похожие слова (қуанышты / куанышты) выгоднее сопоставить заменой, чем удалением + вставкой."""
    if a == b:
        return 0
    return 1 if _char_distance(a, b) <= max(len(a), len(b)) // 2 else 1.9


def align_words(reference, hypothesis):
    ops = _align(normalize(reference).split(), normalize(hypothesis).split(), _word_cost)
    return [{'op': op, 'ref': r, 'hyp': h} for op, r, h in ops]


def check_letters(words):
    """Казахские буквы эталона в сопоставленных словах: {буква: {total, ok}} и список замен."""
    stats, errors = {}, []
    for w in words:
        if w['op'] not in ('ok', 'sub'):
            continue  # пропущенное слово — ошибка слова, а не буквы
        for op, rc, hc in _align(list(w['ref']), list(w['hyp']), lambda x, y: int(x != y)):
            if rc is None or rc not in KZ_LETTERS:  # None — лишняя буква в сказанном слове
                continue
            s = stats.setdefault(rc, {'total': 0, 'ok': 0})
            s['total'] += 1
            if op == 'ok':
                s['ok'] += 1
            else:
                errors.append({'letter': rc, 'got': hc or '', 'word': w['ref'], 'said': w['hyp']})
    return stats, errors


def char_error_rate(reference, hypothesis):
    ref, hyp = normalize(reference), normalize(hypothesis)
    return round(_char_distance(ref, hyp) / len(ref), 4) if ref else float(bool(hyp))


# ---------------------------------------------------------------- паузы и темп

def pace(segments, duration_s, words):
    """Участки речи (VAD) → паузы внутри ответа, задержка начала, темп в словах в минуту."""
    if not segments:
        return {'speech_s': 0.0, 'duration_s': round(duration_s, 2), 'start_s': None, 'pauses': 0,
                'longest_pause_s': 0.0, 'wpm': None, 'tempo': None}
    gaps = [b[0] - a[1] for a, b in zip(segments, segments[1:])]
    pauses = [g for g in gaps if g >= PAUSE_S]
    span = segments[-1][1] - segments[0][0]
    wpm = round(words / span * 60) if span > 0 and words else None
    tempo = None if wpm is None else 'slow' if wpm < SLOW_WPM else 'fast' if wpm > FAST_WPM else 'normal'
    return {
        'speech_s': round(sum(b - a for a, b in segments), 2),
        'duration_s': round(duration_s, 2),
        'start_s': round(segments[0][0], 2),
        'pauses': len(pauses),
        'longest_pause_s': round(max(pauses, default=0.0), 2),
        'wpm': wpm,
        'tempo': tempo,
    }


# ---------------------------------------------------------------- подсказки

LETTER_TIPS = {
    'қ': '«қ» — твёрдый звук, произносится глубже, задней частью языка: {word}. Не заменяйте его на «к».',
    'ғ': '«ғ» — мягкий горловой звук, похож на картавое «р»: {word}. Это не русское «г».',
    'ң': '«ң» — носовой звук, как в английском «sing»: {word}. Не заменяйте его на «н».',
    'ә': '«ә» — открытый звук между «а» и «э»: {word}. Рот шире, чем для «е».',
    'ө': '«ө» — как немецкое «ö»: губы округлены, язык вперёд: {word}.',
    'ұ': '«ұ» — короткое твёрдое «у»: {word}.',
    'ү': '«ү» — как немецкое «ü»: губы трубочкой, язык вперёд: {word}.',
    'һ': '«һ» — лёгкий выдох, как английское «h»: {word}.',
    'і': '«і» — короткий узкий звук, не «и» и не «ы»: {word}.',
}


def _num(x):
    return f'{x:.1f}'.replace('.', ',')  # 1,7 с — по-русски


def _wpm(n):
    m10, m100 = n % 10, n % 100
    word = 'слово' if m10 == 1 and m100 != 11 else 'слова' if 2 <= m10 <= 4 and not 12 <= m100 <= 14 else 'слов'
    return f'{n} {word} в минуту'


def _hint(code, text, kind='fix'):
    return {'code': code, 'kind': kind, 'text': text}


def from_phones(assessed, words):
    """Буквы и ошибки: звук — ошибка, если его балл ниже OK_SCORE ИЛИ буква не совпала в распознанном тексте.

    Фонемная модель находит ошибки, которые ASR «исправила» в тексте, но порог у неё строгий (калибровка
    ставит не больше ~10 % ложных тревог), поэтому явные замены в тексте (қуаныш → куаныш) тоже засчитываются.
    → {буква: {total, ok, score}} и [{letter, got, word, said, score}], сначала худшие.
    """
    said = {w['ref']: w['hyp'] for w in words if w['op'] in ('ok', 'sub')}
    kz = [p for p in assessed['phones'] if p['letter'] in KZ_LETTERS]
    bad = {id(p): p.get('heard_letter') or '' for p in kz if p['score'] < OK_SCORE}
    for e in check_letters(words)[1]:  # у ошибки по тексту нет позиции — первая такая буква в слове
        for p in kz:
            if p['word'] == e['word'] and p['letter'] == e['letter'] and (id(p) not in bad or not bad[id(p)]):
                bad[id(p)] = e['got'] or bad.get(id(p), '')
                break
    letters = {}
    for p in kz:
        s = letters.setdefault(p['letter'], {'total': 0, 'ok': 0, 'scores': []})
        s['total'] += 1
        s['ok'] += id(p) not in bad
        s['scores'].append(p['score'])
    for s in letters.values():
        s['score'] = round(sum(s['scores']) / len(s['scores']))
        del s['scores']
    errors = [{'letter': p['letter'], 'got': bad[id(p)], 'word': p['word'], 'said': said.get(p['word'], p['word']),
               'score': p['score']} for p in kz if id(p) in bad]
    return letters, sorted(errors, key=lambda e: e['score'])


OK_SCORE = 50  # балл звука, с которого он «верный» (app/phonemes.OK_SCORE)


def make_hints(task, words, letter_errors, letters, p, transcript, review=None):
    """HINTS подсказок. Что исправить — по очереди из групп «буквы», «слова», «темп и паузы», чтобы три
    подсказки не ушли на одну тему; потом что получилось; не хватило — общие советы."""
    sounds, word_fixes, pace_fixes, good = [], [], [], []
    n_words = len(normalize(transcript).split())

    if task == 'read_aloud':
        seen = set()
        for e in letter_errors:  # одна подсказка на букву, слово — первое, где ошиблись
            if e['letter'] not in seen:
                seen.add(e['letter'])
                heard = f"Вместо «{e['letter']}» прозвучало «{e['got']}». " if e.get('got') and e['got'] != e['letter'] else ''
                sounds.append(_hint(f"letter:{e['letter']}", heard + LETTER_TIPS[e['letter']].format(word=e['word'])))
        missed = [w['ref'] for w in words if w['op'] == 'del']
        if missed:
            word_fixes.append(_hint('missed_words', f"Пропущено: «{'», «'.join(missed[:3])}». Прочитайте фразу целиком, не торопитесь."))
        wrong = [w for w in words if w['op'] == 'sub' and not any(e['word'] == w['ref'] for e in letter_errors)]
        if wrong:
            w = wrong[0]
            word_fixes.append(_hint('wrong_word', f"Вместо «{w['ref']}» прозвучало «{w['hyp']}». Прочитайте это слово по слогам."))
        if not missed and not wrong and not letter_errors:
            good.append(_hint('all_words', 'Все слова на месте — фраза прочитана точно.', 'good'))
        right = [l for l, s in letters.items() if s['ok'] == s['total']]
        if right:
            good.append(_hint('letters_ok', f"Звуки {', '.join('«' + l + '»' for l in right)} — верно.", 'good'))
    else:
        # грамматика и лексика — из проверки LLM; в подсказку — главная ошибка, остальные видны в разборе
        for e in (review or {}).get('errors', [])[:1]:
            why = f": {e['why']}" if e.get('why') else ''
            word_fixes.append(_hint('grammar', f"«{e['wrong']}» → «{e['right']}»{why}"))
        if review and not review.get('errors') and review['grammar'] >= 80:
            good.append(_hint('grammar_ok', 'Грамматически ответ построен верно.', 'good'))
        if n_words < 3:
            word_fixes.append(_hint('short_answer', 'Ответ короткий. Попробуйте ответить полным предложением: подлежащее, сказуемое и пара слов о себе.'))
        else:
            good.append(_hint('full_answer', 'Ответ полным предложением — так и нужно.', 'good'))

    if p['longest_pause_s'] >= LONG_PAUSE_S:
        pace_fixes.append(_hint('long_pause', f"Пауза {_num(p['longest_pause_s'])} с посреди ответа. Перед записью проговорите фразу про себя — тогда она прозвучит на одном дыхании."))
    if p['start_s'] is not None and p['start_s'] >= LATE_START_S:
        pace_fixes.append(_hint('late_start', f"Вы начали говорить через {p['start_s']:.0f} с после начала записи. Обдумайте ответ до нажатия кнопки."))
    if p['tempo'] == 'slow':
        pace_fixes.append(_hint('slow', f"Темп {_wpm(p['wpm'])} — медленновато. Говорите связно, не разделяя слова паузами."))
    elif p['tempo'] == 'fast':
        pace_fixes.append(_hint('fast', f"Темп {_wpm(p['wpm'])} — быстро. Замедлитесь и чётко проговаривайте окончания."))
    elif p['tempo'] == 'normal' and p['longest_pause_s'] < LONG_PAUSE_S:
        good.append(_hint('pace_ok', f"Ровный темп ({_wpm(p['wpm'])}), без долгих пауз.", 'good'))

    groups = [sounds, word_fixes, pace_fixes]
    fixes = [g[k] for k in range(max(map(len, groups))) for g in groups if k < len(g)]
    hints = (fixes + good)[:HINTS]
    if len(hints) < HINTS:  # общие советы, чтобы подсказок всегда было три
        for h in (_hint('tip_listen', 'Прослушайте свою запись и сравните с заданием — так ошибки слышнее.', 'tip'),
                  _hint('tip_repeat', 'Повторите фразу 2–3 раза вслух — с каждым разом звучит увереннее.', 'tip')):
            if len(hints) < HINTS:
                hints.append(h)
    return hints


def analyze(task, reference, transcript, segments, duration_s, review=None, phones=None):
    """Полный разбор ответа → поля result для ядра. phones — оценка звуков (app/phonemes.assess) или None."""
    words = align_words(reference, transcript) if task == 'read_aloud' else []
    if task != 'read_aloud':
        letters, letter_errors = {}, []
    elif phones:
        letters, letter_errors = from_phones(phones, words)
    else:
        letters, letter_errors = check_letters(words)
    p = pace(segments, duration_s, len(normalize(transcript).split()))
    out = {
        'task': task,
        'pace': p,
        'hints': make_hints(task, words, letter_errors, letters, p, transcript, review),
    }
    if review:
        out['review'] = review  # грамматика, лексика, исправленный ответ (app/language.py)
    if task == 'read_aloud':
        out.update(words=words, letters=letters, letter_errors=letter_errors,
                   cer=char_error_rate(reference, transcript))
        if phones:  # все звуки фразы с баллами — для разбора по словам и для калибровки учителем
            out['phones'] = [{k: p[k] for k in ('ipa', 'letter', 'word', 'w', 'pos', 'score', 'heard_letter',
                                                  'start', 'end') if k in p} for p in phones['phones']]
            out['phones_score'] = round(sum(p['score'] for p in phones['phones']) / len(phones['phones']))
            out['phoneme_model'] = {'model': phones['model'], 'calibrated': phones['calibrated'],
                                    'calibration': phones['calibration']}
    return out
