# 임베딩 모델 비교 PoC (SB-17, WBS 2.4.1)

번역 RAG에서 예문을 찾고, 팀 문서 QA에서 절을 찾을 무료 로컬 임베딩 모델을 고른다.
Chroma(메모리 모드, cosine)에 넣고 검색해 본다. 실제 저장소는 팀 지침대로 pgvector를 쓴다.

## 실행

```bash
pip install -r llm/embedding_poc/requirements.txt
python llm/embedding_poc/compare_embeddings.py        # docs/GUIDE.md 를 읽는다
```

결과는 `results/compare.json`에 저장된다(커밋하지 않음). 모델은 처음 실행 때 내려받는다(모델마다 90~470 MB).

## 시험

1. **영어 예문 찾기**: `examples.json`의 영어→글로스 예문 32개(100단어 안, 동화·동요 문체)를 넣고, 새 문장 14개(`queries.json` en)로 참고할 예문 5개를 찾는다. 정답(relevant)은 사람이 정한 기준이다.
2. **한국어 문서 찾기**: `docs/GUIDE.md`를 `##`/`###` 절로 나눠 넣고, 한국어 질문 10개(`queries.json` ko)로 답이 있는 절을 찾는다.

지표: Hit@5(5개 안에 정답이 하나라도), Recall@5, MRR(첫 정답 순위의 역수 평균).

## 결과 (2026-12-20, CPU)

| 모델 | 차원 | 크기 | 최대 토큰 | 질문당 | 영어 Hit@5 / Recall@5 / MRR | 한국어 Hit@5 / MRR |
|---|---|---|---|---|---|---|
| all-MiniLM-L6-v2 | 384 | 91 MB | 256 | 2.3 ms | 1.00 / 0.73 / 0.81 | 0.70 / 0.38 |
| bge-small-en-v1.5 | 384 | 133 MB | 512 | 3.6 ms | 1.00 / 0.70 / 0.84 | 0.50 / 0.34 |
| paraphrase-multilingual-MiniLM-L12-v2 | 384 | 471 MB | 128 | 3.3 ms | 1.00 / 0.67 / 0.82 | 1.00 / 0.82 |
| multilingual-e5-small | 384 | 471 MB | 512 | 4.0 ms | 0.93 / 0.64 / 0.70 | 1.00 / 0.82 |

- 영어 예문 찾기는 네 모델 모두 비슷하다. 한국어 문서 찾기는 다국어 모델 두 개만 잘한다.
- 후보: **multilingual-e5-small** (영어·한국어 모두, 최대 512토큰이라 긴 문서 절도 덜 잘림, 384차원). 최종 선택은 팀 결정(TEAM DECISION NEEDED). bge-m3 같은 큰 모델은 시험하지 않았다.
- 임베딩은 **주제 단어**를 따라가고 **문법**은 잘 못 본다. 예: "donkey does not want to work"(부정)로 찾으면 네 모델 모두 "donkey met a fox"를 1등으로 가져온다.
  → 제안: 예문은 임베딩으로 찾고, 문법 규칙(부정·의문사·예/아니오 질문·시간)은 `not`, 의문사, `?`, 시간 단어 같은 신호로 골라 함께 넣는다(하이브리드 검색).
- 문서 QA에서는 `목차` 절이 여러 질문에 1등으로 걸린다. 색인할 때 목차는 빼는 것이 좋다.
