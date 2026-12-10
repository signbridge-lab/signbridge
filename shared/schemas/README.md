# shared/schemas/ — JSON 스키마

- 담당: 김형준 (신경호와 함께)
- 하는 일: Kafka 메시지 JSON 스키마(공통 봉투 + 토픽별 payload). 모든 모듈의 기준
- 지침: [docs/guides/05-avatar-pm.md](../../docs/guides/05-avatar-pm.md), 지침서 1.5·2.6·3.6·5.6
- 규칙: 바꿀 때는 PR로, 김형준 승인 필요(CODEOWNERS). 영향받는 팀원에게 알린다.
- 상태: **초안** (2026-12-10). 확정은 12/25. 지침서에 적힌 필드만 넣었고, 열린 질문은 [proposals/0001-open-questions.md](proposals/0001-open-questions.md)

## 파일

| 파일 | 내용 | 쓰는 사람 → 읽는 사람 |
| --- | --- | --- |
| `envelope.schema.json` | 공통 봉투: `msg_id`(uuid), `source`, `created_at`(UTC ISO 8601), `trace_id`, `payload` | 전원 |
| `topics/input.raw.schema.json` | 카메라 `image_text`(크롭 JPEG, bbox, confidence, device_id, captured_at, frame_id) 또는 음성·자막 `text`·`start_ms`·`end_ms` | 이종연·박은서 → 신경호 |
| `topics/text.clean.schema.json` | 정규화한 문장(`text`·`start_ms`·`end_ms`), 카메라 이미지는 그대로 | 신경호 → 박은서 |
| `topics/sign.gloss.schema.json` | `signs`(`gloss` + `word`/`fingerspell`), `sentence_type`, `start_ms`, `end_ms` | 박은서 → 황유민 |
| `topics/sign.motion.schema.json` | `fps`, `sentence_type`, `segments`(단어별 프레임 구간), `keypoints_key` = Redis `motion:<trace_id>` | 황유민 → 신경호 → 김형준 |
| `topics/metrics.schema.json` | 봉투만 검사(payload 형식은 제안 단계) | 전원 → 신경호 |
| `topics/dead.letter.schema.json` | `reason` 필수, 나머지는 제안 단계 | 전원 → 신경호 |
| `examples/valid/` | 통과해야 하는 예시 메시지 ("Mary had a little lamb." 흐름) | |
| `examples/invalid/` | 떨어져야 하는 예시 (`library` source, `book_id` 같은 미정 필드 포함) | |
| `examples/invalid-runtime/` | 스키마는 통과하지만 실행 시 검사에서 떨어져야 하는 예시 (키 불일치, 구간 거꾸로) | |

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

**스키마 검사만으로는 부족하다.** JSON Schema는 필드 사이의 관계를 검사하지 못하므로, 아래 메시지도 스키마는 통과한다. 서버·워커는 스키마 검사 뒤에 이 규칙을 따로 검사해야 한다(같은 규칙이 `tests/test_schemas.py`의 `extra_rule_errors`에 있다).

| 규칙 | 스키마는 통과하는 잘못된 예 |
| --- | --- |
| `keypoints_key`는 `motion:<봉투의 trace_id>` | [sign.motion.keypoints_key_mismatch.json](examples/invalid-runtime/sign.motion.keypoints_key_mismatch.json) |
| `start_ms ≤ end_ms` | [input.raw.start_after_end.json](examples/invalid-runtime/input.raw.start_after_end.json) |
| 구간마다 `start_frame ≤ end_frame` | [sign.motion.segment_reversed.json](examples/invalid-runtime/sign.motion.segment_reversed.json) |

검사에서 떨어진 메시지는 버리지 말고 `errors`를 `reason`에 담아 `dead.letter`로 보낸다(지침서 4.7). 원본에 `trace_id`가 없을 때의 규칙은 아직 정하지 않았다([제안 9](proposals/0001-open-questions.md#9-trace_id가-없는-메시지의-실패-기록)).

## CI

저장소에 아직 CI 워크플로가 없다. 신경호가 CI(ruff, pytest, JSON 스키마 검증)를 만들 때 위 두 줄을 넣으면 된다.
