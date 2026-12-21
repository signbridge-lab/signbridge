# 앱이 필요한 서버 API (제안)

> 상태: **제안**. 신경호(서버)와 합의 전이다. 합의되면 이 문서를 고치고 `src/api/client.ts`와 `src/data/types.ts`를 맞춘다.
> 지침서 1.11의 API 이름(`GET /books`, `GET /books/{id}/pages`, `POST /songs`, `POST /subtitles`, `POST /audio`)을 그대로 쓰고, 앱 화면에 필요한 필드만 더했다.
> Kafka 토픽·`shared/schemas`는 바꾸지 않는다. 메시지에 `book_id`·`page_no`를 넣는 건 별도 결정 사항(TEAM DECISION NEEDED, 1/11~1/15 김형준)이다.

## 1차 프로토타입·중간 발표(1/22)까지

1차는 앱 안의 가짜 데이터로 돌리므로 서버가 없어도 된다. 아래는 1/25 이후 연결할 형태다.

### `GET /books` — 서가

```json
[{ "id": "tortoise-hare", "title": "The Tortoise and the Hare", "titleKo": "토끼와 거북이",
   "category": "classic", "pageCount": 5,
   "cover": { "bg": "#7E9C77", "fg": "#F4F1EA", "motif": "hare" } }]
```

- `cover`는 평면 도형 표지용 색·모양. 삽화 이미지는 쓰지 않는다(저작권).
- 같은 형태로 `GET /books/{id}` (책 하나).

### `GET /books/{id}/pages` — 책 읽기

```json
[{ "pageNo": 1, "text": "A hare lived in the forest. He was very fast.",
   "gloss": ["FOREST", "RABBIT", "LIVE", "FAST"],
   "videoUrl": "https://.../media/books/tortoise-hare/1.mp4" }]
```

- `videoUrl`: 미리 렌더링한 쪽별 수어 영상(MP4, H.264, 소리 없음). 아직 없으면 `null`.
- 화질 두 가지 요청: 휴대폰용 720p, **Pi 키오스크용 480p**. 예: `?quality=low` 또는 `videoUrlLow` 필드(어느 쪽이든 합의).
- 있으면 좋은 것(선택): 단어별 시작 시각 `glossTimes: [0.0, 0.6, ...]` → 지금 하는 단어 강조가 정확해진다.

## 최종 단계(1/25~)

### `GET /songs`, `GET /songs/{id}`

```json
{ "id": "twinkle", "title": "Twinkle, Twinkle, Little Star", "titleKo": "반짝반짝 작은 별",
  "duration": 134, "color": "#22304A",
  "lines": [{ "t": 7, "text": "Twinkle, twinkle, little star",
              "gloss": ["STAR", "TWINKLE", "SMALL"], "videoUrl": "https://.../1.mp4" }] }
```

### `POST /songs` · `POST /subtitles` · `POST /audio` — 새 변환 요청

- 요청: 유튜브 링크(`{ "url": "..." }`) 또는 파일(multipart).
- 응답: `{ "jobId": "...", "traceId": "..." }`

### `GET /jobs/{jobId}` — 진행 상태 (지연 스트리밍)

```json
{ "status": "processing", "startsIn": 32,
  "ready": [{ "index": 0, "text": "...", "gloss": ["..."], "videoUrl": "..." }],
  "total": 12 }
```

- 1차 연결은 **폴링**(2초마다)으로 충분하다. 문장별 준비 알림을 WebSocket으로 받을지는 1/11~1/15에 신경호와 정한다.
- 앱은 `startsIn` 카운트다운(시안 B5·C2)을 보여 주고, 다음 문장 영상을 미리 받아 끊김 없이 이어 튼다.
- 처리 중 화면(`src/app/make/[id].tsx`)에 단계를 보여 주려고 아래 필드도 있으면 좋다(제안): `kind`(book·song·subtitle·audio), `title`, `step`(지금 단계 번호), `delay`(입력 뒤 첫 영상까지 걸린 초), 끝나면 `bookId` 또는 `songId`, 실패하면 `status: "failed"`와 `error`.

### `GET /my-books`, `POST /my-books` — 나만의 책 (제안)

- `GET /my-books`: `GET /books`와 같은 형태, `category: "mine"`.
- `POST /my-books { "title": "..." }` → `{ "jobId": "..." }`. 실제 쪽 사진은 도서관 독서대(Pi)가 찍어 서버로 보낸다. 앱에서 만들기를 시작할지, Pi 버튼으로만 시작할지는 **TEAM DECISION NEEDED**(이종연·신경호와 1/11~1/15에 정함).
