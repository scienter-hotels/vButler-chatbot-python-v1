FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so this layer is cached when only code changes.
# --pre is required because the Foundry hosting packages are pre-releases.
COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install --pre -r requirements.txt

COPY . .

EXPOSE 8088

# api.py is the thin API (auth + sessions + approval gate).
# main.py is the Foundry hosted-agent entrypoint — swap the CMD below to use it.
CMD ["uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8088"]
