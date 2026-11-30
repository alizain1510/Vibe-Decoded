# Intentional container problems
FROM python:latest
ENV API_TOKEN=tok_9f8e7d6c5b4a
RUN curl -fsSL https://example.com/install.sh | sh
COPY . /app
CMD ["python", "/app/main.py"]
