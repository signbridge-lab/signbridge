# docqa/ — 팀 문서 QA 봇

- 담당: 신경호 (질문 30개 평가는 이종연)
- 하는 일: 팀 문서·회의록 색인(LangChain·Chroma), 근거 인용 답변 CLI(Ollama), `POST /qa`와 텔레그램 봇 연결(질문·매일 요약·즉시 알림, 이슈 #164)
- 지침: [docs/guides/03-backend-integration.md](../docs/guides/03-backend-integration.md)
- LLM 서버: RunPod GPU의 Ollama ([팀 지침 · 문서 QA LLM 서버](../docs/GUIDE.md#문서-qa-llm-서버))
- 규칙: .env·비밀값 파일은 색인하지 않는다.

## 진행 상태

| 단계 | 상태 |
| --- | --- |
| 문서 모으기, 절 단위로 나누기 | 됨 (`python -m docqa chunks`) |
| 임베딩, Chroma 저장, 검색 | 됨 (`python -m docqa index`, `python -m docqa search`) |
| 프롬프트 v2, 이름·날짜·문서 조각 채우기, 판별 비교 | 됨 (`python -m docqa eval`) |
| 질문하기(CLI) | 됨 (`python -m docqa ask`) |
| `POST /qa` 연결 | 1/25~1/29 예정. `docqa.answer.ask`를 부른다 |
| 지난 대화, 질문 바꿔 쓰기, 텔레그램 연결 | 2/10~2/12 예정. 그전에는 `{지난 대화}`에 "없음"이 들어간다 |

## 실행

Python 3.11 이상에서 레포 루트를 기준으로 실행한다.

```bash
python -m pip install -r docqa/requirements.txt
python -m docqa chunks                                  # 문서별 조각 수와 길이
python -m docqa chunks --out build/docqa-chunks.jsonl   # 조각 내용을 파일로 저장
python -m pytest docqa
```

처음 실행할 때 `multilingual-e5-small`의 토크나이저(약 17MB)를 Hugging Face에서 내려받는다. 테스트는 내려받지 않는다.

색인과 검색에는 Chroma와 임베딩 모델(약 470MB)이 필요하다. 모델은 처음 실행할 때 내려받는다.

```bash
python -m pip install -r llm/rag/requirements.txt
docker compose up -d --wait chroma
python -m docqa index                    # 새 색인을 만들어 쓰던 색인과 교체. 문서가 바뀌면 다시 실행한다
python -m docqa search "질문"            # 질문에 맞는 조각 5개
python -m docqa rollback                 # 바로 전 색인으로 되돌리기
```

Chroma 주소는 환경 변수 `CHROMA_URL`로 바꾼다(기본값 `http://127.0.0.1:8003`).

질문하려면 Ollama에 연결하고 `OLLAMA_BASE_URL`을 셸 환경에 설정한다. 모델은 `qwen3.8:27b`가 기본이고, 예비 모델 `gemma4:12b`를 쓸 때만 `DOCQA_LLM_MODEL`에 적는다.

```bash
python -m docqa ask "질문"                          # 답과 출처
python -m docqa ask "내 마감은?" --member 신경호    # "내 일"을 물을 때
```

- 검색, 프롬프트, 모델을 LangChain으로 잇는다(`docqa/answer.py`).
- LLM 서버가 꺼져 있으면 찾은 문서의 목록만 보여 주고 종료 코드 1로 끝난다.
- 질문과 답은 `build/docqa-answers.jsonl`에 쌓인다. 묻는 사람은 남기지 않는다.

## 문서를 고르는 규칙

| 넣는 문서 | 내용 |
| --- | --- |
| `docs/` 아래의 마크다운 | 지침서, 팀 지침, 개인 지침. 회의록은 `docs/meetings/`에 넣으면 함께 색인된다 |
| `docs/plan/*.html` | 기획서, 요구사항 정의서(UR·SR), WBS. 제목과 표를 살려 마크다운으로 바꾼 뒤 같은 규칙으로 나눈다 |
| 모든 폴더의 `README.md` | 파트별 실행 방법과 측정 결과 |
| `app/API.md`, `shared/schemas/proposals/*.md` | API 형식, 스키마 제안 |

- AI용 지시문(`docs/prompts/`, `CLAUDE.md`, `AGENTS.md`)과 `docs/plan/`의 PDF는 다른 문서와 내용이 겹쳐 뺀다.
- 소스 코드, 동화 원고(`llm/vocab/texts/`), 그림 위주의 화면 설계(`docs/design/`)는 넣지 않는다.
- API 키나 비밀번호로 보이는 글자가 있으면 그 파일 전체를 빼고 종료 코드 1로 알린다. 값은 출력하지 않는다.
  - 모양이 정해진 키·토큰, "비밀번호는 (값)" 같은 문장, 휴대폰 번호, 공인 서버 주소와 포트, RunPod 웹 주소를 찾는다. 이메일과, 영문이나 숫자만으로 된 비밀번호는 찾지 못하므로 문서에 비밀값을 적지 않는 것이 먼저다.
- 새 문서를 넣으려면 `docqa/documents.py`의 `INCLUDED`에 경로를 더한다.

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

## 색인을 바꾸는 규칙

1. 새 색인을 `doc_chunks_next`에 따로 만든다. 도중에 실패해도 봇이 읽는 `doc_chunks`는 그대로다.
2. 이름을 바꿔 교체한다. 문서마다 지우고 넣으면 그동안 새 내용과 옛 내용이 섞여 검색된다.
3. 쓰던 색인은 `doc_chunks_prev`로 하나만 남긴다. 문제가 생기면 `rollback`으로 되돌린다.

질문 30개가 준비되면 1과 2 사이에 평가를 넣어 기준을 넘을 때만 교체한다(SR-13-05). 그전에는 문서 수와 조각 수를 확인한다.

## 찾는 규칙

벡터 검색과 단어 검색에서 각각 상위 50개를 뽑고 순위를 합쳐(RRF) 5개를 고른다. 벡터 검색은 다른 말로 바꿔 쓴 질문에, 단어 검색은 요구사항 번호나 명령어처럼 그대로 적힌 말에 강하다.

## 프롬프트

문구는 `docqa/prompts/`에 판마다 한 파일로 있다. 고칠 때는 있던 파일을 바꾸지 말고 다음 판(`v3.txt`)을 새로 만들어 비교한 뒤 `docqa/prompt.py`의 `DEFAULT_VERSION`을 바꾼다. 답을 기록하면 `prompt_version`이 함께 남는다.

- `v1`: 처음 정한 판. 비교용으로 남겨 둔다
- `v2`: 지금 쓰는 판. 비밀값을 물을 때의 답을 정하고, 되묻거나 찾지 못한 답에서 출처를 뺐다

찾지 못했다는 답과 보안 거절에서는 코드(`drop_sources`)도 출처를 뗀다. 기록에는 떼기 전의 답(`raw_answer`)도 남기고, 판별 비교는 이 답으로 채점한다.

- `[지난 대화]`부터는 질문마다 바뀌는 자료라서 user 메시지로, 그 앞의 규칙은 system 메시지로 보낸다. 문구는 파일 그대로다.
- `{이름}`과 `{역할}`은 `.env`의 `TELEGRAM_MEMBERS`(`아이디=이름,아이디=이름`)에서 찾는다. 저장소가 공개라서 아이디는 커밋하지 않는다. 표에 없으면 "알 수 없음"이다.
- `{날짜}`는 서울 기준 오늘이다(예: `2026-12-30 수요일`).

## 판별 비교

Ollama 연결과 모델 설정은 [실행](#실행)의 질문하기와 같다.

```bash
python -m docqa eval --prompts v1 v2
```

기본 질문 묶음은 규칙을 지키는지 보는 20개(`docqa/eval/rules.json`)이고, `--questions`로 바꿀 수 있다. 항목 형식은 `docqa/evaluate.py`에 있다. 조각을 질문과 함께 적어 두므로 검색 품질은 재지 않는다. 판별 점수를 화면에 보여 주고 답과 실패 이유는 `build/docqa-eval.jsonl`에 덧붙인다. 정규식 채점이라 실패한 답은 직접 읽어 확인한다. 특히 `v1`에는 비밀값을 거절하는 문구가 없어 비밀값 질문에서 모두 떨어진다. 값이 새어 나갔는지는 실패 이유의 "있으면 안 됨"으로 구분한다.
