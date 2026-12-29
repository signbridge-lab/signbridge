# 레포 루트에서 빌드한다: docker build -f motion/worker/Dockerfile -t signbridge-motion-worker .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MOTION_PACK_DIR=/data/motion_pack

WORKDIR /app
COPY shared/schemas/requirements.txt ./shared/schemas/requirements.txt
COPY motion/worker/requirements.txt ./motion/worker/requirements.txt
RUN python -m pip install --no-cache-dir -r motion/worker/requirements.txt

COPY shared/schemas/ ./shared/schemas/
COPY motion/worker/*.py ./motion/worker/

# 클립 폴더(build_pack.py 결과)는 이미지에 넣지 않고 실행할 때 /data/motion_pack에 읽기 전용으로 붙인다.
USER 10001:10001
EXPOSE 8001
CMD ["python", "-m", "uvicorn", "motion.worker.app:app", "--host", "0.0.0.0", "--port", "8001"]
