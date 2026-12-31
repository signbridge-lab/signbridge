# llm/rag/ — 번역 RAG

- 담당: 박은서
- 지금 있는 것: 번역 RAG와 문서 QA 봇(`docqa/`)이 함께 쓰는 임베딩 함수
- 아직 없는 것: 지식 베이스(`gloss_kb`) 적재와 검색

## 임베딩 함수

글을 숫자 384개(벡터)로 바꾼다. 뜻이 비슷한 글을 찾을 때 쓴다. 모델은 내 컴퓨터에서 돌아가고 비용이 없다.

```bash
python -m pip install -r llm/rag/requirements.txt
```

레포 루트에서 실행하는 코드에서 이렇게 쓴다.

```python
from llm.rag.embedding import MODEL_NAME, embed_passages, embed_query

vectors = embed_passages(["저장할 글 1", "저장할 글 2"])  # 저장할 때
vector = embed_query("검색할 질문")                        # 찾을 때
```

| 규칙 | 이유 |
| --- | --- |
| `passage: `와 `query: `를 직접 붙이지 않는다 | 함수가 붙인다. 두 번 붙으면 검색이 나빠질 수 있다 |
| 저장할 글은 `embed_passages`, 질문은 `embed_query`를 쓴다 | e5 모델은 둘을 구분해서 배웠다 |
| 한 글은 512토큰까지만 넣는다 | 넘는 부분은 오류 없이 잘린다 |
| 저장할 때 `embedding_model`에 `MODEL_NAME`을 적는다 | 다른 모델로 만든 벡터와 섞이면 안 된다 |
| 거리는 코사인으로 비교한다 | 벡터 길이를 1로 맞춰 돌려준다 |

빈 글을 넣으면 `ValueError`가 난다. 처음 쓸 때 모델(약 471MB)을 내려받는다. 테스트는 가짜 모델을 써서 내려받지 않는다.

### 시험 결과 (12/31, 실제 모델)

직접 만든 쉬운 문장으로 확인했다. 정식 평가는 지식 베이스를 만든 뒤에 다시 한다.

| 질문 → 저장한 글 | 1등으로 맞음 |
| --- | --- |
| 영어 → 영어 (번역 RAG) | 28개 중 28개 |
| 한국어 → 한국어 (문서 QA) | 8개 중 7개 (나머지 1개는 2등) |
| 한국어 → 영어 | 8개 중 6개 |
| 한국어 → 한국어와 영어를 섞어 저장한 글 | 6개 중 3개 |

- 질문과 저장한 글은 같은 언어로 맞춘다. 한국어 글과 영어 글을 섞어 저장하면 같은 언어의 엉뚱한 글이 먼저 나올 수 있다.
- 누가 누구에게 했는지는 구분하지 못한다. "The wolf eats the girl."과 "The girl eats the wolf."를 거의 같게 본다. 부정문도 점수가 높게 나온다. 꼭 지킬 규칙은 검색에 맡기지 말고 지시문에 항상 넣는다.

### 서버에 올릴 때

| 항목 | 내용 |
| --- | --- |
| GPU | 필요 없다. CPU로 돌린다 |
| 메모리 | 프로세스 하나에 약 1.2GB (Windows 노트북에서 잰 값). 번역과 문서 QA가 따로 돌면 각각 쓴다 |
| 속도 | 처음 불러올 때 약 10초, 그다음은 질문 하나에 약 0.01초 (같은 노트북) |
| PyTorch | 리눅스에서는 CPU용을 먼저 설치한다. 그냥 설치하면 GPU용 파일까지 받아 몇 GB로 커진다 |
| 모델 파일 | 시연 중에 내려받지 않도록 미리 한 번 실행해 둔다 |

```bash
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r llm/rag/requirements.txt
python -c "from llm.rag.embedding import embed_query; embed_query('준비')"
```

AWS와 RunPod에서는 아직 돌려 보지 않았다. 위 설치 명령도 리눅스에서 실행해 보지는 못했다.

모델을 고른 이유는 [임베딩 PoC](../embedding_poc/README.md)에 있다.
