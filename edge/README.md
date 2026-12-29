# edge/ — 엣지·비전

- 담당: 이종연
- 하는 일: Raspberry Pi 4 카메라로 책 페이지 스캔, YOLO 글자 영역 검출(NCNN 추론), `input.raw` 전송
- 지침: [docs/guides/01-edge-vision.md](../docs/guides/01-edge-vision.md)
- 규칙: Pi에는 API 키를 두지 않는다. Kafka 접속 정보만.

## SB-9 YOLO 추론 속도 측정

Raspberry Pi 4의 CPU에서 같은 인쇄물 사진 한 장과 같은 YOLOv8n 가중치로 PyTorch, NCNN, ONNX Runtime을 비교했다. 각 설정은 5회 예열한 뒤 20회 측정했으며, 입력 크기는 320×320과 640×640으로 고정했다.

- `Inference only`는 모델 추론 시간의 평균이다.
- `Full prediction`은 메모리에 읽어 둔 이미지의 전처리, 추론, 후처리를 포함한 `predict()` 호출 시간의 평균이다. 카메라 촬영, OpenCV 원근 보정, 이미지 파일 읽기는 측정 전에 끝냈다.
- `FPS`는 `1000 / Full prediction(ms)`로 계산한 초당 처리 장수다.

### 준비

실측 환경은 Raspberry Pi 4, Debian 13 (64비트 ARM), Python 3.13.5이다. 아래 명령은 저장소 루트에서 시작한다. `IMAGE`에는 Pi에 있는 사진의 절대 경로를 넣고, 여섯 조건에서 같은 파일을 사용한다. 모델과 변환 파일은 홈 디렉터리 아래 작업 폴더에 둔다.

```bash
REPO_DIR="$PWD"
IMAGE="$HOME/20261216-115826_after.jpg"
mkdir -p "$HOME/sb9-benchmark"
cd "$HOME/sb9-benchmark"

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.16.0' torchvision
python -m pip install 'ultralytics==8.4.244' 'ncnn==1.0.20261020' 'pnnx==20260526' \
  'onnx==1.23.2' 'onnxruntime==1.32.0'
```

### PyTorch

Ultralytics는 `yolov8n.pt`가 없으면 첫 실행에 다운로드한다. 640용 파일에는 같은 가중치를 복사한다. 파일 이름을 구분해 320용과 640용 변환 결과를 각각 보관한다.

```bash
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n.pt --imgsz 320
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n.pt --imgsz 640
cp yolov8n.pt yolov8n_640.pt
```

### NCNN

각 크기로 변환된 모델 디렉터리를 `--model`에 넘긴다.

```bash
yolo export model=yolov8n.pt format=ncnn imgsz=320 device=cpu quantize=32
yolo export model=yolov8n_640.pt format=ncnn imgsz=640 device=cpu quantize=32
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n_ncnn_model --imgsz 320
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n_640_ncnn_model --imgsz 640
```

### ONNX Runtime

각 크기로 고정한 `.onnx` 파일을 넘겨 CPU에서 실행한다.

```bash
yolo export model=yolov8n.pt format=onnx imgsz=320 device=cpu dynamic=False simplify=False quantize=32
yolo export model=yolov8n_640.pt format=onnx imgsz=640 device=cpu dynamic=False simplify=False quantize=32
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n.onnx --imgsz 320
python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model yolov8n_640.onnx --imgsz 640
```

### Pi 4 실측 결과

| 실행 방식 | 입력 | 모델 추론 (ms/장) | 전체 예측 (ms/장) | FPS |
| --- | --- | ---: | ---: | ---: |
| PyTorch | 320×320 | 239.63 | 246.33 | 4.06 |
| PyTorch | 640×640 | 803.54 | 819.68 | 1.22 |
| NCNN | 320×320 | 116.72 | 124.67 | 8.02 |
| NCNN | 640×640 | 417.75 | 437.76 | 2.28 |
| ONNX Runtime | 320×320 | 135.65 | 148.49 | 6.73 |
| ONNX Runtime | 640×640 | 520.78 | 547.22 | 1.83 |

Pi 4에서는 여섯 조건 모두 전체 예측 기준 1 FPS를 넘었다. NCNN이 두 해상도에서 가장 빨랐고, 320×320에서 8.02 FPS를 기록했다. 이번 측정은 기본 YOLOv8n의 예측 속도 비교에 한정했다. 동화책 글자 영역 검출 정확도는 글자 검출용 모델로 별도 평가해야 한다.

## SB-9 Tesseract OCR 시간·정확도 측정

Pi 4에서 원근 보정한 시험 페이지 1장으로 Tesseract의 페이지당 처리 시간과 글자 오류율(CER)을 측정한다. 시험 페이지에는 `Line N: The quick brown fox jumps` 문장이 18줄 있다. 사진 파일은 저장소에 넣지 않는다.

### OCR 준비

```bash
sudo apt install -y tesseract-ocr tesseract-ocr-eng
tesseract --version
IMAGE="$HOME/20261216-115826_after.jpg"
```

`IMAGE`에는 Pi에 있는 사진의 절대 경로를 넣는다.

### 처리 시간

같은 사진으로 3회 실행하고 `real` 시간의 평균을 구한다. 프로그램 시작과 이미지 읽기 시간도 포함된다.

```bash
for i in 1 2 3; do time tesseract "$IMAGE" stdout -l eng --psm 6 >/dev/null; done
```

### 글자 오류율(CER)

CER은 OCR 결과를 정답과 똑같이 만드는 데 필요한 글자 삽입·삭제·교체 횟수를 정답 글자 수로 나눈 값이다. 공백과 줄바꿈도 글자로 센다.

```bash
tesseract "$IMAGE" stdout -l eng --psm 6 > ocr.txt
python3 - <<'PY'
answer = "\n".join(f"Line {i}: The quick brown fox jumps" for i in range(1, 19))
result = open("ocr.txt", encoding="utf-8").read().strip()

row = list(range(len(result) + 1))
for i, a in enumerate(answer, 1):
    new = [i]
    for j, b in enumerate(result, 1):
        new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (a != b)))
    row = new
print(f"CER {row[-1]}/{len(answer)} = {row[-1] / len(answer):.2%}")
PY
```

### OCR 실측 결과

2026-12-22에 Raspberry Pi 4 Model B(2GB), Tesseract 5.5.0, `-l eng --psm 6`으로 측정했다.

| 항목 | 결과 |
| --- | ---: |
| 1회 | 1.809초 |
| 2회 | 1.622초 |
| 3회 | 1.620초 |
| 평균 | 1.68초/페이지 |
| CER | 0.97% (6/620) |

페이지당 10초 이내 기준을 만족해 해상도·전처리·OCR 설정은 조정하지 않았다. 18줄의 문장은 모두 맞게 읽었고, 오류는 페이지에 없는 `|` 3개와 함께 들어간 공백 2개, 줄바꿈 1개다.

같은 문장이 반복되는 시험 페이지 1장으로 측정한 예비 결과다. 그림이 있는 페이지, 다양한 글꼴, 휘어진 페이지에서는 시간과 정확도가 달라질 수 있어 실제 동화책 페이지로 다시 측정해야 한다.
