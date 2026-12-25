# Isoko in a container (Labs 3 and 4 of the course).
#   docker build -t isoko .                         the image that runs Isoko
#   docker build --target test -t isoko-test .      the same base with the tests run inside it (never shipped)
# The base image is pinned by its digest: the same bytes on every machine, until we decide to move.
FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base
# A user without rights: a bug in Isoko cannot change the files of the container.
RUN useradd --uid 10001 isoko
WORKDIR /app
# The libraries change rarely: this slow step stays in the cache while the code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Built only with --target test: the test tools and the tests stay out of the image that runs Isoko.
FROM base AS test
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY . .
RUN python -m pytest -q -p no:cacheprovider

FROM base AS isoko
# The prices change once a month, the code every day: the code comes last.
COPY prices.csv .
COPY app.py isoko_core.py reports.py ./
USER isoko
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --start-interval=1s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
