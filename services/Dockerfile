# BASE_IMAGE is an argument so the zero-day drill can rebuild on a patched base
# without touching application code.
ARG BASE_IMAGE=python:3.13-slim-trixie
FROM ${BASE_IMAGE}
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY fleet ./fleet
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
ENTRYPOINT ["python", "-m"]
CMD ["fleet.ingest"]
