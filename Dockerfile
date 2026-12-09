FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_ENV=production
WORKDIR /app

RUN useradd --create-home --uid 1000 inmemoryof
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=inmemoryof:inmemoryof . .
RUN mkdir -p instance/uploads && chown -R inmemoryof:inmemoryof instance
USER inmemoryof

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["sh", "-c", "flask --app wsgi db upgrade && gunicorn -w 3 -b 0.0.0.0:8000 --access-logfile - wsgi:app"]
