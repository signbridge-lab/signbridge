# edge/ — 엣지·비전

- 담당: 이종연
- 하는 일: Raspberry Pi 3B 카메라로 책 페이지 스캔, YOLO 글자 영역 검출(NCNN 추론), `input.raw` 전송
- 지침: [docs/guides/01-edge-vision.md](../docs/guides/01-edge-vision.md)
- 규칙: Pi에는 API 키를 두지 않는다. Kafka 접속 정보만.

## SB-9 YOLO 추론 속도 측정

Raspberry Pi 4의 CPU에서 같은 인쇄물 사진 한 장과 같은 YOLOv8n 가중치로 PyTorch, NCNN, ONNX Runtime을 비교했다. 각 설정은 5회 예열한 뒤 20회 측정했으며, 입력 크기는 320×320과 640×640으로 고정했다.

- `Inference only`는 모델 추론 시간의 평균이다.
- `Full prediction`은 메모리에 읽어 둔 이미지의 전처리, 추론, 후처리를 포함한 `predict()` 호출 시간의 평균이다. 카메라 촬영, OpenCV 원근 보정, 이미지 파일 읽기는 측정 전에 끝냈다.
- `FPS`는 `1000 / Full prediction(ms)`로 계산한 초당 처리 장수다.

### 준비

실측 환경은 Raspberry Pi 4, Debian 13 (64비트 ARM), Python 3.13.5이다. Pi 3B 성능은 별도 측정이 필요하다. 아래 명령은 저장소 루트에서 시작한다. `IMAGE`에는 Pi에 있는 사진의 절대 경로를 넣고, 여섯 조건에서 같은 파일을 사용한다. 모델과 변환 파일은 홈 디렉터리 아래 작업 폴더에 둔다.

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
