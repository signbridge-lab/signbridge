FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . ./server/

# 렌더러가 올린 영상을 두는 곳. 서버 사용자가 쓸 수 있어야 한다.
ENV SIGNBRIDGE_SIGN_VIDEO_DIR=/data/sign-videos
RUN install -d -o 10001 -g 10001 /data/sign-videos

USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000"]
