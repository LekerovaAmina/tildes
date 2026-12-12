import os

os.environ.setdefault('ASR_PRELOAD', '0')  # app.main создаёт app при импорте — модели не грузим
