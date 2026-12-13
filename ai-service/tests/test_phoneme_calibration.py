"""Калибровка оценки звуков: порог с ограничением ложных тревог и метрики (без модели)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'experiments' / 'phoneme_calibration'))
import calibrate  # noqa: E402
from app import phonemes  # noqa: E402


def items(good, bad):
    return [(g, 'q', 'қ', 5, f'ф{k % 5}') for k, g in enumerate(good)] + \
           [(g, 'q', 'қ', 1, f'ф{k % 5}') for k, g in enumerate(bad)]


def test_strict_threshold_limits_false_alarms():
    good = [float(x) for x in range(-5, 15)]      # 20 верных звуков, GOP от −5 до 14
    bad = [-9.0, -8.0, -7.0, -4.0, 0.0]
    data = items(good, bad)
    calibration = calibrate.calibration(data, False, 0.10)
    ev = calibrate.evaluate(data, calibration)
    assert ev['false_alarm'] <= 0.10             # не больше 2 верных из 20 ниже 50
    assert ev['error_recall'] >= 0.6             # −9, −8, −7 — ниже порога
    youden = calibrate.calibration(data, False, 0)
    assert calibrate.evaluate(data, youden)['error_recall'] >= ev['error_recall']
    assert phonemes.to_score(-9.0, 'q', calibration) < 50 < phonemes.to_score(5.0, 'q', calibration)


def test_metrics():
    assert calibrate.auc([0.9, 0.8, 0.1], [True, True, False]) == 1.0
    assert calibrate.flags([(10, False), (60, False), (40, True), (90, True)]) == \
        {'error_recall': 0.5, 'false_alarm': 0.5}
