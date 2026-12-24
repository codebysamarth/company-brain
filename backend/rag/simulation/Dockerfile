FROM python:3.11-slim

WORKDIR /app

# psycopg2-binary avoids needing libpq-dev at build time; kept minimal on purpose.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static

RUN mkdir -p /app/static/media

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
