FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FLASK_APP=src.api.server:app \
    PYTHONPATH=/srv:/srv/core-service

WORKDIR /srv/core-service

COPY core-service/requirements.txt /tmp/requirements.txt
RUN pip install --upgrade pip && pip install -r /tmp/requirements.txt

COPY shared /srv/shared
COPY core-service /srv/core-service

EXPOSE 5000

CMD ["python", "-m", "flask", "--app", "src.api.server:app", "run", "--host", "0.0.0.0", "--port", "5000"]
