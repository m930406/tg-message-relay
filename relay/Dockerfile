FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY relay.py updates.py ./
ENV PYTHONUNBUFFERED=1
CMD ["python", "relay.py"]
