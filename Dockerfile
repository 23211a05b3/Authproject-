FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN mkdir /data && useradd -m app && chown app /data
USER app
ENV DATABASE_PATH=/data/auth.db
EXPOSE 8000
CMD ["sh","-c","uvicorn app:app --no-access-log --host 0.0.0.0 --port ${PORT:-8000}"]
