# CachAI API. Runs as an unprivileged user on a read-only root filesystem
# (see docker-compose.yml); the only writable place is a tmpfs at /tmp.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG WHISPER_MODEL=base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 \
    WHISPER_MODEL=${WHISPER_MODEL} WHISPER_MODEL_DIR=/models/whisper

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && apt-get upgrade -y \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --no-deps -r requirements.txt \
 && pip check

# Bake the whisper model into the image: no runtime downloads, no writable
# model cache, no host mount.
RUN HF_HUB_OFFLINE=0 python -c "from faster_whisper.utils import download_model; download_model('${WHISPER_MODEL}', output_dir='/models/whisper')" \
 && chmod -R a+rX /models

# pip/setuptools/wheel aren't needed at runtime (and the base image's pip has
# open advisories): remove them from the final image.
RUN pip uninstall -y pip setuptools wheel 2>/dev/null; rm -rf /usr/local/lib/python3.12/ensurepip

COPY *.py schema.sql ./
COPY seed/topics.json seed/groups.json ./seed/

RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin cachai
USER 10001:10001

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"
# --proxy-headers off: the client IP comes from Caddy's X-Forwarded-For in security.client_ip.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header", "--timeout-graceful-shutdown", "20"]
