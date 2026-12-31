# shared/schemas/ — JSON 스키마

- 담당: 김형준 (신경호와 함께)
- 하는 일: Kafka 메시지 JSON 스키마(공통 봉투 + 토픽별 payload). 모든 모듈의 기준
- 지침: [docs/guides/05-avatar-pm.md](../../docs/guides/05-avatar-pm.md), 지침서 1.5·2.6·3.6·5.6
- 규칙: 바꿀 때는 PR로, 김형준 승인 필요(CODEOWNERS). 영향받는 팀원에게 알린다.
- 상태: **초안 v2** (2026-12-14, 신경호와 맞추는 중). 확정은 1/15. v1(12/10)은 지침서 필드만, v2는 [proposals/0001](proposals/0001-open-questions.md)의 추천안 일부(책·페이지 `page`, metrics, dead.letter)와 [0002 글로스 형식 제안](proposals/0002-sign-gloss-format.md)(박은서, #60)의 지문자·시간 0 규칙을 넣었다. 남은 질문은 0001
- [0003 NOT 위치·질문+부정 표정 제안](proposals/0003-negation-and-question.md)(김형준, #102): 스키마 변경 없이 아바타가 `NOT` 글로스를 보고 고개 젓기를 더한다(제안, 1/15 확정 때 결정).
- [0004 키포인트 좌표계 제안](proposals/0004-keypoint-coords.md)(황유민, #192): Redis `motion:<trace_id>` 값을 양 어깨 가운데가 0, 어깨 너비가 1인 좌표로 바꾸자는 제안. 스키마와 코드 변경 없음(제안, 1/15까지 김형준과 정함).

## 파일

| 파일 | 내용 | 쓰는 사람 → 읽는 사람 |
| --- | --- | --- |
| `envelope.schema.json` | 공통 봉투: `msg_id`(uuid), `source`, `created_at`(UTC ISO 8601), `trace_id`, `payload` | 전원 |
| `topics/input.raw.schema.json` | 카메라 `image_text`(크롭 JPEG, bbox, confidence, device_id, captured_at, frame_id) 또는 음성·자막 `text`·`start_ms`·`end_ms`. 책이면 선택 필드 `page`(`book_id`·`page_no`·`region_no`) | 이종연·박은서 → 신경호 |
| `topics/text.clean.schema.json` | 정규화한 문장(`text`·`start_ms`·`end_ms`), 카메라 이미지는 그대로 | 신경호 → 박은서 |
| `topics/sign.gloss.schema.json` | `signs`(`gloss` + `word`/`fingerspell`, 지문자는 `^[A-Z]+$`), `sentence_type`, `start_ms`, `end_ms`(시간 없으면 0) | 박은서 → 황유민 |
| `topics/sign.motion.schema.json` | `fps`, `sentence_type`, `segments`(단어별 프레임 구간), `keypoints_key` = Redis `motion:<trace_id>` | 황유민 → 신경호 → 김형준 |
| `motion-keypoints.schema.json` | Redis `motion:<trace_id>`의 키포인트 문서(Kafka 메시지 아님). `coords`와 `version`: 지금 값 `mediapipe-raw`·0, 어깨 기준 `shoulder-v1`·1(황유민 제안 0004, 확정 전) | 황유민 → 김형준 |
| `topics/metrics.schema.json` | `stage`(아바타·앱 포함), `event`(start·done·fail·play), 선택 `duration_ms`·`extra`(어휘 대체, RAG 예문 id, 모델) | 전원 → 신경호 |
| `topics/dead.letter.schema.json` | `reason`·`error_type`·`original_topic`·`original_message` 필수, 원본 id·재시도 횟수·실패 모듈 선택 | 전원 → 신경호 |
| `examples/valid/` | 통과해야 하는 예시 메시지 (동요 "Twinkle, twinkle, little star," 흐름, 나만의 책 스캔 "Geppetto is an old man.") | |
| `examples/invalid/` | 떨어져야 하는 예시 (`library` source, `page` 밖의 `book_id`, 하이픈 지문자 등) | |
| `examples/invalid-runtime/` | 스키마는 통과하지만 실행 시 검사에서 떨어져야 하는 예시 (키 불일치, 구간 거꾸로, 어휘 밖 단어, dead.letter trace_id 불일치) | |

`source`는 토픽마다 정해져 있다: `input.raw` = `camera`·`audio`·`subtitle`, `text.clean` = `server`, `sign.gloss` = `llm`, `sign.motion` = `motion`, `metrics`·`dead.letter` = 아무나.

## 검증 실행

```bash
pip install -r shared/schemas/requirements.txt
pytest shared/schemas
```

예시 파일 이름은 `<토픽>.<설명>.json`이다(예: `sign.gloss.json`, `input.raw.audio.json`). 앞부분 토픽 이름으로 검사할 스키마가 정해진다. 스키마로 표현하기 어려운 규칙은 테스트에서 따로 확인한다(아래 "코드에서 쓰기" 참고).

## 코드에서 쓰기 (Python)

```python
import json
from pathlib import Path
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

root = Path("shared/schemas")
files = [root / "envelope.schema.json", *(root / "topics").glob("*.schema.json")]
registry = Registry().with_resources(
    (r.id(), r)
    for r in (Resource.from_contents(json.loads(f.read_text())) for f in files)
)
schema = json.loads((root / "topics/sign.gloss.schema.json").read_text())
validator = Draft202012Validator(
    schema, registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER
)
errors = [e.message for e in validator.iter_errors(message)]  # 비어 있으면 통과
```

**스키마 검사만으로는 부족하다.** JSON Schema는 필드 사이의 관계를 검사하지 못하므로, 아래 메시지도 스키마는 통과한다. 서버·워커는 스키마 검사 뒤에 이 규칙을 따로 검사해야 한다(같은 규칙이 `tests/test_schemas.py`의 `extra_rule_errors`에 있다). `extra_rule_errors`는 테스트 파일 안의 함수일 뿐 서버·워커에 연결돼 있지 않다. 공용 검사 모듈로 뺄지는 서버 구현 때 정한다.

| 규칙 | 스키마는 통과하는 잘못된 예 |
| --- | --- |
| `keypoints_key`는 `motion:<봉투의 trace_id>` | [sign.motion.keypoints_key_mismatch.json](examples/invalid-runtime/sign.motion.keypoints_key_mismatch.json) |
| `start_ms ≤ end_ms` | [input.raw.start_after_end.json](examples/invalid-runtime/input.raw.start_after_end.json) |
| 구간마다 `start_frame ≤ end_frame` | [sign.motion.segment_reversed.json](examples/invalid-runtime/sign.motion.segment_reversed.json) |
| `type: word` 글로스는 어휘 100개(`llm/vocab/vocab_100.csv`) 안 | [sign.gloss.word_not_in_vocab.json](examples/invalid-runtime/sign.gloss.word_not_in_vocab.json) |
| `page.region_no ≤ page.region_total` | [input.raw.region_over_total.json](examples/invalid-runtime/input.raw.region_over_total.json) |
| dead.letter `original_trace_id`가 있으면 봉투 `trace_id`와 같다 | [dead.letter.trace_id_mismatch.json](examples/invalid-runtime/dead.letter.trace_id_mismatch.json) |

검사에서 떨어진 메시지는 버리지 말고 `errors`를 `reason`에 담아 `dead.letter`로 보낸다(지침서 4.7, `error_type: schema_validation`, 원본은 `original_message`에 문자열로). 원본 `trace_id`가 쓸 수 있는 값(빈 문자열이 아닌 문자열)이면 봉투 `trace_id`와 `original_trace_id`에 그대로 쓴다. 없음·`null`·빈 문자열·문자열 아님이면 실패를 기록하는 모듈이 새 uuid를 봉투 `trace_id`로 쓰고 `original_trace_id: null`로 남긴다(원래 값은 `original_message`에 있음. 제안 9 A안 + 신경호 리뷰, [예시](examples/valid/dead.letter.no_trace_id.json)). 카메라 메시지는 `original_message`의 `image_b64`를 `"<removed>"`로 바꿔 남긴다.

## 초안 v2 규칙 요약

- **책·페이지**: 책 스캔·책 원고 입력만 `input.raw` payload에 `page`를 붙인다. 서버가 `trace_id` → 책·페이지·순서를 저장하고, `text.clean` 카메라 이미지는 그대로 넘기므로 `page`도 따라간다. LLM·모션 단계 메시지에는 싣지 않는다(0001 1번 B안, 신경호 #37 검토 결과).
- **책 id·순서·완료 (제안, 확인 필요)**: `book_id`는 서버가 발급한다(스캔 시작 때 Pi가 서버에 요청). 재생 순서는 서버가 `(page_no, region_no)`로 정한다. Pi가 `region_total`을 넣으면 서버는 그 수만큼 영역이 모이면 페이지 분절 완료로 본다. **1차 프로토타입은 영역당 영상 하나**(김형준 결정, 12/14): 시연용 책 원고는 한 영역에 한 문장이 되게 준비한다. 그래도 한 영역에 문장이 여러 개면 LLM 워커가 한 `sign.gloss`(같은 `trace_id`)에 이어서 담고 문장 종류는 첫 문장 기준. 문장별 영상(부모 영역·문장 순번·완료 신호)은 최종 단계에서 다시 정한다.
- **dead.letter 보관 (제안, 확인 필요)**: 14일 보관 후 서버가 자동 삭제, 조회는 서버 관리자(신경호)만. 카메라 이미지는 남기지 않는다.
- **시간이 없는 문장**: 책·카메라 글자는 `start_ms`·`end_ms`를 둘 다 0으로 보낸다. 재생 순서는 `page`로 정한다.
- **어휘**: 스키마에는 100개 목록을 넣지 않고(어휘가 바뀌어도 스키마 PR이 필요 없게) 실행 시 검사로 확인한다. 기준 파일은 `llm/vocab/vocab_100.csv`.
- **재생 지연 측정**: 앱 재생 시작은 서버가 `metrics`에 `stage: app`, `event: play`로 남기고, 앱이 보고한 실제 재생 시각을 `occurred_at`에 넣는다(봉투 `created_at` = 서버가 받은 시각). 60초 목표는 **실제 재생 지연** = 입력 모듈의 첫 `start` 시각 → `play`의 `occurred_at`. 서버 수신 지연(→ `created_at`)은 참고용으로 따로 본다. 앱 시계 차이는 질문 목록 참고.

## CI

신경호의 CI PR(#54, `.github/workflows/server-checks.yml`)이 병합되면 develop 대상 PR마다 `pytest shared/schemas`가 돈다. 어휘 검사가 `llm/vocab/vocab_100.csv`를 읽으므로 그 파일이 바뀌는 PR도 스키마 테스트를 돌려야 한다.
