FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Dependencies first so code edits don't bust the pip layer.
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . \
 && useradd --create-home --uid 10001 mediaid

COPY evals ./evals
USER mediaid

ENTRYPOINT ["python"]
CMD ["-m", "mediaid", "--help"]
