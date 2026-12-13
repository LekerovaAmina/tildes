"""Оценка каждого звука при чтении вслух: фонемное распознавание + ожидаемые фонемы → выравнивание → GOP.

    assess(audio_16k, 'Қуанышты күн!')
    → {'phones': [{'ipa': 'q', 'letter': 'қ', 'word': 'қуанышты', 'pos': 0, 'gop': -2.1, 'score': 18,
                   'heard': 'k', 'heard_letter': 'к', 'start': 0.12, 'end': 0.2}, …],
       'letters': {'қ': {'total': 1, 'ok': 0, 'score': 18}, …},        # только казахские буквы
       'heard': 'k ʊ w ɑ n ə ʃ t ə k y n', 'model': '…', 'calibrated': True}

1. Фонемная модель (PHONEME_MODEL, по умолчанию facebook/wav2vec2-xlsr-53-espeak-cv-ft — wav2vec2,
   распознающая звуки в IPA) даёт для каждого кадра (20 мс) вероятности всех фонем.
2. Ожидаемые фонемы — из текста задания (app/g2p.py).
3. GOP (goodness of pronunciation) для фонемы i: насколько текст с правильной фонемой вероятнее,
   чем с самой вероятной заменой из CONFUSIONS или без этой фонемы: GOP = min CTC(замена) − CTC(эталон).
   > 0 — модель слышит правильный звук, < 0 — скорее замену. Допустимые варианты (VARIANTS) — не ошибка.
4. Выравнивание (CTC-Витерби, _spans) даёт время звука, свободное распознавание — что прозвучало.
5. Балл 0…100 = 100·σ(a·GOP + b); a, b — калибровка по оценкам учителя (app/phoneme_calibration.json,
   experiments/phoneme_calibration). «ok» — балл ≥ OK_SCORE: калибровка ставит 50 на порог, где верных звуков
   ниже него не больше ~10 % (ложная «ошибка» ученику хуже пропущенной). В разборе (analysis.from_phones)
   ошибкой считается и буква, не совпавшая в распознанном тексте.
"""
import json
import logging
import math
import os
import threading
from pathlib import Path

import numpy as np

from . import g2p

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
OK_SCORE = 50
CALIBRATION = Path(__file__).with_name('phoneme_calibration.json')
DEFAULT_MODEL = 'facebook/wav2vec2-xlsr-53-espeak-cv-ft'

_lock = threading.Lock()
_model = None


def model_id():
    return os.environ.get('PHONEME_MODEL', DEFAULT_MODEL)


def is_enabled():
    return os.environ.get('PHONEME_SCORING', '1') == '1'


class PhonemeModel:
    """wav2vec2-CTC с фонемным словарём. Словарь читается из vocab.json: токенизатору phonemizer не нужен."""

    def __init__(self, name, device='cpu'):
        import torch
        from huggingface_hub import hf_hub_download
        from transformers import Wav2Vec2FeatureExtractor, Wav2Vec2ForCTC

        self.name, self.device, self.torch = name, device, torch
        try:  # модель уже в кэше — без сети (проверка обновлений на Hugging Face может висеть минутами)
            kw = {'local_files_only': True}
            vocab_path = hf_hub_download(name, 'vocab.json', **kw)
        except Exception:  # noqa: BLE001 — первый запуск: скачать
            kw = {}
            vocab_path = hf_hub_download(name, 'vocab.json')
        self.extractor = Wav2Vec2FeatureExtractor.from_pretrained(name, **kw)
        self.model = Wav2Vec2ForCTC.from_pretrained(name, **kw).to(device).eval()
        vocab = json.loads(Path(vocab_path).read_text(encoding='utf-8'))
        self.ids = vocab
        self.symbols = {i: s for s, i in vocab.items()}
        self.blank = vocab.get('<pad>', 0)

    def log_probs(self, audio):
        """[кадры, словарь] логарифмы вероятностей (кадр — 20 мс)."""
        torch = self.torch
        x = self.extractor(audio, sampling_rate=SAMPLE_RATE, return_tensors='pt').input_values.to(self.device)
        with torch.inference_mode():
            logits = self.model(x).logits[0]
        return torch.log_softmax(logits.float(), dim=-1).cpu()

    def token(self, ipa):
        return self.ids.get(ipa)


def get_model():
    global _model
    with _lock:
        if _model is None or _model.name != model_id():
            from .asr import pick_device
            _model = PhonemeModel(model_id(), pick_device(os.environ.get('ASR_DEVICE', 'auto')))
            log.info('фонемная модель %s загружена (%s)', _model.name, _model.device)
        return _model


# ---------------------------------------------------------------- калибровка

def load_calibration():
    try:
        c = json.loads(CALIBRATION.read_text(encoding='utf-8'))
        return {'a': float(c['a']), 'b': float(c['b']), 'per_phone': c.get('per_phone') or {},
                'source': c.get('source', ''), 'calibrated': True}
    except (OSError, ValueError, KeyError):
        return {'a': 1.0, 'b': 0.0, 'per_phone': {}, 'source': 'без калибровки', 'calibrated': False}


def to_score(gop, ipa, cal):
    a, b = cal['per_phone'].get(ipa, (cal['a'], cal['b']))
    z = max(-30.0, min(30.0, a * gop + b))
    return round(100 / (1 + math.exp(-z)))


# ---------------------------------------------------------------- CTC

def _ctc_losses(lp, seqs, blank):
    """CTC-потери (−log P) для нескольких последовательностей токенов одной записи за один вызов."""
    import torch
    T = lp.shape[0]
    n = len(seqs)
    targets = torch.tensor([t for s in seqs for t in s], dtype=torch.long)
    losses = torch.nn.functional.ctc_loss(
        lp.unsqueeze(1).expand(T, n, lp.shape[1]), targets,
        input_lengths=torch.full((n,), T, dtype=torch.long),
        target_lengths=torch.tensor([len(s) for s in seqs], dtype=torch.long),
        blank=blank, reduction='none', zero_infinity=True)
    return losses.tolist()


def greedy(lp, symbols, blank):
    best = lp.argmax(dim=-1).tolist()
    out, prev = [], None
    for t in best:
        if t != prev and t != blank:
            out.append(symbols.get(t, '?'))
        prev = t
    return out


def _spans(lp, tokens, blank):
    """Кадры каждой ожидаемой фонемы: CTC-Витерби (принудительное выравнивание) → [(начало, конец)]."""
    x = lp.numpy() if hasattr(lp, 'numpy') else np.asarray(lp)
    T, L = x.shape[0], len(tokens)
    states = [blank]
    for t in tokens:
        states += [t, blank]
    S = len(states)
    if T < L:
        return None
    score = np.full((T, S), -np.inf)
    back = np.zeros((T, S), dtype=np.int8)  # 0 — та же позиция, 1 — с предыдущей, 2 — через одну
    score[0, 0] = x[0, states[0]]
    score[0, 1] = x[0, states[1]]
    for t in range(1, T):
        prev = score[t - 1]
        stay, step = prev, np.concatenate(([-np.inf], prev[:-1]))
        skip = np.concatenate(([-np.inf, -np.inf], prev[:-2]))
        # перескок через blank — только между разными фонемами
        can_skip = np.array([s >= 2 and states[s] != blank and states[s] != states[s - 2] for s in range(S)])
        skip = np.where(can_skip, skip, -np.inf)
        cand = np.stack([stay, step, skip])
        back[t] = cand.argmax(axis=0)
        score[t] = cand.max(axis=0) + x[t, states]
    s = S - 1 if score[-1, S - 1] >= score[-1, S - 2] else S - 2
    path = [0] * T
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    spans = [[None, None] for _ in range(L)]
    for t, st in enumerate(path):
        if st % 2 == 1:
            k = st // 2
            spans[k][0] = t if spans[k][0] is None else spans[k][0]
            spans[k][1] = t + 1
    return [tuple(sp) for sp in spans] if all(sp[0] is not None for sp in spans) else None


def _heard(expected, heard):
    """Что прозвучало на месте каждой ожидаемой фонемы: выравнивание свободного распознавания с эталоном."""
    from .analysis import _align
    ops = _align(expected, heard, lambda x, y: 0 if x == y else 1)
    out, i = [], 0
    for op, r, h in ops:
        if op == 'ins':
            continue
        out.append(h if op in ('ok', 'sub') else None)
        i += 1
    return out


def assess(audio, text, model=None):
    """Оценка звуков записи audio (float32, 16 кГц) при чтении текста text. None — нечего оценивать."""
    phones = g2p.to_phones(text)
    if not phones:
        return None
    m = model or get_model()
    lp = m.log_probs(audio)
    known = [p for p in phones if m.token(p.ipa) is not None]
    if not known:
        return None
    base = [m.token(p.ipa) for p in known]

    # варианты: каждая фонема заменена конкурентом / удалена / заменена допустимым вариантом
    seqs, owners = [base], []
    for i, p in enumerate(known):
        for kind, alts in (('sub', g2p.CONFUSIONS.get(p.ipa, [])), ('var', g2p.VARIANTS.get(p.ipa, []))):
            for alt in alts:
                t = m.token(alt)
                if t is not None:
                    seqs.append(base[:i] + [t] + base[i + 1:])
                    owners.append((i, kind))
        if len(base) > 1:
            seqs.append(base[:i] + base[i + 1:])
            owners.append((i, 'del'))
    losses = _ctc_losses(lp, seqs, m.blank)
    ref = losses[0]
    best_sub = [math.inf] * len(known)
    best_ok = [ref] * len(known)  # допустимый вариант — как правильный звук
    for (i, kind), loss in zip(owners, losses[1:]):
        if kind == 'var':
            best_ok[i] = min(best_ok[i], loss)
        else:
            best_sub[i] = min(best_sub[i], loss)

    heard = greedy(lp, m.symbols, m.blank)
    heard_at = _heard([p.ipa for p in known], heard)
    spans = _spans(lp, base, m.blank)
    frame_s = len(audio) / SAMPLE_RATE / lp.shape[0]
    cal = load_calibration()
    word_list = g2p.words(text)

    result, letters = [], {}
    for i, p in enumerate(known):
        gop = 10.0 if best_sub[i] == math.inf else best_sub[i] - best_ok[i]
        score = to_score(gop, p.ipa, cal)
        h = heard_at[i]
        item = {'ipa': p.ipa, 'letter': p.letter, 'word': word_list[p.word], 'w': p.word, 'pos': p.pos,
                'gop': round(gop, 2), 'score': score, 'heard': h,
                'heard_letter': g2p.HEARD_LETTER.get(h) if h and h != p.ipa else None}
        if spans:
            item['start'], item['end'] = round(spans[i][0] * frame_s, 2), round(spans[i][1] * frame_s, 2)
        result.append(item)
        if p.letter in g2p.KZ_LETTERS:
            s = letters.setdefault(p.letter, {'total': 0, 'ok': 0, 'scores': []})
            s['total'] += 1
            s['ok'] += score >= OK_SCORE
            s['scores'].append(score)
    for s in letters.values():
        s['score'] = round(float(np.mean(s.pop('scores'))))
    return {'phones': result, 'letters': letters, 'heard': ' '.join(heard), 'model': m.name,
            'calibrated': cal['calibrated'], 'calibration': cal['source']}
