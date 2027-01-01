# llm/ — LLM

- 담당: 박은서
- 하는 일: LLM 글로스 워커, 번역 RAG(`llm/rag/`), 평가·자동 채점
- 지침: [docs/guides/02-audio-llm.md](../docs/guides/02-audio-llm.md)
- 규칙: 평가 100문장은 지식 베이스에 넣지 않는다.

- [model_compare/](model_compare/README.md): LLM 모델 비교
- [vocab/](vocab/README.md): 어휘 100개
- [eval/](eval/README.md): 정답 글로스 100문장
- [prompt_poc/](prompt_poc/README.md): 글로스 지시문 비교 PoC, NOT 위치 규칙 제안
- [embedding_poc/](embedding_poc/README.md): 임베딩 모델 비교 PoC
- [rag/](rag/README.md): 번역 RAG, 공통 임베딩 함수
- [worker/](worker/README.md): 글로스 워커 `POST /gloss`
