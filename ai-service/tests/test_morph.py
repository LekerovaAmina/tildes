"""apertium-kaz: разбор потока и кэш (сам apertium подменяется — в тестах его нет)."""
from app import morph

STREAM = ('^отбасым/отбасы<n><px1sg><nom>$\n^келмедi/*келмедi$\n'
          '^көңіл/көңіл<n><nom>$^-/-<guio>$^күйімді/күй<n><px1sg><acc>$\n'
          '^алматыдан/*алматыдан$\n^Алматыдан/Алматы<np><top><abl>$\n')


def test_parse_stream_marks_unknown():
    r = morph.parse_stream(STREAM)
    assert r['отбасым'] == ['отбасы<n><px1sg><nom>']
    assert r['келмедi'] == []


def test_analyze_words_batches_and_joins_hyphen_parts(monkeypatch):
    calls = []
    monkeypatch.setattr(morph, '_cached', {})
    monkeypatch.setattr(morph, '_command', lambda: ['apertium'])
    monkeypatch.setattr(morph, '_run', lambda text: calls.append(text) or STREAM)
    r = morph.analyze_words(['Отбасым', 'келмедi', 'көңіл-күйімді'])
    assert r['отбасым'] and r['келмедi'] == [] and r['көңіл-күйімді']  # части «көңіл» и «күйімді» известны
    assert len(calls) == 1
    morph.analyze_words(['отбасым'])
    assert len(calls) == 1  # из кэша
    assert morph.unknown_words('отбасым келмедi') == ['келмедi']
    assert morph.analyze_words(['алматыдан'])['алматыдан'] == ['Алматы<np><top><abl>']  # имя — по форме с заглавной
    assert 'Отбасым' in calls[0]  # каждое слово подаётся и с заглавной буквы


def test_without_apertium_returns_none(monkeypatch):
    monkeypatch.setattr(morph, '_command', lambda: None)
    assert morph.analyze_words(['сөз']) is None
    assert morph.unknown_words('сөз') is None
    assert morph.analyze_words([]) == {}
