FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 app

WORKDIR /app

COPY requirements.txt /app/ai_service/requirements.txt
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
        "$(grep '^torch==' /app/ai_service/requirements.txt)" \
    && pip install --no-cache-dir -r /app/ai_service/requirements.txt

COPY . /app/ai_service

USER app

CMD ["python", "-m", "ai_service.worker"]
