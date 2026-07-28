FROM python:3.12-alpine

WORKDIR /app

RUN apk add --no-cache gcc musl-dev libffi-dev

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# Guest port (8000) and admin port (8001) — see app/serve.py.
EXPOSE 8000 8001

CMD ["python", "-m", "app.serve"]
