FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY shared/schemas/requirements.txt ./shared/schemas/requirements.txt
COPY pipeline/requirements.txt ./pipeline/requirements.txt
RUN python -m pip install --no-cache-dir -r pipeline/requirements.txt

COPY shared/schemas/ ./shared/schemas/
COPY server/__init__.py server/text_normalization.py ./server/
COPY pipeline/*.py ./pipeline/

USER 10001:10001
CMD ["python", "-m", "pipeline.normalization_worker"]
