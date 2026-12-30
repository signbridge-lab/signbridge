# motion/ — 모션

- 담당: 황유민
- 하는 일: 모션 DB와 모션 워커(글로스 → 키포인트 시퀀스)
- 지침: [docs/guides/04-motion-ml.md](../docs/guides/04-motion-ml.md)
- 규칙: 프레임별 키포인트는 Redis `motion:<trace_id>`에 두고 메시지에는 키만.
- 영상·Parquet·모델 파일은 레포에 넣지 않는다(`.gitignore`로 막아 둠). 개발 환경: `pip install -r motion/requirements.txt`
- 손은 WiLoR로 뽑아 MediaPipe 결과에 합칠 예정이다(아바타에 입혀 본 뒤 다시 확인): [extract_wilor/README.md](extract_wilor/README.md)

## 데이터 출처 (팀 결정 전 제안안)

단어당 학습·평가 영상 30~40개를 ASL Citizen → WLASL → PopSign ASL 순서로 채운다. 모션 DB 영상은 단어당 1개이고,
인식 모델 학습·평가에는 쓰지 않는다(자동 채점 점수가 부풀려지지 않게).

| 데이터셋 | 라이선스·주의 | 쓰는 곳 |
| --- | --- | --- |
| ASL Citizen | Microsoft Research 라이선스. 공유 금지(각자 받음), 프로젝트 종료 후 삭제 | 모션 DB(기준 수어자 P52), 학습·평가 |
| WLASL | 연구용(C-UDA). 유튜브 출처 영상은 연구용으로 개인 PC에서만 받아 쓰고, 레포·팀 드라이브에 올리지 않는다 | 학습·평가, SAY·SKY 모션 DB |
| PopSign ASL v2.1 | CC BY 4.0 (Georgia Tech). 셀카 화면이라 모션 DB에는 쓰지 않는다 | 한 손 수어 24개 단어 학습·평가 보충 (아래 품질 정리) |

## 영상 목록 만들기 (`data/build_manifest.py`)

단어별 출처 표 [`data/vocab_sources.csv`](data/vocab_sources.csv)(gloss, clip, motion_db, wlasl,
citizen_train/val/test, popsign_train/val/test, 데이터셋별 영상 개수만 담음)에 맞춰
키포인트 추출에 쓸 영상 목록을 만든다. 표와 개수가 다르면 경고하고, `--strict`면 실패한다.
`clip` 열은 데이터셋이 같은 손짓을 다른 이름으로 부르는 단어에만 적는다(I=ME, REAL=TRUE,
WAKE-UP=AWAKE, SHINE=SHINY, 모두 ASL Citizen). ASL Citizen 영상의 원래 이름(`asllex_entry`)이
글로스나 `clip`과 다르면 잘못 분류된 영상으로 보고 같은 방식으로 경고·실패한다.
표의 단어는 [`llm/vocab/vocab_100.csv`](../llm/vocab/vocab_100.csv)와 같아야 한다(테스트로 확인).
`change` 열에는 단어 교체·출처 조정 이유를 적는다(예: WOMAN은 원고의 fairy를 대신하는 단어, #67).

```powershell
python motion/data/build_manifest.py --data C:/signbridge-data `
  --words HAPPY,SAD,BOOK,FISH,SKY --out C:/signbridge-data/manifests/test5.csv --strict
```

같은 폴더의 품질 정리 목록 3개도 읽는다(아래 "손 인식 품질로 영상 정리"). 같은 데이터셋에서 한 수어자의
학습·평가 영상이 여러 split에 나뉘면 `--strict` 없이도 실패하고 목록을 쓰지 않는다.

목록 열: `gloss`, `dataset`(asl_citizen·wlasl·popsign), `video_id`, `signer`, `split`(train·val·test),
`role`(motion_db·train_eval), `path`. 목록에는 PC마다 다른 경로가 들어가므로 레포에 넣지 않는다.
모션 DB 영상의 `split`은 원본 데이터셋 값 그대로라 `train`일 수 있다. 학습·평가 코드는
`split`만 보지 말고 반드시 `role == "train_eval"`로 먼저 거른다.

### 데이터셋별 입력 manifest

`--data` 폴더에는 데이터셋마다 받은 영상 목록(manifest)이 있어야 한다. 아래 열은 꼭 있어야 한다.

| 파일 | 꼭 있어야 하는 열 |
| --- | --- |
| `asl-citizen/videos/manifest.csv` | `gloss`, `asllex_entry`, `split`, `participant`, `use`, `file`, `path` |
| `wlasl/videos/manifest.csv`, `manifest_youtube.csv` | `gloss`, `video_id`, `signer_id`, `split`, `path` |
| `popsign/<폴더>/<split>/<파일>` | manifest 대신 `data/popsign_picks.csv`에 적힌 영상 파일이 있어야 한다 |

- `asllex_entry`는 그 영상의 ASL-LEX 항목 이름이다(예: `me`, `eat_1`). ASL Citizen의
  `splits/*.csv`에 있는 `ASL-LEX Code`를 ASL-LEX 표의 항목과 맞춰서 얻는다. #77부터
  `build_manifest.py`가 이 열을 읽으므로, 열이 없는 manifest로 돌리면 `KeyError`로 멈춘다.
- 지금 쓰는 ASL Citizen manifest는 처음 만들 때부터 이 열이 있어서 새로 만들 필요가 없다.

### 데이터셋 준비 (manifest 만들기)

새 PC에서는 아래 순서로 영상을 받고 manifest를 만든 뒤 `build_manifest.py`를 돌린다.
모두 `--data` 폴더(예: `C:/signbridge-data`)에 쓰고, 이미 받은 영상은 다시 받지 않는다.

| 데이터셋 | 미리 받아 둘 것 | 스크립트 |
| --- | --- | --- |
| ASL Citizen | `asl-citizen/ASL_Citizen.zip`(라이선스 동의 후 각자 받음), 그 안의 `splits/` 폴더를 `asl-citizen/ASL_Citizen/splits/`에 풀어 둠, ASL-LEX 2.0 항목 표 `asllex/signdata-11-5-20.csv` | `prepare_asl_citizen.py` |
| WLASL | `wlasl/WLASL_v0.3.json` (github.com/dxli94/WLASL) | `check_wlasl_links.py` → `download_wlasl.py` → `clip_wlasl_youtube.py` |
| PopSign | 없음 (스크립트가 받음) | `download_popsign.py` |

```powershell
python motion/data/prepare_asl_citizen.py --data C:/signbridge-data
python motion/data/check_wlasl_links.py C:/signbridge-data/wlasl/WLASL_v0.3.json --out C:/signbridge-data/wlasl/link_check_100.csv
python motion/data/download_wlasl.py --links C:/signbridge-data/wlasl/link_check_100.csv --out C:/signbridge-data/wlasl/videos
python motion/data/clip_wlasl_youtube.py C:/signbridge-data/wlasl --write-urls
# 유튜브 약관상 연구용·개인 PC에서만 받는다. 레포·팀 드라이브에 올리거나 재배포하지 않는다.
# C:/signbridge-data/wlasl/youtube_raw 폴더에서 (yt-dlp, node 필요)
yt-dlp --no-playlist --js-runtimes node -f "bv*[ext=mp4][vcodec^=avc1][height<=720]/bv*[ext=mp4][height<=720]/b[ext=mp4]/b" `
  -o "%(id)s.%(ext)s" --download-archive archive.txt --sleep-requests 1 --sleep-interval 1 --ignore-errors -a urls.txt
python motion/data/clip_wlasl_youtube.py C:/signbridge-data/wlasl
python motion/data/download_popsign.py --data C:/signbridge-data
```

- ASL Citizen: 글로스 → ASL-LEX 항목 → ASL Citizen 영상 순서로 맞춘다. 출처 표에 `clip`이 있으면 그 이름으로
  찾는다(I → `me`). 단어별 개수가 출처 표와 다르면 아무것도 쓰지 않고 실패한다.
- WLASL: 링크 확인 결과는 실행할 때마다 달라질 수 있다(사이트가 닫히거나 영상이 내려감). 그러면 출처 표
  개수와 달라져 `build_manifest.py --strict`가 실패하니, 차이를 보고 표를 고칠지 정한다.
- 유튜브 영상: 연구용으로 개인 PC에서만 받아 쓰고 레포·팀 드라이브에 올리지 않는다(위 라이선스 표).
  구간을 잘라 낸 뒤 `youtube_raw/`의 원본은 지운다(다시 실행해도 자른 영상은 그대로 쓴다).
- PopSign: `data/popsign_picks.csv`에 적힌 영상만 받는다. `--dry-run`이면 받을 파일만 보여 준다.

### 손 인식 품질로 영상 정리 (`data/check_quality.py`, #96)

100단어 영상의 키포인트를 모두 뽑아(`spark/extract_keypoints.py`) 영상마다 손 인식 품질을 보고,
학습·평가에 쓸 영상을 정리했다. 결과는 아래 세 목록으로 레포에 두고, `build_manifest.py`가 읽는다.
목록에는 영상 ID만 있고 경로나 영상은 없다.

| 파일 | 내용 |
| --- | --- |
| `data/exclude_videos.csv` | 학습·평가에서 빼는 ASL Citizen·WLASL 영상 (dataset, video_id, gloss, 품질 수치) |
| `data/popsign_picks.csv` | 쓸 PopSign 영상 (gloss, folder, split, file) |
| `data/wlasl_signer_split.csv` | WLASL 수어자별 split (signer, split) |

품질 수치 (영상마다, 손이 하나라도 잡히면 "손 있음")
- `in_span`: 첫 손 프레임 ~ 마지막 손 프레임 구간에서 손이 잡힌 비율. 앞뒤 손 내린 구간은 보지 않는다.
- `max_gap`: 그 구간 안에서 손을 연속으로 놓친 가장 긴 프레임 수 (30fps)
- `hand_frames`: 손이 잡힌 프레임 수

정한 규칙
- 뺄 영상: `in_span < 0.8` 이면서 `max_gap > 8`(0.3초 넘게 놓침), 또는 `hand_frames < 10`.
  짧게 끊긴 영상은 남기고 키포인트 보간으로 메운다(다음 작업).
- ASL Citizen·WLASL은 이미 모든 영상을 쓰고 있어 빼기만 한다. 모자란 단어는 PopSign으로 채운다.
- PopSign은 **한 손 수어 단어에만** 쓴다. 휴대폰을 든 셀카라 한 손만 나와서, 두 손 수어는 동작이 다르다.
  후보 영상의 키포인트를 먼저 뽑아 `in_span >= 0.8` 이면서 `hand_frames >= 20`인 것만, 수어자가 몰리지 않게 골랐다.
  고른 영상은 기준 영상과 나란히 놓고 같은 동작인지 눈으로 확인했다.
- WLASL의 원래 split은 영상 기준이라 같은 수어자가 train과 test에 함께 있었다. 수어자 기준으로 다시 나눴다
  (train 0.64, val 0.18, test 0.18 목표, 모든 단어 val 3개·test 7개 이상). ASL Citizen·PopSign은 원래 수어자 기준이다.
- 모션 DB 영상은 품질 정리 대상이 아니다(학습·평가에 쓰지 않음).

결과: 학습·평가 3,635 → 3,490개, 단어당 평균 34.9개(최소 COME 24개). 30개 미만인 COME·WOMAN·I·HIS·TOY·DONKEY는
학습 뒤 단어별 정확도를 따로 확인한다.

```powershell
# 키포인트를 다시 뽑았을 때 품질 표와 제외 목록 다시 만들기
python motion/data/check_quality.py C:/signbridge-data/keypoints/all100 `
  --out C:/signbridge-data/keypoints/all100_quality.csv --exclude-out motion/data/exclude_videos.csv
```

모션 DB인지는 키포인트 파일의 `role` 열로 구분한다. 제외 목록을 다시 만들 때는 제외하기 전 모든 후보 영상의
키포인트가 있는 폴더를 준다(이미 뺀 영상의 키포인트가 없으면 그 영상은 목록에서 빠진다).

### 영상 앞뒤 자르기 (`data/trim_segments.py`)

영상 앞뒤에는 손을 내리고 쉬는 구간이 있다. 모션 DB에서 단어 동작을 이어 붙일 때와 인식 모델을 학습할 때
그 구간을 빼려고, 영상마다 쓸 구간(시작·끝 프레임)을 CSV로 적어 둔다. 영상과 Parquet은 바꾸지 않는다.

규칙 (30fps 기준)
- 프레임마다 "수어 중"인지 본다. 손이 잡혔고 그 손의 손목이 기준선보다 위에 있으면 수어 중이다. 한 손만 그래도 된다.
- 기준선은 **어깨에서 어깨 너비의 1.1배 아래**다. 골반이 화면에 보이는 영상은 60여 개뿐이라 골반 대신 어깨 너비로 잰다.
  1.1은 골반이 보이는 WLASL 영상 59개에서 "어깨~골반의 0.8 지점"으로 자른 결과와 가장 비슷한 값이다.
  화면 좌표는 픽셀로 바꿔서 잰다(가로와 세로의 1이 다른 길이라서).
- 처음 수어 중인 프레임 ~ 마지막으로 수어 중인 프레임을 쓴다. 중간에 손이 잠깐 내려가거나 놓친 프레임,
  어깨보다 위로 올라간 손은 그대로 둔다.
- 수어 중이 아닌 프레임이 10개(0.33초) 넘게 이어지면 거기서 나누고, 수어 중인 프레임이 가장 많은 덩어리만 쓴다
  (손을 들었다 내리고 다시 든 영상).
- 동작이 잘리지 않게 앞뒤로 3프레임(0.1초)을 더 남긴다. 이 여유 프레임에는 손 키포인트가 없을 수 있다.
- 눈으로 보고 구간을 직접 정한 영상은 [`data/trim_overrides.csv`](data/trim_overrides.csv)에 적는다(`--overrides`).
  거기 적힌 영상 ID가 영상 목록(`--manifest`)에 없으면 경고를 낸다. 잘못 적은 줄은 적용되지 않고 자동 계산값이 쓰인다.

```powershell
python motion/data/trim_segments.py C:/signbridge-data/keypoints/all100 C:/signbridge-data/keypoints/popsign_cand `
  --manifest C:/signbridge-data/manifests/all100_clean.csv --role motion_db `
  --overrides motion/data/trim_overrides.csv --out C:/signbridge-data/manifests/motion_db_segments.csv
```

키포인트 폴더는 여러 개 줄 수 있고 앞 폴더부터 찾는다. `role`은 키포인트 파일이 아니라 `--manifest`의 값을 쓴다
(키포인트 파일의 값은 추출 당시 값이다).

결과 열: `gloss`, `dataset`, `video_id`, `role`, `frames`(전체 프레임 수), `start_frame`·`end_frame`(끝 프레임도 포함),
`start_ms`·`end_ms`(원본 영상 속 시각), `kept_frames`, `method`, `flags`.

| `method` | 뜻 |
| --- | --- |
| `auto` | 위 규칙으로 정함 |
| `manual` | `trim_overrides.csv`에 적힌 구간 |
| `hand_span` | 손목이 기준선 위로 올라온 적이 없어서 손이 처음~마지막으로 잡힌 구간을 씀 |
| `none` | 손이 한 번도 안 잡혀 구간이 없음 |

| `flags` (눈으로 확인할 영상) | 뜻 |
| --- | --- |
| `rest_gap` | 중간에 오래 쉬어서 덩어리가 나뉨. 고른 덩어리가 맞는지 본다 |
| `short` | 여유를 뺀 구간이 15프레임(0.5초)보다 짧음 |
| `barely_cut` | 영상의 90% 넘게 남음 |
| `no_raise`, `no_hand` | 위 `hand_span`, `none` |

결과 (키포인트 `all100`·`popsign_cand`, 목록 `all100_clean.csv`)

| | 영상 | 프레임 | 남은 프레임 | 확인할 영상 |
| --- | --- | --- | --- | --- |
| 모션 DB | 100 | 13,291 | 4,059 (31%), 단어당 29~64 | `barely_cut` 1 (SKY), 직접 지정 1 (FISH) |
| 학습·평가 | 3,490 | 255,548 | 139,983 (55%) | `barely_cut` 214, `short` 124, `rest_gap` 4 |

- ASL Citizen은 화면이 가슴 아래에서 끝나서(어깨에서 어깨 너비의 약 0.8배 아래) 손이 화면에 들어와 잡히는 때가
  곧 수어 시작이다. 그래서 기준선은 ASL Citizen 구간을 거의 바꾸지 않고(2,834개 중 6개), 쉬는 손까지 화면에 보이는
  WLASL에서 주로 쓰인다(635개 중 177개).
- `barely_cut`은 대부분 처음부터 수어 구간만 잘려 있는 WLASL·PopSign 영상이다.
- 구간 목록에는 영상 ID만 있지만, 키포인트를 다시 뽑으면 달라지므로 레포에 넣지 않고 데이터 폴더에 둔다.

### 짧은 끊김 보간 (`data/fill_gaps.py`)

손이 빠르게 움직이거나 가려지면 MediaPipe가 몇 프레임 동안 손을 놓친다. 그대로 두면 아바타 손이 그 순간
사라지고 인식 모델 입력에도 구멍이 나서, 앞뒤에 손이 잡힌 프레임이 있는 짧은 끊김만 메운다.
영상과 Parquet은 바꾸지 않는다. `fill_video()`가 메운 배열을 돌려주고(모션 워커의 클립을 만드는
`worker/build_pack.py`가 부른다), 스크립트를 실행하면 영상마다 무엇을 메웠고 무엇이 남았는지 CSV로 적는다.

규칙 (30fps 기준)
- 먼저 **엉뚱한 손에 잡힌 프레임을 놓친 것으로 바꾼다.** 한 손을 놓치면 MediaPipe가 가끔 그 손을 반대쪽 손 위에
  또 그린다. 손의 손목이 같은 쪽 몸(pose) 손목에서 손바닥 길이(손목~가운뎃손가락 뿌리)보다 멀고 반대쪽 몸 손목에
  더 가까우면 그렇게 본다. 그대로 두면 엉뚱한 위치에서 출발해 메우게 된다.
  MediaPipe 손에 맞춘 규칙이다. WiLoR로 뽑은 손([extract_wilor/](extract_wilor/README.md))에는 `--keep-misplaced`를
  줘서 이 단계를 끈다(두 손을 모으거나 엇갈리는 수어에서 맞게 잡힌 손이 지워진다).
- 손이 잡힌 프레임 사이에 끼어 있고, **그 앞뒤 프레임 사이가 350ms 이하**인 끊김만 메운다.
  30fps에서는 9프레임까지다(9프레임을 놓치면 앞뒤 사이가 333ms, 10프레임이면 367ms).
  프레임 수가 아니라 시간으로 재므로 fps가 낮거나 프레임이 건너뛴 영상에서도 같은 길이까지만 메운다.
  구간 맨 앞·맨 뒤처럼 한쪽에만 손이 있는 끊김과 더 긴 끊김은 그대로 둔다.
- 점 21개를 앞뒤 프레임 사이에서 시간(`time_ms`)에 비례해 직선으로 잇는다.
- 끊김이 4프레임 이상이면 손 위치가 몸의 손목을 따라가게 한다(손은 놓쳐도 몸의 손목은 계속 잡힌다).
  몸의 손목이 직선에서 벗어난 만큼 손 전체를 x, y로 옮긴다.
- 3D 손(`left_hand_world`·`right_hand_world`)도 같은 프레임을 지우고 같은 끊김을 직선으로 잇는다.
  3D 손은 손 가운데가 기준인 값이라 몸의 손목을 따라가게 하지 않는다.

```powershell
python motion/data/fill_gaps.py C:/signbridge-data/keypoints/all100 C:/signbridge-data/keypoints/popsign_cand `
  --segments C:/signbridge-data/manifests/motion_db_segments.csv --out C:/signbridge-data/manifests/motion_db_gaps.csv
```

`--segments`(위 `trim_segments.py`의 결과)를 주면 그 목록의 영상만, 수어 구간 안에서 센다. 메우기는 영상 전체에서
먼저 하고 구간을 자른다(구간 바로 앞에 잡힌 손도 출발점으로 쓴다).

결과 열: `left_hand_frames`·`right_hand_frames`(메운 뒤 손이 있는 프레임), `left_filled`·`right_filled`(메운 프레임),
`dropped`(엉뚱한 손에 잡혀 지운 프레임), `gaps_filled`·`longest_filled`·`longest_filled_ms`(메운 끊김 수와
가장 긴 것의 프레임 수·시간), `long_gaps`·`longest_left`·`longest_left_ms`(손을 든 채 350ms 넘게 놓쳐 남은 끊김),
`down_gaps`(손을 내린 채 놓친 긴 끊김), `edge_missing`(구간 가장자리에서 손이 없는 프레임), `flags`.
시간(ms)은 끊김 앞뒤의 손이 잡힌 프레임 사이를 잰 값이다.

| `flags` (눈으로 확인할 영상) | 뜻 |
| --- | --- |
| `long_gap` | 수어 구간 안에, 손을 든 채로 350ms보다 길게 놓친 끊김이 남아 있음 |

한 손 수어에서 안 쓰는 손은 표시하지 않는다. 구간 내내 안 잡힌 손은 끊김으로 세지 않고, 내린 채로 잠깐씩 잡혔다
사라진 손은 `down_gaps`로 따로 센다(끊긴 프레임의 절반 이상에서 몸의 손목이 기준선 아래).
클립을 만들 때(`worker/build_pack.py`)도 같은 끊김을 알린다.

메우는 방법은 잡힌 손을 일부러 가리고 맞혀 보는 시험으로 정했다(학습·평가 영상 5개 중 1개, 오차는 손바닥 길이의 배수, 중앙값).

| 가린 길이 | 직선 | 몸의 손목 따라가기 |
| --- | --- | --- |
| 1프레임 | 0.06 | 0.08 |
| 3프레임 | 0.11 | 0.12 |
| 5프레임 | 0.16 | 0.15 |
| 9프레임 | 0.25 | 0.19 |

결과 (키포인트 `all100`·`popsign_cand`, 수어 구간 안)

| | 영상 | 메운 끊김 | 메운 프레임 | 지운 프레임 | 확인할 영상 |
| --- | --- | --- | --- | --- | --- |
| 모션 DB | 100 | 92곳 (영상 44개, 가장 긴 것 7프레임·268ms) | 158 (손 프레임의 3.0%) | 98 (영상 27개) | `long_gap` 2 (BUY 15프레임·514ms, HELP 24프레임·834ms) |
| 학습·평가 | 3,490 | 6,034곳 (영상 2,287개, 가장 긴 것 349ms) | 12,501 (6.9%) | 3,044 (영상 778개) | `long_gap` 189 |

- 가린 손은 원래 잘 잡히던 프레임이라, 실제로 놓친 프레임(빠른 동작·가림)에서는 오차가 이보다 클 수 있다.
- 모션 DB의 HELP는 왼손 키포인트가 수어 내내 오른손 위에 겹쳐 잡혀 있어서, 지우고 나면 왼손이 거의 없다.
  BUY는 오른손을 15프레임(514ms) 놓친다. 두 영상은 모션 DB에 넣기 전에 다시 봐야 한다.
- 처음에는 프레임 수(9개 이하)로 쟀다. 그러면 학습·평가 영상 중 fps가 낮은 영상(12~25fps)에서 350ms 넘는 끊김
  30곳(최대 745ms)이 메워져서 시간 기준으로 바꿨다(학습·평가 `long_gap` 165 → 189). 모션 DB 클립 100개는
  두 기준의 결과가 같다.
- 350ms보다 긴 끊김과 한쪽 끝만 있는 끊김을 같은 단어의 다른 영상을 참고해 메워 본 시험이
  [`experiments/ref_fill/`](experiments/ref_fill/README.md)에 있다. 시험용이라 클립을 만들 때는 쓰지 않는다.

### 테스트

```powershell
python -m pytest motion/tests
```

`tests/test_ref_fill.py`(시험용 코드)는 `scipy`가 없으면 건너뛴다.

## 모션 워커 (`worker/`, 1차)

`sign.gloss` 메시지를 받아 단어별 키포인트를 이어 붙이고, Redis `motion:<trace_id>`에 저장한 뒤
키만 담은 `sign.motion`을 돌려준다. 1차 프로토타입은 HTTP로 부르고 1/25부터 Kafka 컨슈머가 같은 함수를 부른다.

> Redis에 넣는 형식, 빈 구간 길이, 지문자 처리는 **팀 합의 전 임시값**이다(#98). 스키마(`shared/schemas`)는 바꾸지 않았다.

| 파일 | 하는 일 | 나중에 바뀌는 것 |
| --- | --- | --- |
| `build_pack.py` | 모션 DB 영상의 Parquet에서 짧은 끊김을 메우고, 수어 구간만 자르고, 초당 30프레임 일정 간격으로 맞추고, 내보낼 좌표로 바꿔 클립 폴더(레포 밖)로 저장 | 보간·좌표 규칙이나 키포인트가 바뀌면 다시 돌린다 |
| `clips.py` | 글로스 이름으로 클립 읽기 | 모션 DB(PostgreSQL) 읽기로 교체 |
| `transform.py` | 어깨 기준 좌표(`shoulder-v1`) 계산. `build_pack.py`가 부른다 | 옛 값(`mediapipe-raw`)은 렌더러가 받지 않게 되면 지운다 |
| `concat.py` | 이어 붙이기, 단어 사이 빈 구간, 단어별 프레임 구간 | |
| `keystore.py` | Redis 저장 (JSON 문자열, 기본 24시간 보관) | |
| `service.py` | 검사 → 읽기 → 이어 붙이기 → 저장 → `sign.motion`. 실패는 `dead.letter` 모양으로 | |
| `app.py` | `POST /motion`, `GET /health` | Kafka 컨슈머 추가 |

### 실행

```powershell
# 1) 클립 폴더 만들기 (한 번). 구간 CSV는 trim_segments.py 결과이고 없으면 영상 전체를 쓴다.
python -m motion.worker.build_pack --manifest C:/signbridge-data/manifests/all100_clean.csv `
  --keypoints C:/signbridge-data/keypoints/all100 `
  --segments C:/signbridge-data/manifests/motion_db_segments.csv --out C:/signbridge-data/motion_pack

#    손을 놓친 짧은 끊김은 여기서 메운다(data/fill_gaps.py). 메우지 않으려면 --no-fill.
#    --keypoints가 WiLoR 손을 합친 폴더면 --keep-misplaced를 붙인다(엉뚱한 손 지우기를 끈다).
#    손을 든 채 350ms 넘게 놓친 끊김은 메우지 않고 "긴 끊김: BUY 오른손 514ms (프레임 47~61), 메우지 않음"처럼
#    알린다. 클립은 그대로 만들고 그 구간은 손이 비어 있다.
#    값은 어깨 기준 좌표(shoulder-v1)로 바꿔 넣는다. 옛 값이 필요하면 --coords mediapipe-raw (아래 "내보내는 좌표").

# 2) 워커 띄우기 (REDIS_URL이 없으면 메모리에만 저장한다)
$env:MOTION_PACK_DIR = "C:/signbridge-data/motion_pack"; $env:REDIS_URL = "redis://localhost:6379/0"
python -m uvicorn motion.worker.app:app --port 8001

# 3) 불러 보기
curl.exe -X POST http://localhost:8001/motion -H "Content-Type: application/json" `
  --data-binary "@shared/schemas/examples/valid/sign.gloss.json"
```

### 내보내는 좌표

좌표는 클립 폴더를 만들 때 정한다. 워커는 계산하지 않고, 폴더의 `index.json`에 적힌 좌표 이름을
Redis 문서의 `coords`·`version`에 그대로 적는다. 그래서 값과 이름이 어긋나지 않는다.

| `build_pack.py --coords` | 문서의 `coords` / `version` | 값 |
| --- | --- | --- |
| `shoulder-v1` (기본) | `shoulder-v1` / 1 | 양 어깨의 가운데가 0, 어깨 너비가 1 |
| `mediapipe-raw` | `mediapipe-raw` / 0 | MediaPipe 값 그대로 |

```powershell
# 옛 값이 필요하면 같은 Parquet에서 클립 폴더를 따로 만든다 (영상에서 다시 뽑지 않는다)
python -m motion.worker.build_pack --manifest C:/signbridge-data/manifests/all100_clean.csv `
  --keypoints C:/signbridge-data/keypoints/all100 `
  --segments C:/signbridge-data/manifests/motion_db_segments.csv `
  --coords mediapipe-raw --out C:/signbridge-data/motion_pack_raw

# 워커가 볼 폴더만 바꾸면 내보내는 좌표가 바뀐다. GET /health의 coords로 확인한다.
$env:MOTION_PACK_DIR = "C:/signbridge-data/motion_pack_raw"
```

- 계산은 수어 구간만 자른 클립 하나를 단위로 한다. 규칙과 식은
  `shared/schemas/proposals/0004-keypoint-coords.md`, 코드는 `transform.py`에 있다.
- 원본은 Parquet이다. 클립 폴더는 거기서 만든 것이라 규칙이 바뀌면 다시 만들면 된다.
- 영상 크기가 없는 Parquet이나 어깨를 한 번도 못 잡은 영상은 어깨 기준으로 바꿀 수 없다.
  어느 단어인지 알리고 그 클립은 만들지 않는다.
- `coords`가 적히지 않은 클립 폴더(이 기능 전에 만든 것)는 `mediapipe-raw`로 읽는다.
- 렌더러는 #201부터 두 좌표를 모두 받는다. 그 전의 렌더러는 `shoulder-v1` 문서를 거절한다(422).

Docker: `docker build -f motion/worker/Dockerfile -t signbridge-motion-worker .` 후 클립 폴더를
`/data/motion_pack`에 읽기 전용으로 붙여 띄운다(포트 8001). 클립 폴더는 ASL Citizen에서 나온 값이라
이미지·레포·공개 링크에 넣지 않는다.

### 주고받는 것

- 요청 본문은 `sign.gloss`, 성공 응답(200)은 `sign.motion` 메시지다. `trace_id`, `sentence_type`은 받은 값 그대로다.
- `segments`의 `end_frame`은 그 단어의 마지막 프레임 번호다. 단어 사이는 0.2초(30fps에서 6프레임)를 비운다.
- 실패 응답 본문은 `dead.letter` 메시지다. 형식이 안 맞거나 모션 DB에 없는 단어면 422(다시 시도 안 함),
  클립 읽기·Redis 저장 실패면 3번 다시 시도한 뒤 503.
- `type: fingerspell`은 지문자 동작 데이터가 아직 없어 건너뛰고 `metrics`의 `extra.skipped_fingerspell`에 남긴다.
  지문자뿐인 문장은 실패(503)로 돌려준다.
- `metrics`(start·done·fail)와 `dead.letter`는 1차에는 로그에 한 줄씩 남긴다. Kafka 전환 때 토픽으로 보낸다.

읽는 쪽(서버)은 응답의 `keypoints_key`로 한 번만 읽으면 된다. 24시간이 지나면 키가 없다(`None`).

```python
import json, redis

r = redis.Redis.from_url("redis://localhost:6379/0")
raw = r.get(sign_motion["payload"]["keypoints_key"])  # 예: motion:6f1c2a90-...
document = json.loads(raw)  # 아래 모양. document["frames"][n]이 n번째 프레임
```

Redis `motion:<trace_id>`의 값(JSON 문자열 하나):

```json
{"version": 1, "trace_id": "...", "fps": 30, "frame_count": 152, "coords": "shoulder-v1",
 "frames": [{"pose": [], "pose_world": [], "left_hand": null, "right_hand": [],
             "left_hand_world": null, "right_hand_world": [], "blendshapes": []}, null]}
```

옛 값 클립 폴더(`mediapipe-raw`)를 쓰면 `"version": 0`, `"coords": "mediapipe-raw"`이다. 칸과 값 개수는 같고 0점과 단위만 다르다.

| 값 | 내용 |
| --- | --- |
| `pose` | 몸 33점 × (x, y, z, 보임 정도), 화면 기준 |
| `pose_world` | 몸 33점 × 3D |
| `left_hand`, `right_hand` | 손 21점 × (x, y, z), 화면 기준. 못 잡은 프레임은 `null` |
| `left_hand_world`, `right_hand_world` | 손 21점 × 3D. 못 잡은 프레임은 `null` |
| `blendshapes` | 표정 수치 52개. 얼굴 점 478개는 크기 때문에 넣지 않는다 |
| 프레임 전체가 `null` | 단어 사이 빈 구간. 블렌딩은 아바타가 맡는다 |

### 클립의 프레임 간격

`sign.motion`에는 `fps`와 프레임 번호만 있고 프레임별 시각이 없다. 그래서 받는 쪽이 `fps`(30)만 보고 재생해도 원래
빠르기가 되도록, 클립을 만들 때 프레임 시각(`time_ms`)을 기준으로 초당 30프레임 일정 간격으로 다시 만든다.

- 새 프레임의 시각에서 8ms 안에 원래 프레임이 있으면 그 프레임을 그대로 쓴다.
- 없으면 앞뒤 프레임을 시간 비율로 섞는다. 한쪽에 손이 없으면 섞지 않고 가까운 쪽 프레임을 쓴다.
- 추출할 때 중복 프레임을 빼서 번호가 건너뛴 영상(모션 DB 41개), 프레임 간격이 고르지 않은 영상,
  fps가 다른 영상(SKY 23.98)이 모두 여기서 맞춰진다.

모션 DB 100개에서: 프레임 수가 달라진 클립 24개(대부분 1프레임), 전체 4,067 → 4,081프레임,
앞뒤를 섞어 만든 프레임 855개(클립 43개). `index.json`에 클립마다 원래 fps(`src_fps`), 맞추기 전 프레임 수(`src_frames`),
메운 손 프레임 수(`filled`), 엉뚱한 손에 잡혀 지운 프레임 수(`dropped`), 메우지 못한 긴 끊김(`long_gaps`: 손,
원본 줄 번호, 끊긴 시간 ms. 지금은 BUY와 HELP)을 적는다.

테스트(`tests/test_worker.py`)는 손으로 만든 가짜 키포인트만 쓴다.
