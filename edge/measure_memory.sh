#!/bin/bash
# 키오스크 영상이 나오는 동안 카메라, YOLO, OCR을 차례로 켜며 메모리를 잰다.
STEP=${STEP:-60}; LAST=${LAST:-600}; EVERY=${EVERY:-5}
PY=${PY:-$HOME/sb9-venv/bin/python}; MODEL=${MODEL:-$HOME/yolov8n_ncnn_model}
URL="http://127.0.0.1:8765"; OUT="$HOME/sb9-memory.txt"
IMG=${IMAGE:-}
[ -f "$IMG" ] && [ -x "$PY" ] && [ -d "$MODEL" ] || { echo "IMAGE(사진), PY(YOLO용 Python), MODEL(NCNN 모델) 경로를 확인해 주세요"; exit 1; }
curl -s -o /dev/null "$URL/api/health" || { echo "키오스크를 먼저 켜 주세요"; exit 1; }
CAM=; YOLO=; OCR=
trap 'kill $CAM $YOLO $OCR 2>/dev/null' EXIT
trap 'exit 130' INT TERM

watch_mem(){ # 이름 초
  local end=$((SECONDS+$2)) low=999999 high=0 swap=0 hot=0 u a s t
  while [ $SECONDS -lt $end ]; do
    read -r u a s < <(free -m | awk 'NR==2{u=$3;a=$7} NR==3{print u,a,$3}')
    t=$(vcgencmd measure_temp | grep -oE '[0-9]+' | head -1)
    [ "$u" -gt $high ] && high=$u; [ "$a" -lt $low ] && low=$a
    [ "$s" -gt $swap ] && swap=$s; [ "$t" -gt $hot ] && hot=$t
    sleep "$EVERY"
  done
  echo "$1 | 최대 사용 ${high}MB | 최소 남음 ${low}MB | 최대 스왑 ${swap}MB | 최고 ${hot}도" | tee -a "$OUT"
}
alive(){ kill -0 "$2" 2>/dev/null && echo "$1: 계속 실행됨" || echo "$1: 꺼짐"; }

date "+측정 시작 %F %T" | tee "$OUT"
watch_mem "1 화면+영상" "$STEP"
curl -sN -o /dev/null "$URL/api/preview.mjpg" & CAM=$!
watch_mem "2 +카메라" "$STEP"
"$PY" - "$MODEL" "$IMG" > "$HOME/sb9-yolo.log" 2>&1 <<'PY' & YOLO=$!
import sys, time
from ultralytics import YOLO
model = YOLO(sys.argv[1], task="detect")
while True:
    model.predict(sys.argv[2], imgsz=320, device="cpu", verbose=False)
    time.sleep(1)
PY
watch_mem "3 +YOLO" "$STEP"
( while :; do tesseract "$IMG" stdout -l eng --psm 6 >/dev/null 2>&1; sleep 1; done ) & OCR=$!
watch_mem "4 +OCR" "$STEP"
watch_mem "5 모두 켠 채 계속" "$LAST"
{ alive "카메라" "$CAM"; alive "YOLO" "$YOLO"; alive "OCR" "$OCR"
  curl -s -o /dev/null "$URL/api/health" && echo "키오스크 서버: 계속 실행됨" || echo "키오스크 서버: 꺼짐"
  pgrep -f sb-kiosk-chromium >/dev/null && echo "키오스크 화면: 계속 실행됨" || echo "키오스크 화면: 꺼짐"
  date "+측정 끝 %F %T"; } | tee -a "$OUT"
