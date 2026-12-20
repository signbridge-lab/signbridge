"""임베딩 모델 비교 PoC (SB-17, WBS 2.4.1).

무료 로컬 임베딩 모델 여러 개로 같은 시험을 본다.
1) 영어 예문 검색: 예문 32쌍을 Chroma에 넣고, 새 문장 14개로 비슷한 예문 5개를 찾는다.
2) 한국어 문서 검색: 팀 문서(docs/GUIDE.md)를 절 단위로 넣고, 한국어 질문 10개로 답이 있는 절을 찾는다.
지표: Hit@5(참고할 예문이 5개 안에 하나라도), Recall@5, MRR(첫 정답 순위의 역수 평균), 속도, 크기.
사용: python compare_embeddings.py  (저장소의 docs/GUIDE.md 를 읽는다)
"""
import json
import re
import statistics as st
import sys
import time
from pathlib import Path

import chromadb
from sentence_transformers import SentenceTransformer

HERE = Path(__file__).resolve().parent
MODELS = [
    # (이름, 질문 앞에 붙이는 말, 문서 앞에 붙이는 말)
    ("sentence-transformers/all-MiniLM-L6-v2", "", ""),
    ("BAAI/bge-small-en-v1.5", "", ""),
    ("sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", "", ""),
    ("intfloat/multilingual-e5-small", "query: ", "passage: "),
]
K = 5


def sections(md):
    """## 와 ### 제목 기준으로 절을 나눈다."""
    out, title, buf = [], None, []
    for line in md.splitlines():
        m = re.match(r"^#{2,3} (.+)", line)
        if m:
            if title and "\n".join(buf).strip():
                out.append((title, "\n".join(buf).strip()))
            title, buf = m.group(1).strip(), []
        elif title:
            buf.append(line)
    if title and "\n".join(buf).strip():
        out.append((title, "\n".join(buf).strip()))
    return out


def score(ranked, relevant):
    top = ranked[:K]
    hit = any(r in relevant for r in top)
    rec = sum(r in relevant for r in top) / min(len(relevant), K)
    rr = next((1 / (i + 1) for i, r in enumerate(ranked) if r in relevant), 0.0)
    return hit, rec, rr


def main(guide_path):
    ex = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))["examples"]
    qs = json.loads((HERE / "queries.json").read_text(encoding="utf-8"))
    secs = sections(Path(guide_path).read_text(encoding="utf-8"))
    client = chromadb.EphemeralClient()
    rows, detail = [], {}
    for name, qp, dp in MODELS:
        t0 = time.time()
        m = SentenceTransformer(name, device="cpu")
        load_s = time.time() - t0
        dim = m.get_sentence_embedding_dimension()
        size_mb = sum(p.numel() for p in m.parameters()) * 4 / 1e6
        def enc(texts, pre, m=m):
            return m.encode([pre + t for t in texts], normalize_embeddings=True).tolist()

        short = name.split("/")[-1]

        # 1) 영어 예문 검색
        col = client.create_collection(f"ex_{short}"[:60], metadata={"hnsw:space": "cosine"})
        col.add(ids=[e["id"] for e in ex], documents=[e["en"] for e in ex], embeddings=enc([e["en"] for e in ex], dp))
        t1 = time.time()
        qv = enc([q["text"] for q in qs["en"]], qp)
        per_q = (time.time() - t1) / len(qs["en"]) * 1000
        res = col.query(query_embeddings=qv, n_results=len(ex))
        en = [score(ids, set(q["relevant"])) for ids, q in zip(res["ids"], qs["en"])]
        detail[short] = {q["id"]: ids[:K] for ids, q in zip(res["ids"], qs["en"])}

        # 2) 한국어 문서 검색 (절 제목 + 본문, 모델이 받는 길이를 넘으면 잘린다)
        col2 = client.create_collection(f"doc_{short}"[:60], metadata={"hnsw:space": "cosine"})
        col2.add(ids=[str(i) for i in range(len(secs))], documents=[t for t, _ in secs],
                 embeddings=enc([f"{t}\n{b}" for t, b in secs], dp))
        res2 = col2.query(query_embeddings=enc([q["text"] for q in qs["ko"]], qp), n_results=len(secs))
        ko = [score([secs[int(i)][0] for i in ids], set(q["answer"])) for ids, q in zip(res2["ids"], qs["ko"])]
        detail[short + "_ko"] = {q["id"]: [secs[int(i)][0] for i in ids[:3]] for ids, q in zip(res2["ids"], qs["ko"])}

        avg = lambda xs, j: st.mean(x[j] for x in xs)
        rows.append({"model": short, "dim": dim, "size_mb": round(size_mb), "max_tokens": m.max_seq_length,
                     "load_s": round(load_s, 1), "ms_per_query": round(per_q, 1),
                     "en_hit5": round(avg(en, 0), 2), "en_recall5": round(avg(en, 1), 2), "en_mrr": round(avg(en, 2), 2),
                     "ko_hit5": round(avg(ko, 0), 2), "ko_mrr": round(avg(ko, 2), 2)})
        print(rows[-1], flush=True)

    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "compare.json").write_text(json.dumps({"rows": rows, "top": detail, "sections": len(secs)},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else HERE.parents[1] / "docs" / "GUIDE.md")
