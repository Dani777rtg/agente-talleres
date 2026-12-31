FROM python:3.12-slim
WORKDIR /srv
ARG INSTALAR_VOZ=0
COPY requirements.txt requirements-voz.txt ./
RUN if [ "$INSTALAR_VOZ" = "1" ]; then pip install --no-cache-dir -r requirements-voz.txt; \
    else pip install --no-cache-dir -r requirements.txt; fi
COPY app ./app
COPY db ./db
RUN useradd --create-home app && mkdir -p /home/app/.cache && chown -R app /home/app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
