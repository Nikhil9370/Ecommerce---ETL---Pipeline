FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends cron \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY sql/ ./sql/
COPY data/ ./data/
COPY docker/crontab /etc/cron.d/etl-cron
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod 0644 /etc/cron.d/etl-cron \
    && crontab /etc/cron.d/etl-cron \
    && chmod +x /entrypoint.sh \
    && mkdir -p /app/logs

ENTRYPOINT ["/entrypoint.sh"]
