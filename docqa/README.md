# docqa/ — 팀 문서 QA 봇

- 담당: 신경호 (질문 30개 평가는 이종연)
- 하는 일: docs/·회의록 색인(LangChain·Chroma), 근거 인용 답변 CLI(Ollama), `POST /qa`와 텔레그램 봇 연결(질문·매일 요약·즉시 알림, 이슈 #164)
- 지침: [docs/guides/03-backend-integration.md](../docs/guides/03-backend-integration.md)
- LLM 서버: RunPod GPU의 Ollama ([팀 지침 · 문서 QA LLM 서버](../docs/GUIDE.md#문서-qa-llm-서버))
- 규칙: .env·비밀값 파일은 색인하지 않는다.

## 진행 상태

| 단계 | 상태 |
| --- | --- |
| 문서 모으기, 절 단위로 나누기 | 됨 (`python -m docqa chunks`) |
| 임베딩, Chroma 저장 | 아직 없음. `llm/rag/`의 공통 임베딩 함수를 쓴다 |
| 질문하기(CLI), `POST /qa` 연결 | 아직 없음 |

## 실행

Python 3.11 이상에서 레포 루트를 기준으로 실행한다.

```bash
python -m pip install -r docqa/requirements.txt
python -m docqa chunks                                  # 문서별 조각 수와 길이
python -m docqa chunks --out build/docqa-chunks.jsonl   # 조각 내용을 파일로 저장
python -m pytest docqa
```

처음 실행할 때 `multilingual-e5-small`의 토크나이저(약 17MB)를 Hugging Face에서 내려받는다. 테스트는 내려받지 않는다.

## 문서를 고르는 규칙

- `docs/` 아래의 마크다운을 모두 모은다. 회의록은 `docs/meetings/`에 넣으면 함께 색인된다.
- `docs/prompts/`는 뺀다. 지침을 영어로 옮긴 AI용 지시문이라 내용이 겹친다.
- API 키나 비밀번호로 보이는 글자가 있으면 그 파일 전체를 빼고 종료 코드 1로 알린다. 값은 출력하지 않는다.
- UR·SR은 `docs/plan/requirements.html`에만 있어 아직 색인하지 않는다.

## 나누는 규칙

| 규칙 | 이유 |
| --- | --- |
| 절 하나를 조각 하나로 만든다. 긴 절만 문단·표·코드 단위로 나눈다 | 한 조각에 한 주제만 있어야 잘 찾고, 출처를 절로 표시할 수 있다 |
| 한 조각은 500토큰까지 | 임베딩 모델이 512토큰까지만 읽는다 |
| 절 제목 경로는 `section_title`에 따로 둔다 | 출처 표시에 쓰고, "완료 기준"이 누구의 것인지 LLM이 알 수 있게 함께 준다. 본문에 붙여 임베딩해도 검색이 나아지지 않았다 |
| 나눈 표마다 머리글 행을 다시 붙인다 | 머리글이 없으면 칸의 뜻을 알 수 없다 |
| 목차는 뺀다 | 여러 질문에 1등으로 걸린다([임베딩 PoC](../llm/embedding_poc/README.md)) |
| 팀 지침·개인 지침에서 지침서와 같은 조각은 뺀다 | 검색 결과 5개가 같은 글로 채워지는 것을 막는다 |

조각에는 `source_path`, `chunk_no`, `section_title`, `text`가 있다. 앞의 세 이름은 Chroma 메타데이터 이름과 같다.
