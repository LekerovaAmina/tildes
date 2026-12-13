import os

os.environ.setdefault('ASR_PRELOAD', '0')  # app.main создаёт app при импорте — модели не грузим
os.environ.setdefault('PHONEME_SCORING', '0')  # фонемная модель (1,3 ГБ) в тестах не грузится; test_phonemes подменяет её
