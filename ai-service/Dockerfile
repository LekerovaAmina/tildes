FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HOME=/models

# ffmpeg — декодирование webm/opus из браузера, mp3, m4a; libsndfile — wav/flac/ogg
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libsndfile1 curl \
    && rm -rf /var/lib/apt/lists/*

# apertium-kaz — морфология казахского: проверка исправлений LLM (app/morph.py). Пакета нет в Debian,
# он в apt-репозитории Apertium (nightly; ~7 МБ + apertium, hfst, cg3)
RUN curl -fsSL https://apertium.projectjj.com/apt/apertium-packaging.public.gpg -o /etc/apt/trusted.gpg.d/apertium.gpg \
    && curl -fsSL https://apertium.projectjj.com/apt/apertium.pref -o /etc/apt/preferences.d/apertium.pref \
    && echo "deb https://apertium.projectjj.com/apt/nightly $(. /etc/os-release && echo $VERSION_CODENAME) main" \
       > /etc/apt/sources.list.d/apertium.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends apertium-kaz \
    && rm -rf /var/lib/apt/lists/* \
    && echo "мен алматыдан келдім" | apertium -n kaz-morph

WORKDIR /app

# CPU-сборка torch (~200 МБ вместо ~2.5 ГБ с CUDA). Для GPU: --build-arg TORCH_INDEX=https://download.pytorch.org/whl/cu124
ARG TORCH_INDEX=https://download.pytorch.org/whl/cpu
RUN pip install torch --index-url ${TORCH_INDEX}

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD curl -fs http://localhost:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
