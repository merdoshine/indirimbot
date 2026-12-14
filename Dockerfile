FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DB_PATH=/data/prices.db

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY bot.py .

# root olmayan kullanici, veri /data klasorunde (volume)
RUN useradd -m -u 1000 bot && mkdir /data && chown bot:bot /data
USER bot
VOLUME ["/data"]

CMD ["python", "bot.py"]
