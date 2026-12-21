# motion/ — 모션

- 담당: 황유민
- 하는 일: 모션 DB와 모션 워커(글로스 → 키포인트 시퀀스)
- 지침: [docs/guides/04-motion-ml.md](../docs/guides/04-motion-ml.md)
- 규칙: 프레임별 키포인트는 Redis `motion:<trace_id>`에 두고 메시지에는 키만.
- 영상·Parquet·모델 파일은 레포에 넣지 않는다(`.gitignore`로 막아 둠). 개발 환경: `pip install -r motion/requirements.txt`

## 데이터 출처 (팀 결정 전 제안안)

단어당 학습·평가 영상 30~40개를 ASL Citizen → WLASL → PopSign ASL 순서로 채운다. 모션 DB 영상은 단어당 1개이고,
인식 모델 학습·평가에는 쓰지 않는다(자동 채점 점수가 부풀려지지 않게).

| 데이터셋 | 라이선스·주의 | 쓰는 곳 |
| --- | --- | --- |
| ASL Citizen | Microsoft Research 라이선스. 공유 금지(각자 받음), 프로젝트 종료 후 삭제 | 모션 DB(기준 수어자 P52), 학습·평가 |
| WLASL | 연구용(C-UDA). 유튜브 출처 영상은 연구용으로 개인 PC에서만 받아 쓰고, 레포·팀 드라이브에 올리지 않는다 | 학습·평가, SAY·SKY 모션 DB |
| PopSign ASL v2.1 | CC BY 4.0 (Georgia Tech). 셀카 화면이라 모션 DB에는 쓰지 않는다 | SKY·SAY·DONKEY·HE 학습·평가 보충 |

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
| `popsign/<단어 폴더>/manifest.csv` | `split`, `signer`, `file` |

- `asllex_entry`는 그 영상의 ASL-LEX 항목 이름이다(예: `me`, `eat_1`). ASL Citizen의
  `splits/*.csv`에 있는 `ASL-LEX Code`를 ASL-LEX 표의 항목과 맞춰서 얻는다. #77부터
  `build_manifest.py`가 이 열을 읽으므로, 열이 없는 manifest로 돌리면 `KeyError`로 멈춘다.
- 지금 쓰는 ASL Citizen manifest는 처음 만들 때부터 이 열이 있어서 새로 만들 필요가 없다.
- 이 manifest들을 만드는 압축 해제·다운로드 스크립트는 아직 레포에 없다(다음 PR에서 추가).
  그 전에 다른 PC에서 처음 만들려면 황유민에게 먼저 물어본다.

### 테스트

```powershell
python -m pytest motion/tests
```
