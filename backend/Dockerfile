# SENTINEL API image. Build context: repository root
#   docker build -f backend/Dockerfile -t sentinel-api .
# The demo database (200 synthetic applications + scenarios A-D) is generated and run
# through the real agent pipeline at build time, so the container starts with data.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng fonts-dejavu-core libglib2.0-0 curl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend backend
COPY scripts scripts

# Build-time settings. Railway passes service variables with these names as build args.
# The salt MUST equal the runtime SENTINEL_HASH_SALT so seeded identifier hashes match.
ARG SENTINEL_HASH_SALT
ARG SENTINEL_SEED_COUNT=200
ARG SENTINEL_SKIP_SEED=0
ENV SENTINEL_HASH_SALT=${SENTINEL_HASH_SALT}

RUN python scripts/download_models.py \
 && if [ "$SENTINEL_SKIP_SEED" != "1" ]; then \
      python scripts/generate_synthetic_data.py --count "$SENTINEL_SEED_COUNT" \
      && python scripts/generate_demo_cases.py \
      && python scripts/seed_database.py --reset \
      && rm -rf backend/data/synthetic; \
    else python scripts/generate_demo_cases.py; fi

WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
