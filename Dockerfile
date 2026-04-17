FROM python:3.12-alpine

WORKDIR /app

COPY . /app

EXPOSE 80

CMD ["python", "server.py"]
