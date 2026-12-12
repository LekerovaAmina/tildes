"""Разбор ответа: слова, казахские буквы, паузы и темп, подсказки."""
import numpy as np
import pytest

from app import vad
from app.analysis import HINTS, align_words, analyze, check_letters, pace


def test_words_aligned_with_similar_word_as_substitution():
    ops = align_words('Қуанышты күн! Менің атым Айгүл.', 'куанышты кун менин атым')
    assert [(w['op'], w['ref'], w['hyp']) for w in ops] == [
        ('sub', 'қуанышты', 'куанышты'), ('sub', 'күн', 'кун'), ('sub', 'менің', 'менин'),
        ('ok', 'атым', 'атым'), ('del', 'айгүл', None)]


def test_kazakh_letters_counted_and_errors_found():
    stats, errors = check_letters(align_words('Қуанышты күн', 'қуанышты кун'))
    assert stats == {'қ': {'total': 1, 'ok': 1}, 'ү': {'total': 1, 'ok': 0}}
    assert errors == [{'letter': 'ү', 'got': 'у', 'word': 'күн', 'said': 'кун'}]


def test_extra_letter_in_said_word():
    stats, errors = check_letters(align_words('Қала', 'қаала'))
    assert stats == {'қ': {'total': 1, 'ok': 1}} and errors == []


def test_missing_word_is_not_a_letter_error():
    stats, errors = check_letters(align_words('Менің атым Айгүл', 'менің атым'))
    assert 'ү' not in stats and errors == []


def test_pace_pauses_and_tempo():
    p = pace([(0.5, 1.5), (3.2, 4.0), (4.2, 5.0)], 6.0, words=6)
    assert (p['pauses'], p['longest_pause_s'], p['start_s']) == (1, 1.7, 0.5)  # 0,2 с — не пауза
    assert p['wpm'] == 80 and p['tempo'] == 'normal'
    assert pace([(0.0, 6.0)], 6.0, words=3)['tempo'] == 'slow'
    assert pace([(0.0, 1.0)], 1.0, words=4)['tempo'] == 'fast'
    assert pace([], 2.0, words=0)['wpm'] is None


def test_wpm_wording():
    from app.analysis import _wpm
    assert [_wpm(n) for n in (61, 133, 111, 120)] == ['61 слово в минуту', '133 слова в минуту', '111 слов в минуту',
                                                     '120 слов в минуту']


def test_hints_mix_topics_and_are_always_three():
    r = analyze('read_aloud', 'Қуанышты күн! Менің атым Айгүл.', 'куанышты кун менин атым', [(0.4, 1.2), (2.9, 3.6)], 4.0)
    assert [h['code'] for h in r['hints']] == ['letter:қ', 'missed_words', 'long_pause']
    assert 'Пауза 1,7 с' in r['hints'][2]['text']
    assert r['letters']['ң'] == {'total': 1, 'ok': 0}

    perfect = analyze('read_aloud', 'Қуанышты күн!', 'қуанышты күн', [(0.3, 1.5)], 2.0)
    assert len(perfect['hints']) == HINTS
    assert {h['kind'] for h in perfect['hints']} <= {'good', 'tip'}
    assert perfect['hints'][0]['code'] == 'all_words'


def test_question_hints_without_letters():
    r = analyze('question', '', 'музыка', [(0.2, 0.9)], 1.5)
    assert 'words' not in r and r['hints'][0]['code'] == 'short_answer'
    assert len(r['hints']) == HINTS


# ---------------------------------------------------------------- VAD

def tone(seconds, sr=16000):
    t = np.arange(int(sr * seconds)) / sr
    return (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def silence(seconds, sr=16000):
    return np.zeros(int(sr * seconds), dtype=np.float32)


def test_energy_vad_finds_bursts_and_pause():
    audio = np.concatenate([silence(0.5), tone(1.0), silence(1.0), tone(0.6), silence(0.5)])
    segs = vad.EnergyVad().segments(audio)
    assert len(segs) == 2
    assert segs[0][0] == pytest.approx(0.5, abs=0.04) and segs[1][1] == pytest.approx(3.1, abs=0.04)
    assert vad.EnergyVad().segments(silence(2.0)) == []
    trimmed = vad.trim(audio, segs)
    assert len(trimmed) / 16000 == pytest.approx(2.6 + 0.4, abs=0.05)


def test_short_gaps_merged_and_clicks_dropped():
    assert vad._runs([True] * 10 + [False] * 2 + [True] * 10, 0.03, min_gap_s=0.1) == [(0.0, 0.66)]
    assert vad._runs([True] * 3, 0.03, min_gap_s=0.1) == []  # 90 мс — щелчок, не речь


def test_silero_vad_on_silence():
    pytest.importorskip('silero_vad')
    assert vad.SileroVad().segments(silence(2.0)) == []
