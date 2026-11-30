FROM python:3.11.9-slim AS build
RUN pip install --no-cache-dir -r requirements.txt

FROM python:3.11.9-slim
RUN useradd --create-home app
COPY --from=build /usr/local /usr/local
ARG BUILD_VERSION
USER app
CMD ["python", "main.py"]
