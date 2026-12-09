FROM python:3.14-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    DJANGO_DB_PATH=/app/data/sqlite/db.sqlite3

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

RUN groupadd --system holidaymenu \
    && useradd --system --gid holidaymenu --no-create-home --home-dir /app holidaymenu \
    && install -d -o holidaymenu -g holidaymenu /app/data/sqlite

COPY manage.py .
COPY config/ config/
COPY menu/ menu/
COPY services/ services/
COPY static/ static/
COPY templates/ templates/

USER holidaymenu
EXPOSE 8000

CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py seed_catalog --if-empty && exec python manage.py runserver 0.0.0.0:8000 --noreload"]
