FROM python:3.12-slim AS cpu
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir torch==2.5.1 --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir -r requirements.txt
COPY *.py model.pt model.sha256 ./
RUN sha256sum -c model.sha256 && APP_ENV=local pytest -q && useradd -u 10001 -m appuser
USER 10001
EXPOSE 8000
CMD ["uvicorn","main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
