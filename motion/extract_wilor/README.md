# motion/extract_wilor/ — WiLoR로 손 키포인트 뽑기

MediaPipe Holistic은 손을 자주 놓친다. 손만 [WiLoR](https://github.com/rolpotamias/WiLoR)로 뽑고,
몸·얼굴·표정은 MediaPipe 그대로 써서 **같은 형식의 Parquet**로 합친다.

> 모션 DB와 학습 데이터는 WiLoR 손으로 만들 예정이고, 아바타에 입혀 본 뒤 다시 확인한다.
> MediaPipe 추출(`spark/extract_keypoints.py`)은 그대로 두고, 그 결과에 WiLoR 손을 합친다.

| 파일 | 하는 일 | 실행 환경 |
| --- | --- | --- |
| `run_mediapipe_batches.py` | `spark/extract_keypoints.py`를 단어 묶음으로 나눠 돌린다(이어서 하기, 여러 개 동시에) | `motion/requirements.txt` |
| `run_wilor.py` | 영상 프레임마다 WiLoR 손 21점을 뽑아 영상 하나당 npz 하나로 저장 | WiLoR용 가상환경(아래) |
| `merge_wilor_hands.py` | MediaPipe Parquet의 손 열만 WiLoR 값으로 바꿔 새 폴더에 저장 | `motion/requirements.txt` |
| `requirements-wilor.txt` | WiLoR용 가상환경에 까는 패키지 | |

## 레포에 넣지 않는 것

- WiLoR 코드, WiLoR 모델 파일(`detector.pt`, `wilor_final.ckpt`), MANO 파일(`MANO_RIGHT.pkl`)
- 결과물: WiLoR npz, 합친 Parquet, 비교 영상
- 모두 레포 밖 데이터 폴더(예: `C:/signbridge-data/`)에 둔다. WiLoR 코드를 복사하거나 고쳐서 넣지도 않는다.

라이선스

| 대상 | 라이선스 | 지킬 것 |
| --- | --- | --- |
| WiLoR 코드·모델 | CC BY-NC-ND 4.0 | 비상업 용도만. 고친 것을 배포하지 않는다 |
| MANO 손 모델 | [MANO 라이선스](https://mano.is.tue.mpg.de/license.html) (비상업 연구용) | 각자 가입·동의하고 받는다. 파일을 남에게 주지 않는다 |
| 결과 키포인트 | 원본 영상의 라이선스를 따른다([motion/README.md](../README.md) 표) | ASL Citizen·WLASL에서 나온 값은 각자 PC에만 둔다 |

## 준비 (한 번만)

GPU(CUDA)가 있는 PC 기준이다. 확인한 환경: Windows 11, RTX 4070 SUPER 12GB, Python 3.10, torch 2.5.1+cu124.

```powershell
# 1) WiLoR 코드를 레포 밖에 받는다
cd C:/signbridge-data
git clone https://github.com/rolpotamias/WiLoR.git

# 2) WiLoR용 가상환경 (Python 3.10). motion/requirements.txt 환경과 따로 만든다.
py -3.10 -m venv C:/signbridge-data/wilor-venv
C:/signbridge-data/wilor-venv/Scripts/pip install torch==2.5.1 torchvision==0.20.1 --index-url https://download.pytorch.org/whl/cu124
C:/signbridge-data/wilor-venv/Scripts/pip install -r motion/extract_wilor/requirements-wilor.txt

# 3) WiLoR 모델 파일 2개 (약 2.6GB)
cd C:/signbridge-data/WiLoR
curl.exe -L -o pretrained_models/detector.pt https://huggingface.co/spaces/rolpotamias/WiLoR/resolve/main/pretrained_models/detector.pt
curl.exe -L -o pretrained_models/wilor_final.ckpt https://huggingface.co/spaces/rolpotamias/WiLoR/resolve/main/pretrained_models/wilor_final.ckpt
```

4) MANO 파일은 직접 받아야 한다(자동으로 받을 수 없다).
   1. [mano.is.tue.mpg.de](https://mano.is.tue.mpg.de)에서 Sign Up으로 가입하고 라이선스에 동의한다.
   2. Download에서 `mano_v1_2.zip`(Models & Code)을 받아 푼다.
   3. 그 안의 `mano_v1_2/models/MANO_RIGHT.pkl`을 `C:/signbridge-data/WiLoR/mano_data/` 폴더에 복사한다.

걸렸던 점

- 실제로는 `uv`로 깔았다. `uv`에서는 `chumpy`가 빌드할 때 pip을 찾기 때문에 `uv pip install pip` 뒤
  `--no-build-isolation`을 붙여야 깔린다. 위의 `pip` 명령은 같은 패키지 목록이지만 그대로 돌려 보지는 않았다.
- `dill`이 없으면 `detector.pt`를 읽다가 `No module named 'dill'`로 멈춘다(목록에 넣어 둠).
- WiLoR은 모델을 만들 때 화면 밖 렌더러(EGL)를 띄우는데 Windows에는 EGL이 없다. `run_wilor.py`가
  렌더러를 끄고 `PYOPENGL_PLATFORM=win32`로 바꿔 두므로 따로 할 일은 없다.
- torch 2.6 이상과 Python 3.11 이상은 확인하지 않았다.

## 실행 순서

영상 목록(manifest)은 `motion/data/build_manifest.py`가 만든 CSV다(gloss, dataset, video_id, path 열을 쓴다).

```powershell
# 1) MediaPipe로 몸·얼굴·표정·손 (motion/requirements.txt 환경).
#    영상이 적으면 spark/extract_keypoints.py를 바로 돌려도 된다. 결과 폴더 모양이 같다.
python motion/extract_wilor/run_mediapipe_batches.py --manifest C:/signbridge-data/manifests/all100_clean.csv `
  --model C:/signbridge-data/models/holistic_landmarker.task `
  --out C:/signbridge-data/keypoints/mediapipe --part 0/4      # 터미널 4개에서 0/4 ~ 3/4

# 2) WiLoR로 손 (WiLoR용 가상환경). 어느 폴더에서 돌려도 된다.
C:/signbridge-data/wilor-venv/Scripts/python motion/extract_wilor/run_wilor.py `
  --wilor-dir C:/signbridge-data/WiLoR --manifest C:/signbridge-data/manifests/all100_clean.csv `
  --out C:/signbridge-data/keypoints/wilor_raw --skip-existing --part 0/2   # 터미널 2개에서 0/2, 1/2

# 3) 합치기 (motion/requirements.txt 환경)
python motion/extract_wilor/merge_wilor_hands.py --manifest C:/signbridge-data/manifests/all100_clean.csv `
  --mediapipe C:/signbridge-data/keypoints/mediapipe --wilor C:/signbridge-data/keypoints/wilor_raw `
  --out C:/signbridge-data/keypoints/wilor_hands
```

- 1)과 2)는 서로 기다리지 않는다. 동시에 돌려도 된다.
- 중간에 멈추면 같은 명령을 다시 돌린다. 1)은 끝난 단어를, 2)는 `--skip-existing`으로 끝난 영상을 건너뛴다.
- 3)은 영상마다 두 결과의 프레임 번호와 영상 크기가 같은지 확인한다. 다르거나 파일이 없으면 멈추지 않고
  `_problems.csv`에 적는다. 다 끝나면 이 파일이 비어 있는지 본다.
- 3)의 `--out`은 `--mediapipe`와 다른 폴더로 준다. 같은 폴더를 주면 MediaPipe 원본이 덮어써지므로
  아무것도 쓰지 않고 멈춘다.
- 합친 Parquet은 MediaPipe 결과와 형식이 같아서 그 뒤 단계(수어 구간 자르기 `data/trim_segments.py`,
  클립 만들기 `worker/build_pack.py`)에 그대로 넣을 수 있다. 짧은 끊김을 메우는 `data/fill_gaps.py`와
  `worker/build_pack.py`에는 `--keep-misplaced`를 붙인다(아래 "알아 둘 점").

## 결과 형식

`wilor_hands/<단어>/<데이터셋>_<영상ID>.parquet`. 열 이름과 순서는 `spark/extract_keypoints.py` 결과와 같다.

| 열 | 값 |
| --- | --- |
| `left_hand`, `right_hand` | WiLoR. 21점 × (x, y, z). x, y는 화면 비율(0~1), z는 손목을 0으로 한 깊이(x와 같은 단위, 가까울수록 작다) |
| `left_hand_world`, `right_hand_world` | WiLoR 손 모양을 MediaPipe 몸의 손목에 붙인 값(미터). `pose_world` 손목(15, 16번) + (WiLoR 관절 − WiLoR 손목). 손 크기는 보정하지 않는다 |
| `left_missing`, `right_missing` | WiLoR이 그 손을 못 잡았으면 True (MediaPipe 손으로 채우지 않는다) |
| 나머지(`pose`, `pose_world`, `face`, `blendshapes`, `face_missing`, `time_ms` 등) | MediaPipe 값 그대로 |

- 점 순서는 MediaPipe 손 21점과 같다(손목, 엄지 4, 검지 4, 중지 4, 약지 4, 새끼 4).
- MediaPipe가 한 번도 못 잡은 손은 원래 열 형식이 `list<null>`이다. WiLoR 값이 들어가면 `list<double>`로 바뀐다.
- 어떤 방법으로 뽑았는지는 Parquet 메타데이터(`hand_source=wilor`)와 결과 폴더의 `_source.json`에 적힌다.
- `wilor_raw/*.npz`에는 WiLoR 원래 값이 있다: 픽셀 좌표(`kp2d`), 3D 관절(`kp3d`), 검출 점수(`conf`),
  손 상자(`bbox`), 카메라 값(`cam_t`, `focal`), 같은 쪽 손이 두 번 잡힌 프레임 표시(`dup_side`).
  손 순서는 [왼손, 오른손]이다.

## 측정 결과 (2026-12-29, RTX 4070 SUPER)

학습·평가 영상 3,490개(255,548프레임), 영상 전체에서 손이 잡힌 프레임 비율이다. 손을 내리고 있는
앞뒤 구간도 들어 있어서 100%가 될 수는 없다.

| 데이터셋 | 영상 | 왼손 WiLoR | 왼손 MediaPipe | 오른손 WiLoR | 오른손 MediaPipe |
| --- | --- | --- | --- | --- | --- |
| ASL Citizen | 2,736 | 35.5% | 27.2% | 45.1% | 33.9% |
| WLASL | 633 | 44.2% | 38.3% | 67.0% | 58.2% |
| PopSign | 121 | 10.4% | 10.6% | 43.1% | 36.9% |
| 전체 | 3,490 | 36.2% | 28.6% | 49.0% | 38.3% |

- WiLoR만 잡은 프레임은 왼손 8.3%, 오른손 10.8%이고, MediaPipe만 잡은 프레임은 0.7%, 0.2%다.
- 모션 DB 영상 100개의 수어 구간 안에서는 WiLoR이 MediaPipe가 놓친 손을 688번 더 잡았고, 반대는 27번이다.
  두 손이 한곳에 겹쳐 나온 프레임은 MediaPipe 147개, WiLoR 3개다.
- 속도: 혼자 돌리면 프레임당 0.02~0.05초, GPU 메모리 약 2.6GB. 3,490개 전체는 WiLoR 2개와
  MediaPipe 4개를 동시에 돌려 2시간 22분 걸렸다(MediaPipe는 43분).
- 합친 3,490개 파일 모두에서 손이 있는 프레임과 `*_missing` 표시가 맞고, world 손목이 `pose_world` 손목과 같았다.

## 알아 둘 점

- WiLoR도 드물게 왼손·오른손을 바꿔 잡는다(모션 DB 100개에서 확인한 것은 EAT, YOUR의 한두 프레임).
  한 손 수어에서 반대쪽 손이 한 프레임만 잡히는 일도 있다(SORRY).
- `motion/data/fill_gaps.py`의 "반대쪽 손 지우기" 규칙은 MediaPipe 손에 맞춘 것이다. WiLoR 손에 그대로
  쓰면 맞게 잡힌 손도 지운다(GROW, IN, NIGHT, HUG에서 확인. 모션 DB 100개의 수어 구간에서 24프레임,
  영상 15개). WiLoR 손에는 `--keep-misplaced`로 이 규칙을 끄고 쓴다.
  `python motion/data/fill_gaps.py <합친 폴더> --out <결과.csv> --keep-misplaced`,
  `python -m motion.worker.build_pack ... --keypoints <합친 폴더> --keep-misplaced`
- world 손목 위치는 MediaPipe 몸에 기대므로, MediaPipe가 팔을 잘못 잡은 프레임에서는 손 위치도 같이 틀린다.
- GPU에서만 확인했다(GPU가 없으면 CPU로 돌게 되어 있지만 돌려 보지 않았다). 추출은 미리 해 두는
  작업이고, 시연 때 돌리지 않는다.

## 테스트

```powershell
python -m pytest motion/tests/test_extract_wilor.py
```

합치는 규칙과 묶음 나누기를 영상·모델 없이 작은 표로 시험한다(WiLoR과 torch가 없어도 돈다).
