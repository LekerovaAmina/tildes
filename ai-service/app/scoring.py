"""Сравнение ответа с эталоном: нормализация текста и WER (доля ошибок по словам)."""
import re
import unicodedata

_PUNCT = re.compile(r'[^\w\s]', re.UNICODE)


def normalize(text):
    """Нижний регистр, без пунктуации и лишних пробелов — так же, как в experiments/asr_benchmark."""
    text = unicodedata.normalize('NFC', text or '').lower().replace('ё', 'е')
    return ' '.join(_PUNCT.sub(' ', text).split())


def word_errors(reference, hypothesis):
    """Расстояние Левенштейна по словам: (ошибок, слов в эталоне)."""
    ref, hyp = normalize(reference).split(), normalize(hypothesis).split()
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1], len(ref)


def score_answer(reference, hypothesis):
    errors, total = word_errors(reference, hypothesis)
    wer = errors / total if total else float(bool(normalize(hypothesis)))
    return {
        'wer': round(wer, 4),
        'score': round(max(0.0, 1.0 - wer), 4),  # 1 — совпало дословно, 0 — ничего общего
        'errors': errors,
        'reference_words': total,
        'exact': normalize(reference) == normalize(hypothesis),
    }
