# syntax=docker/dockerfile:1
FROM python:3.13-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1
RUN python -m venv /venv
COPY requirements.txt /tmp/requirements.txt
RUN /venv/bin/pip install --upgrade pip && /venv/bin/pip install -r /tmp/requirements.txt
WORKDIR /app
COPY office_app_online ./office_app_online
COPY migrations ./migrations
COPY scripts/__init__.py scripts/demo_data.py scripts/loadtest_data.py ./scripts/
RUN OFFICE_ASSETS_BUNDLED=1 OFFICE_LOG_FILE='' OFFICE_DATABASE_URI=sqlite:// OFFICE_UPLOAD_DIR=/tmp/uploads \
        /venv/bin/flask --app office_app_online.app assets build \
    && /venv/bin/python -m whitenoise.compress office_app_online/static \
    && rm -rf office_app_online/static/.webassets-cache \
    && find /app -name __pycache__ -prune -exec rm -rf {} + \
    && /venv/bin/python -m pip uninstall -y pip setuptools wheel

FROM python:3.13-slim
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip uninstall -y pip setuptools wheel \
    && useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin office \
    && mkdir -p /data/uploads && chown -R office:office /data
COPY --from=build /venv /venv
COPY --from=build /app /app
ENV PATH=/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OFFICE_ASSETS_BUNDLED=1 OFFICE_WHITENOISE=1 OFFICE_BEHIND_PROXY=1 \
    OFFICE_LOG_FILE="" OFFICE_UPLOAD_DIR=/data/uploads \
    FLASK_APP=office_app_online.app PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus
WORKDIR /app
USER office
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3).close()"]
CMD ["gunicorn", "-c", "python:office_app_online.gunicorn_conf", "office_app_online.app:app"]
