# edge/ — 엣지·비전

- 담당: 이종연
- 하는 일: Raspberry Pi 4 카메라로 책 페이지 스캔, YOLO 글자 영역 검출(NCNN 추론), OCR로 읽은 글자를 서버 API(HTTP)로 전송 (`input.raw` 발행은 서버)
- 지침: [docs/guides/01-edge-vision.md](../docs/guides/01-edge-vision.md)
- 규칙: Pi에는 서버 주소만 둔다. API 키와 Kafka 접속 정보는 두지 않는다.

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

## SB-9 기본 모델 INT8 속도 측정

같은 YOLOv8n 가중치를 INT8로 양자화하고, Pi 4에서 FP32와 속도를 비교했다. 입력은 320×320이고 측정 스크립트와 시험 사진은 위 속도 측정과 같다. 정확도와 메모리는 글자 검출용 모델을 학습한 뒤 비교한다(SB-12).

### INT8 변환

NCNN 변환 도구는 x86 리눅스용 배포 파일을 쓰므로, 변환은 Ubuntu 24.04 PC에서 하고 결과 파일만 Pi로 옮긴다. 위 준비 단계와 같은 버전의 패키지를 설치하고 `yolov8n.pt`가 있는 새 폴더에서 실행한다. ONNX INT8 변환은 같은 폴더의 `yolov8n.onnx`를 지우므로 INT8을 먼저 만든다.

```bash
yolo export model=yolov8n.pt format=onnx imgsz=320 device=cpu dynamic=False simplify=False quantize=8 data=coco8.yaml
yolo export model=yolov8n.pt format=onnx imgsz=320 device=cpu dynamic=False simplify=False quantize=32
yolo export model=yolov8n.pt format=ncnn imgsz=320 device=cpu quantize=32
```

NCNN은 FP32 모델을 만든 뒤 NCNN 도구로 양자화한다.

```bash
curl -LO https://github.com/Tencent/ncnn/releases/download/20261020/ncnn-20261020-ubuntu-2404.zip
curl -LO https://github.com/ultralytics/assets/releases/download/v0.0.0/coco8.zip
unzip -q ncnn-20261020-ubuntu-2404.zip
unzip -q coco8.zip
NCNN_BIN="$(dirname "$(find . -name ncnn2int8 -type f)")"
find coco8/images -name '*.jpg' > images.txt

mkdir yolov8n_int8_ncnn_model
cp yolov8n_ncnn_model/metadata.yaml yolov8n_int8_ncnn_model/
"$NCNN_BIN/ncnnoptimize" yolov8n_ncnn_model/model.ncnn.param yolov8n_ncnn_model/model.ncnn.bin opt.param opt.bin 0
"$NCNN_BIN/ncnn2table" opt.param opt.bin images.txt opt.table \
  mean=[0,0,0] norm=[0.003922,0.003922,0.003922] shape=[320,320,3] pixel=RGB thread=4 method=kl
"$NCNN_BIN/ncnn2int8" opt.param opt.bin \
  yolov8n_int8_ncnn_model/model.ncnn.param yolov8n_int8_ncnn_model/model.ncnn.bin opt.table
```

눈금을 정하는 데 쓴 보정 사진은 COCO8의 ONNX 4장, NCNN 8장뿐이다. 속도 비교용이며, 정확도를 비교할 때는 동화책 이미지를 충분히 넣어 다시 변환한다.

### 측정

`yolov8n_ncnn_model`, `yolov8n_int8_ncnn_model`, `yolov8n.onnx`, `yolov8n_int8.onnx`를 Pi의 한 폴더에 두고, 그 폴더에서 네 조건을 번갈아 2번 측정한다. `REPO_DIR`와 `IMAGE`는 위 준비 단계와 같다.

```bash
for round in 1 2; do
  for model in yolov8n_ncnn_model yolov8n_int8_ncnn_model yolov8n.onnx yolov8n_int8.onnx; do
    python "$REPO_DIR/edge/benchmark_yolo.py" "$IMAGE" --model "$model" --imgsz 320
    sleep 5
  done
done
```

### Pi 4 INT8 실측 결과

2026-12-30에 측정했다. 표의 시간은 두 번의 평균이고, FPS는 평균 전체 예측 시간으로 계산했다. 측정 중 온도는 33.1~42.8°C였다.

| 실행 방식 | 정밀도 | 모델 추론 (ms/장) | 전체 예측 1회 / 2회 (ms/장) | 전체 예측 평균 (ms/장) | FPS |
| --- | --- | ---: | ---: | ---: | ---: |
| NCNN | FP32 | 114.17 | 121.45 / 122.57 | 122.01 | 8.20 |
| NCNN | INT8 | 85.63 | 94.10 / 92.94 | 93.52 | 10.69 |
| ONNX Runtime | FP32 | 135.39 | 151.99 / 143.95 | 147.97 | 6.76 |
| ONNX Runtime | INT8 | 111.64 | 124.98 / 123.84 | 124.41 | 8.04 |

INT8은 전체 예측 시간을 NCNN에서 약 23%, ONNX Runtime에서 약 16% 줄였다. 네 조건 중 NCNN INT8이 10.69 FPS로 가장 빨랐다. INT8은 검출 정확도가 떨어질 수 있으므로, 독서대에 쓸 형식은 글자 검출용 모델의 정확도까지 비교한 뒤 정한다.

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

## SB-9 카메라·YOLO·OCR·키오스크 동시 실행 메모리 측정

Pi 4(2GB)에서 키오스크 화면, 카메라, YOLO, OCR을 차례로 켜며 메모리가 충분한지 확인한다. 키오스크는 Pi의 `~/kiosk`에 설치된 임시 HTML 화면이며 저장소에는 없다.

### 메모리 측정 방법

1. YOLO와 OCR은 위 절의 방법으로 설치하고, YOLOv8n NCNN 모델(320×320)을 준비한다.
2. Pi 화면에서 `수어 독서대`를 켜고 피노키오 영상을 재생한다.
3. SSH로 접속해 아래 명령을 실행한다. 경로는 Pi에 있는 파일에 맞춘다.

```bash
IMAGE="$HOME/20261216-115826_after.jpg" \
PY="$HOME/sb9-venv/bin/python" \
MODEL="$HOME/yolov8n_ncnn_model" \
bash edge/measure_memory.sh
```

4. 약 14분 동안 1~2분마다 `다음 쪽`을 눌러 영상을 계속 재생한다. 2분 동안 누르지 않으면 대기 화면으로 돌아간다.

1~4단계는 1분씩, 모두 켠 5단계는 10분 동안 5초 간격으로 잰다. 카메라는 키오스크 서버의 미리보기로 켠다. YOLO와 OCR은 저장된 시험 사진 1장을 처리하고 1초 쉬는 일을 반복한다. 결과는 `~/sb9-memory.txt`에도 저장된다.

### 메모리 실측 결과

2026-12-29에 Raspberry Pi 4 Model B(2GB, zram 스왑 1.8GB)에서 측정했다. 피노키오 영상은 480×480, 30fps(H.264)다.

| 단계 | 최대 사용 | 최소 남음 | 최대 스왑 | 최고 온도 |
| --- | ---: | ---: | ---: | ---: |
| 1 화면+영상 | 976MB | 867MB | 53MB | 46°C |
| 2 +카메라 | 1,063MB | 780MB | 53MB | 50°C |
| 3 +YOLO | 1,082MB | 761MB | 421MB | 55°C |
| 4 +OCR | 1,014MB | 829MB | 470MB | 62°C |
| 5 모두 켠 채 10분 | 1,064MB | 780MB | 483MB | 73°C |

10분 동안 카메라, YOLO, OCR, 키오스크 서버와 화면이 모두 종료되지 않았다. 눈으로 확인했을 때 영상 끊김이나 버튼 반응 지연도 없었다. 측정 뒤 `vcgencmd get_throttled`는 `0x0`으로, 발열이나 전압 부족에 따른 속도 제한 기록이 없었다.

YOLO를 켤 때 스왑이 368MB 늘었지만, 모두 켠 10분 동안에는 13MB만 더 늘었다. 이 조건에서는 메모리가 부족하지 않아 영상 해상도나 애니메이션을 조정하지 않았다.

카메라 영상을 YOLO와 OCR에 연결하지 않고 따로 실행한 결과다. YOLO는 글자 검출용으로 학습하지 않은 기본 모델을 썼다. Expo 앱 웹 빌드로 바꾸거나 글자 검출용 모델을 넣으면 다시 측정해야 한다.

## SB-10 YOLO 학습 이미지 준비

영어 동화책 17권(글자가 있는 쪽 301쪽)에서 1차로 210쪽을 골라 라벨링했다. 책 PDF, 이미지, 라벨은 저장소에 올리지 않는다.

| 묶음 | 책 | 쪽 | 박스 |
| --- | --- | --- | --- |
| 학습 `train` | 13권 | 140 | 209 |
| 검증 `val` | 2권 | 37 | 40 |
| 시험 `test` | 2권 | 33 | 34 |

같은 책이 여러 묶음에 섞이지 않도록 책 단위로 나눴다. 시험 33쪽은 인쇄해 독서대에서 촬영한 사진으로 최종 측정한다.

### 사용한 책

요즘 책 8권은 Book Dash가 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)으로 공개했다. 그림이나 글을 발표 자료·영상에 쓸 때도 제목, 작가, 출처, 이용 조건, 바꾼 내용을 함께 적는다.

| 묶음 | 제목 | 글 | 그림 | 디자인 |
| --- | --- | --- | --- | --- |
| 학습 | [Miss Tiny Chef](https://bookdash.org/books/miss-tiny-chef/) | Linda Nabasa | Raymond Diby | Ruramai Musekiwa |
| 학습 | [Ann-Nem-Oh-Nee finds Adventure](https://bookdash.org/books/ann-nem-oh-nee-finds-adventure/) | Matthew Griffiths | Jessica Bosworth Smith | Lauren Nel |
| 학습 | [Sindiwe and the Fireflies](https://bookdash.org/books/sindiwe-and-the-fireflies/) | Cheréne Pienaar | Jano Strydom | Tess Gadd |
| 학습 | [Miss Helen's Magical World](https://bookdash.org/books/miss-helens-magical-world/) | Jacqui L'Ange | Wendy Morison | Nadene Kriel |
| 학습 | [Dance, Khuzwayo, dance!](https://bookdash.org/books/dance-khuzwayo-dance/) | Fiske Serah Nyirongo | Jess Jardim-Wedepohl | Job Mubinya |
| 학습 | [Shongololo's shoes](https://bookdash.org/books/shongololos-shoes/) | Jacqui L'Ange | Megan Lötter | Marteli Kleyn |
| 검증 | [The Lion who Wouldn't Try](https://bookdash.org/books/the-lion-who-wouldnt-try/) | Liza Esterhuyse | Andre Kieswetter | Nick Mulgrew |
| 시험 | [Sindi and the Moon](https://bookdash.org/books/sindi-and-the-moon/) | Zanele Dlamini | Wesley van Eeden | Thokozani Mkhize |

옛날 책 9권은 미국 의회도서관이 퍼블릭 도메인이며 자유롭게 쓸 수 있다고 안내한 [Children's Book Selections](https://www.loc.gov/collections/childrens-book-selections/)에서 받았다(미국 기준). 출처는 "Library of Congress, Rare Book and Special Collections Division"으로 적는다.

| 묶음 | 제목 | 작가 | 펴낸 해 |
| --- | --- | --- | --- |
| 학습 | [The Baby's Own Aesop](https://www.loc.gov/item/04017584/) | Walter Crane (원작 Aesop) | 1887 |
| 학습 | [London Town](https://www.loc.gov/item/16007202/) | Felix Leigh, Thomas Crane, Ellen Elizabeth Houghton | 1883 |
| 학습 | [The Slant Book](https://www.loc.gov/item/10025818/) | Peter Newell | 1910 |
| 학습 | [King Winter](https://www.loc.gov/item/85116226/) | Gustav W. Seitz (그림·발행) | 1859년경 |
| 학습 | [Red Riding Hood](https://www.loc.gov/item/78315528/) | Lydia L. A. Very | 1863 |
| 학습 | [The Story of the Three Little Pigs](https://www.loc.gov/item/84181093/) | L. Leslie Brooke (그림) | 1904 |
| 학습 | [Denslow's Humpty Dumpty](https://www.loc.gov/item/82196775/) | W. W. Denslow | 1903 |
| 검증 | [The Tale of Mrs. Tiggy-Winkle](https://www.loc.gov/item/05032528/) | Beatrix Potter | 1905 |
| 시험 | [Yankee Doodle: An Old Friend in a New Dress](https://www.loc.gov/item/17009676/) | Howard Pyle | 1881 |

바꾼 내용(17권 공통): PDF에서 고른 쪽을 이미지로 저장했다. 학습·검증용은 펼침면을 나누고 크기를 줄인 뒤 책상 배경, 기울기, 원근, 휨, 그림자, 밝기·대비·색, 흐림, 잡음을 넣었다.

### 라벨링 규칙

- 클래스는 `text` 하나이고, 이어서 읽는 글 덩어리마다 박스를 하나 친다.
- 포함: 이야기 본문, 곧은 제목, 말풍선과 등장인물의 말
- 제외: 간판처럼 그림에 들어 있는 글자, 쪽 번호, 서명, 도서관 도장
- 글 사이에 빈 줄만 있으면 하나로, 장식 선이나 그림이 있거나 옆으로 어긋나 있으면 나눈다.
- 큰 첫 글자는 본문에 포함한다. 본문을 둥글게 감싸는 제목은 따로 뺄 수 없으면 본문과 함께 묶는다.

### 이미지 변형

`augment_pages.py`가 책상 배경, 기울기, 원근, 책장 휨, 그림자, 밝기·대비·색, 흐림, 잡음을 넣고 박스를 같은 변환으로 옮긴다. 휨은 열 장 중 일곱 장쯤에 넣고, 책등 쪽이 볼록하게 솟아 글자가 좁아지고 어두워지는 모양을 흉내 낸다. 펼침면은 한 쪽씩 나눈다. 기울기는 0~3도 50%, 3~8도 35%, 8~15도 15%다. 글자가 없는 쪽은 한 장씩만 넣고, `test`는 만들지 않는다.

```bash
python -m pip install opencv-python-headless numpy
python edge/augment_pages.py <라벨링한 YOLO 폴더> <새 결과 폴더>
```

기본값은 글자가 있는 쪽마다 학습 8장, 검증 2장이다. `--train-copies`, `--val-copies`로 바꾸고, `--seed`가 같으면 같은 이미지가 나온다. 학습할 때는 글자가 거울처럼 뒤집히지 않도록 Ultralytics에 `fliplr=0`을 준다.

```bash
python -m pip install pytest
python -m pytest edge/tests
```
