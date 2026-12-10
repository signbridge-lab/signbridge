# 스키마 초안에서 정하지 않은 것 (TEAM DECISION NEEDED)

- 상태: 제안 (2026-12-10). 스키마 확정은 12/25, 책·페이지 단위는 12/19~1/1에 김형준이 결정
- 원칙: 지침서에 적힌 필드만 스키마에 넣었다. 아래는 지침서가 열어 둔 부분이라 **스키마에는 넣지 않았고**, 결정되면 스키마·예시·테스트를 함께 고친다.
- 각 항목의 "추천"은 Claude의 제안이고 확정이 아니다.

## 1. 책·페이지 단위 (`book_id`, `page_no`, `library` source)

지침서 1.1·2.7: 라이브러리 동화와 나만의 책을 페이지 순서로 저장·재생하려면 메시지에 책·페이지 정보가 필요하다. 지금 스키마는 `book_id`·`page_no`가 들어오면 떨어뜨린다(`examples/invalid/input.raw.book_id_not_in_schema.json`).

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 봉투에 선택 필드 `context: {book_id, page_no, line_no}` 추가. 입력 모듈이 붙이고 모든 단계가 `trace_id`처럼 그대로 넘긴다 | 토픽 payload 6개를 안 건드림, 서버가 페이지별 영상 저장에 바로 씀 | 봉투 변경이라 전원 코드에 영향(선택 필드라 기존 메시지는 그대로 통과) |
| B | `input.raw` payload에만 `book_id`·`page_no` 추가, 서버가 `trace_id`로 매핑 저장 | 변경 범위가 작음 | 뒤 단계(모션·아바타)가 페이지를 모르면 서버 DB 조회 필요 |
| C | 메시지에는 안 넣고 서버 DB에서 `trace_id` → 책·페이지 매핑만 관리 | 스키마 변경 없음 | 서버 의존이 커지고 재처리(dead.letter) 때 정보를 잃기 쉬움 |

`source: library`: 라이브러리 동화는 사전 변환(박은서)·사전 렌더링(김형준)이라 실시간 입력 모듈이 없다. 사전 변환 스크립트가 메시지를 만든다면 `source`에 `library`를 추가, 메시지를 안 만들고 파일·DB로 넘긴다면 추가하지 않는다. 사전 변환 방식을 먼저 정해야 한다.

- 영향: 이종연(카메라 스캔 페이지 번호), 박은서(사전 변환), 신경호(저장·API), 김형준(앱·사전 렌더링)

## 2. 음성·자막 텍스트 필드 이름

지침서 3.6은 "payload에 텍스트와 `start_ms`·`end_ms`"라고만 적는다. 초안은 `text`로 썼다. `text.clean`도 같은 모양(`text`, `start_ms`, `end_ms`)을 쓴다. 다른 이름을 원하면 박은서·신경호와 정한다.

## 3. `text.clean`에 정규화 전 원문을 남길지

지침서 4.7: 서버가 공백·숫자·날짜를 정리한다. 평가·디버깅에 원문이 필요하면 `raw_text` 추가를 제안한다. 지금은 넣지 않았다.

## 4. `metrics` payload

지침서: "모든 단계가 `trace_id`와 시각을 남긴다", "어휘 대체가 일어나면 기록", "검색에 쓴 예문 id를 남긴다". 봉투에 `trace_id`·`created_at`·`source`가 있어서 지금은 payload를 비워 둬도 통과한다. 처리 시간 표를 만들려면 아래 정도가 필요하다(제안).

```json
{
  "stage": "llm",
  "event": "done",
  "started_at": "2026-12-10T09:00:01Z",
  "finished_at": "2026-12-10T09:00:03Z",
  "extra": { "substitutions": [{"from": "LITTLE", "to": "SMALL"}], "rag_example_ids": ["ex-012"] }
}
```

- `stage`: 봉투 `source`로 충분한지, 아바타·앱처럼 `source` enum에 없는 단계(렌더링 시작, 재생 시작)를 어떻게 남길지 정해야 한다. 재생 시작 지연(목표 60초)은 아바타·앱 쪽 시각이 필요하다 → `source`에 `avatar`(또는 `app`) 추가 여부 결정 필요.

## 5. `dead.letter` payload

지침서: 실패 이유와 함께 남긴다. 초안은 `reason`만 필수로 하고 나머지는 열어 뒀다. 재처리하려면 아래가 있으면 좋다(제안).

- `original_topic`: 원래 토픽 이름
- `original_message`: 원본 메시지 전체 (스키마 검사에서 떨어진 메시지는 형식이 깨졌을 수 있으므로 문자열로)
- `error_type`: `schema_validation` | `processing`
- `retry_count`: 재시도 횟수 (3번 후 dead.letter)
- `failed_at`: 실패한 모듈

## 6. 키포인트 형식 (Redis `motion:<trace_id>` 값)

메시지에는 키만 싣는다(지침서 4.7·5.6). 값 안의 관절 순서·좌표계·표정 52가지 배열 형식은 12/19~1/1에 황유민·김형준이 정한다(지침서 5.7). 정하면 `motion-keypoints.schema.json`을 따로 추가하자고 제안한다. Redis 키 만료 시간(TTL)도 신경호와 정해야 한다.

## 7. 어휘 enum

지침서 3.7: LLM 출력은 어휘 enum으로 강제한다. 어휘 100개가 정해지면 `sign.gloss`의 `type: word` 글로스에 enum을 걸지, LLM 워커 쪽 pydantic에서만 걸지 정한다. 초안은 대문자 패턴(`^[A-Z][A-Z0-9-]*$`)만 검사한다.

## 8. 기타 작은 것

- `trace_id` 형식: 지금은 빈 문자열이 아닌 문자열. uuid로 강제할지
- `image_b64` 최대 길이: 원본 300KB → base64 약 400KB(409,600자)로 잡았다
- `bbox` 형식: `[x1, y1, x2, y2]` 픽셀로 읽었다. `[x, y, w, h]`인지 이종연과 확인

## 9. `trace_id`가 없는 메시지의 실패 기록

(신경호 리뷰, PR #36) `examples/invalid/input.raw.missing_trace_id.json`처럼 원본에 `trace_id`가 없거나 JSON 자체가 깨진 메시지도 `dead.letter`로 보내야 하는데, `dead.letter` 메시지도 공통 봉투라 `trace_id`가 필수다. 정할 것: 원본 추적 id를 얻을 수 없을 때 실패 이벤트의 `trace_id`를 어떻게 채우는지, 원본 식별자와 실패 기록 식별자를 어떻게 구분하는지.

| 안 | 내용 | 장점 | 단점 |
| --- | --- | --- | --- |
| A (추천) | 원본에 `trace_id`가 있으면 그대로 쓴다. 없으면 실패를 기록하는 모듈이 새 uuid를 `trace_id`로 만들고, payload에 `original_trace_id: null`, `original_msg_id`(있으면), `original_message`(원문 문자열)를 남긴다. 봉투 `msg_id`는 항상 실패 기록 자체의 id | 봉투 규칙을 안 바꿈, 실패 기록마다 추적 가능 | 새 `trace_id`는 원래 문장과 연결되지 않음 (원문으로만 찾음) |
| B | 봉투의 `trace_id`를 `dead.letter`에서만 선택으로 바꾼다 | 가짜 id가 안 생김 | 봉투 규칙에 예외가 생기고 metrics 집계에서 따로 처리해야 함 |
| C | 고정 값 `unknown` 사용 | 단순 | 실패 기록끼리 구분이 안 됨 |

- 구분 규칙(안 A 기준): 봉투 `msg_id` = 실패 기록 id, 봉투 `trace_id` = 원본 trace_id 또는 새로 만든 id, payload `original_msg_id`·`original_trace_id` = 원본에서 읽은 값(없으면 null). 5번의 `dead.letter` payload 제안과 함께 정한다.
- 영향: 신경호(서버 검증·재처리), 모든 모듈(실패 기록 발행)
