# syntax=docker/dockerfile:1
ARG PYTHON_IMAGE=python:3.12.8-slim-bookworm

# ---- build: install pinned dependencies into a venv (compilers never reach runtime) ----
FROM ${PYTHON_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /venv
COPY requirements.lock /tmp/requirements.lock
RUN /venv/bin/pip install --require-hashes -r /tmp/requirements.lock

# ---- runtime: slim image, ffmpeg only, non-root ----
FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown 10001:10001 /data
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data
COPY --from=build /venv /venv
WORKDIR /app
COPY app /app/app
USER 10001
EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

# ---- test: runtime + dev dependencies and tests (never deployed) ----
FROM runtime AS test
USER root
COPY requirements-dev.lock /tmp/requirements-dev.lock
RUN /venv/bin/pip install --require-hashes -r /tmp/requirements-dev.lock
COPY pyproject.toml /app/pyproject.toml
COPY tests /app/tests
USER 10001
CMD ["pytest"]
