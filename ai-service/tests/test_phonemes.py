"""Оценка звуков: G2P, GOP по CTC, выравнивание, калибровка — на поддельной фонемной модели."""
import math

import numpy as np
import pytest
import torch

from app import g2p, phonemes
from app.analysis import analyze


def test_g2p():
    ipa = lambda t: ' '.join(p.ipa for p in g2p.to_phones(t))  # noqa: E731
    assert ipa('Қуанышты күн!') == 'q ʊ w ɑ n ə ʃ t ə k y n'
    assert ipa('Ауа') == 'ɑ w ɑ'                       # «у» после гласной — [w]
    assert ipa('ит үй') == 'ɪ j t y j' or ipa('ит үй') == 'ə j t y j'
    assert ipa('Ерте') == 'j e r t e'                  # «е» в начале слова — [je]
    assert ipa('пісіреді') == 'p ɪ s ɪ r e d ɪ'
    first = g2p.to_phones('Менің атым')[4]
    assert (first.ipa, first.letter, first.word, first.pos) == ('ŋ', 'ң', 0, 4)


class FakeModel:
    """«Модель», которая на каждом кадре уверенно слышит заданную фонему (между фонемами — пауза)."""
    name = 'fake'

    def __init__(self, heard):
        self.ids = {'<pad>': 0}
        for p in 'q k x ʊ u w ɑ æ n ŋ ə ɯ ɪ i ʃ t y'.split():
            self.ids[p] = len(self.ids)
        self.symbols = {i: s for s, i in self.ids.items()}
        self.blank = 0
        self.heard = heard

    def token(self, ipa):
        return self.ids.get(ipa)

    def log_probs(self, audio):
        frames = []
        for p in self.heard:
            frames += [self.ids[p]] * 3 + [0]
        lp = np.full((len(frames), len(self.ids)), math.log(0.01 / (len(self.ids) - 1)))
        for t, k in enumerate(frames):
            lp[t, k] = math.log(0.99)
        return torch.tensor(lp, dtype=torch.float32)


@pytest.fixture(autouse=True)
def calibration(monkeypatch):
    monkeypatch.setattr(phonemes, 'load_calibration',
                        lambda: {'a': 1.0, 'b': 0.0, 'per_phone': {}, 'source': 'тест', 'calibrated': False})


def test_correct_reading_scores_high():
    ref = 'q ʊ w ɑ n ə ʃ t ə'.split()
    r = phonemes.assess(np.zeros(16000, np.float32), 'қуанышты', FakeModel(ref))
    assert r['heard'] == ' '.join(ref)
    assert all(p['score'] >= 90 for p in r['phones'])
    assert r['letters']['қ'] == {'total': 1, 'ok': 1, 'score': r['phones'][0]['score']}
    assert r['phones'][0]['start'] < r['phones'][0]['end'] <= r['phones'][1]['start']  # выравнивание по времени


def test_substitution_is_caught_and_named():
    said = 'k ʊ w ɑ n ə ʃ t ə'.split()                  # «куанышты» вместо «қуанышты»
    r = phonemes.assess(np.zeros(16000, np.float32), 'қуанышты', FakeModel(said))
    q = r['phones'][0]
    assert q['gop'] < 0 and q['score'] < 10
    assert (q['heard'], q['heard_letter']) == ('k', 'к')
    assert r['letters']['қ']['ok'] == 0
    assert all(p['score'] >= 90 for p in r['phones'][1:])  # остальные звуки не задеты


def test_accepted_variant_is_not_an_error():
    audio = np.zeros(16000, np.float32)
    variant = phonemes.assess(audio, 'қуанышты', FakeModel('q ʊ w ɑ n ɯ ʃ t ə'.split()))  # «ы» как [ɯ] — норма
    wrong = phonemes.assess(audio, 'қуанышты', FakeModel('q ʊ w ɑ n ɪ ʃ t ə'.split()))    # «ы» как [ɪ] — ошибка
    assert variant['phones'][5]['letter'] == 'ы'
    assert variant['phones'][5]['score'] >= 90
    assert wrong['phones'][5]['score'] < 10


def test_calibration_changes_score(monkeypatch):
    cal = {'a': 2.0, 'b': -1.0, 'per_phone': {'q': [0.5, 3.0]}, 'source': '', 'calibrated': True}
    assert phonemes.to_score(1.0, 'n', cal) == round(100 / (1 + math.exp(-1.0)))
    assert phonemes.to_score(1.0, 'q', cal) == round(100 / (1 + math.exp(-3.5)))  # своя калибровка для «қ»


def test_analyze_uses_phone_scores():
    said = 'k ʊ w ɑ n ə ʃ t ə k y n'.split()
    phones = phonemes.assess(np.zeros(16000, np.float32), 'Қуанышты күн!', FakeModel(said))
    # ASR «исправила» произношение и написала «қуанышты» — ошибку всё равно видно по звуку
    r = analyze('read_aloud', 'Қуанышты күн!', 'қуанышты күн', [(0.1, 1.5)], 2.0, phones=phones)
    assert r['letters']['қ']['ok'] == 0
    assert r['letter_errors'][0] == {'letter': 'қ', 'got': 'к', 'word': 'қуанышты', 'said': 'қуанышты',
                                     'score': r['letter_errors'][0]['score']}
    assert r['hints'][0]['text'].startswith('Вместо «қ» прозвучало «к».')
    assert r['phones'][0]['letter'] == 'қ' and 0 <= r['phones_score'] <= 100
    assert r['phoneme_model']['model'] == 'fake'


def test_text_substitution_counts_even_if_sound_scored_ok():
    ref = 'q ʊ w ɑ n ə ʃ t ə k y n'.split()
    phones = phonemes.assess(np.zeros(16000, np.float32), 'Қуанышты күн!', FakeModel(ref))  # звуки — верно
    # строгий порог модели пропустил, но ASR явно услышала «кун» — «ү» засчитывается как ошибка
    r = analyze('read_aloud', 'Қуанышты күн!', 'қуанышты кун', [(0.1, 1.5)], 2.0, phones=phones)
    assert r['letters']['ү'] == {'total': 1, 'ok': 0, 'score': r['letters']['ү']['score']}
    assert r['letters']['ү']['score'] >= 90 and r['letters']['қ']['ok'] == 1
    assert [(e['letter'], e['got'], e['word'], e['said']) for e in r['letter_errors']] == [('ү', 'у', 'күн', 'кун')]
