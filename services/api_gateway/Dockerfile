FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as an unprivileged user: a compromised process can't modify the image's
# files or install anything.
RUN useradd --create-home --uid 10001 appuser
USER appuser

# Configuration (ports, DB URLs, SECRET_KEY, ...) comes from the environment,
# e.g. docker compose's env_file. .env is never baked into the image.
EXPOSE 8000
CMD ["python", "app.py"]
