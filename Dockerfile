FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN useradd --create-home app && mkdir /data && chown app /data
ENV DATA_DIR=/data
USER app
EXPOSE 5000
# Threads suit this app: it spends its time waiting for Ollama
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--threads", "8", "--timeout", "330", "app:app"]
