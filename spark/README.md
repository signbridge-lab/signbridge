# spark/ — Spark

- 담당: 황유민
- 하는 일: MediaPipe 키포인트 추출 Spark 배치 전처리
- 지침: [docs/guides/04-motion-ml.md](../docs/guides/04-motion-ml.md)
- 규칙: 원본 데이터셋 영상은 커밋하지 않는다. 다운로드 스크립트만. 영상·Parquet·모델 파일은 레포 밖 데이터 폴더에 둔다(`.gitignore`로 막아 둠).

## 키포인트 추출 (`extract_keypoints.py`)

영상 목록(manifest CSV)의 영상마다 MediaPipe Holistic으로 몸 33점, 양손 21점씩, 얼굴 478점, 표정 수치 52개를 프레임별로 뽑아
영상 하나당 Parquet 파일 하나로 저장한다. 3D 좌표(world landmarks)도 함께 저장하고, 손·얼굴이 안 잡힌 프레임은 표시해 둔다.

- `--engine spark`: Spark 로컬 모드(파티션마다 MediaPipe 모델 1회 로드). 기본 `--master`는
  `local[코어 절반,2]`(16코어면 `local[8,2]`): 동시에 코어 절반만 쓰고, 작업이 실패하면 한 번 더 시도한다.
  코어를 다 쓰면(`local[*]`) Windows에서 늦게 뜬 Python 워커가 시간 안에 Spark에 접속하지 못해
  `Python worker failed to connect back`으로 작업 전체가 멈춘다(#72). PC가 한가할 때 처리 시간을
  잴 때만 `--master "local[*]"`로 바꿔 쓴다.
- `--engine single`: 한 프로세스에서 차례로 처리(Spark와 처리 시간 비교용)
- 프레임 간격은 `--target-fps`(기본 30)에 맞춘다. 원본이 더 빠르면 0, 1/30, 2/30초… 목표 시각마다 가장
  가까운 원본 프레임을 하나씩 남긴다(50·100·120fps 모두 초당 30장). 원본이 30fps 이하면 전부 남긴다.
  프레임을 새로 만들거나 복사하지 않는다.
- `fps` 열은 실제로 남긴 속도(원본이 더 빠르면 30, 아니면 원본 fps), `time_ms` 열은 그 프레임의 원본 영상 속
  실제 시각이다. 재생·리샘플링은 `time_ms`를 기준으로 한다(목표 시각과 최대 원본 반 프레임 간격만큼 차이 날 수 있다).
- 긴 변이 1280px보다 큰 영상은 줄여서 넣는다(좌표는 0~1 비율이라 값이 그대로다).
- 좌표 정규화(어깨 기준)와 관절 순서는 12/19~1/1에 김형준과 확정한다. 지금은 MediaPipe 원본 값 그대로 저장한다.

### 준비

1. 패키지: `pip install -r motion/requirements.txt` (PySpark용 Java 17 필요)
2. MediaPipe 모델: [holistic_landmarker.task](https://ai.google.dev/edge/mediapipe/solutions/vision/holistic_landmarker)를 레포 밖(예: `C:/signbridge-data/models/`)에 받는다.
3. 영상 목록: `motion/data/build_manifest.py`로 만든다([motion/README.md](../motion/README.md)).

### 실행

```powershell
python spark/extract_keypoints.py --manifest C:/signbridge-data/manifests/test5.csv `
  --model C:/signbridge-data/models/holistic_landmarker.task `
  --out C:/signbridge-data/keypoints/test5 --engine spark
```

결과
- `<out>/<GLOSS>/<dataset>_<video_id>.parquet`: 프레임 한 줄씩. 열은 `frame`, `time_ms`, `pose`, `pose_world`,
  `left_hand`, `right_hand`, `left_hand_world`, `right_hand_world`, `face`, `blendshapes`,
  `left_missing`, `right_missing`, `face_missing`와 영상 정보(`gloss`, `dataset`, `video_id`, `signer`, `split`, `role`, `src_fps`, `fps`, `width`, `height`)
- `<out>/blendshape_names.txt`: 표정 수치 52개의 이름(MediaPipe 순서)
- `<out>/_summary_<engine>.csv`: 영상별 프레임 수, 손·얼굴 인식 실패 프레임 수, 처리 시간

### 테스트

```powershell
python -m pytest spark/tests
```
