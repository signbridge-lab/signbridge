"""팀 문서 QA 봇 명령줄.

사용법 (레포 루트에서):
    python -m docqa chunks                       # 문서를 나눈 결과 요약
    python -m docqa chunks --out build/docqa-chunks.jsonl
    python -m docqa index                        # 새 색인을 만들어 쓰던 색인과 교체 (Chroma 필요)
    python -m docqa rollback                     # 바로 전 색인으로 되돌리기 (Chroma 필요)
    python -m docqa search "AWS 월 한도는?"      # 질문에 맞는 조각 5개 보기 (Chroma 필요)
    python -m docqa ask "AWS 월 한도는?"         # 문서를 근거로 답하기 (Chroma, Ollama 필요)
    python -m docqa eval --prompts v1 v2         # 프롬프트 판별 점수 비교 (Ollama 필요)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from functools import partial
from pathlib import Path

from docqa.answer import ask, record
from docqa.chunking import MAX_TOKENS, drop_repeats, split_document
from docqa.documents import load_documents
from docqa.evaluate import RULE_CASES, run
from docqa.members import ROLES, UNKNOWN, Member
from docqa.prompt import DEFAULT_VERSION
from docqa.store import MODEL, build, connect, rollback, search, swap

ANSWERS = Path("build/docqa-answers.jsonl")


def token_counter():
    """임베딩 모델의 토크나이저로 길이를 잰다. 처음 실행할 때 약 17MB를 내려받는다."""
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_pretrained(MODEL)
    tokenizer.no_truncation()
    return lambda text: len(tokenizer.encode(text, add_special_tokens=False).ids)


def show_chunks(out: Path | None, *, save: bool = False) -> int:
    count = token_counter()
    docs, skipped = load_documents()
    chunks, repeated = drop_repeats(c for doc in docs for c in split_document(doc, count))
    sizes = defaultdict(list)
    for chunk in chunks:
        sizes[chunk.source_path].append(count(chunk.text))
    print("조각  평균  최대  문서")
    for doc in docs:
        tokens = sizes[doc.source_path]
        average = sum(tokens) / len(tokens) if tokens else 0
        print(f"{len(tokens):4d}  {average:4.0f}  {max(tokens, default=0):4d}  {doc.source_path}")
    print(f"문서 {len(docs)}개, 조각 {len(chunks)}개 (한 조각 최대 {MAX_TOKENS}토큰)")
    print(f"다른 문서와 본문이 같아 뺀 조각 {repeated}개")
    for reason in skipped:
        print(f"[제외] {reason}")
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(asdict(c), ensure_ascii=False) + "\n" for c in chunks)
        print(f"저장: {out}")
    if save and chunks:
        from llm.rag.embedding import embed_passages

        client = connect()
        saved = build(client, chunks, embed_passages)
        swap(client)
        print(f"색인 교체: 조각 {saved}개. 되돌리려면 python -m docqa rollback")
    return 1 if skipped or not chunks else 0


def show_search(question: str) -> int:
    from llm.rag.embedding import embed_query

    for chunk in search(connect(), question, embed_query):
        print(f"\n[{chunk.source_path} · {chunk.section_title}]\n{chunk.text}")
    return 0


def show_answer(question: str, name: str | None) -> int:
    from llm.rag.embedding import embed_query

    answer = ask(
        question,
        partial(search, connect(), embed=embed_query),
        Member(name, ROLES[name]) if name else UNKNOWN,
        sources_if_down=True,
    )
    record(ANSWERS, answer)
    print(answer.answer)
    print(f"({answer.model}, {answer.seconds:.1f}초)")
    return 0 if answer.raw_answer else 1


def show_rollback() -> int:
    rollback(connect())
    print("바로 전 색인으로 되돌림")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m docqa")
    commands = parser.add_subparsers(dest="command", required=True)
    chunks = commands.add_parser("chunks", help="문서를 나눈 결과를 확인한다")
    chunks.add_argument("--out", type=Path, help="조각을 JSONL 파일로 저장")
    commands.add_parser("index", help="새 색인을 만들어 쓰던 색인과 바꾼다")
    commands.add_parser("rollback", help="바로 전 색인으로 되돌린다")
    find = commands.add_parser("search", help="질문에 맞는 조각을 찾아 보여 준다")
    find.add_argument("question")
    question = commands.add_parser("ask", help="팀 문서를 근거로 질문에 답한다")
    question.add_argument("question")
    question.add_argument("--member", choices=ROLES, help='묻는 사람. "내 일"을 물을 때 쓴다')
    evaluate = commands.add_parser("eval", help="프롬프트 판별로 같은 질문을 돌려 비교한다")
    evaluate.add_argument("--prompts", nargs="+", default=[DEFAULT_VERSION], help="예: v1 v2")
    evaluate.add_argument("--questions", type=Path, default=RULE_CASES, help="질문 묶음 JSON")
    evaluate.add_argument("--out", type=Path, default=Path("build/docqa-eval.jsonl"))
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # Windows 콘솔에서 한글이 깨지지 않게 한다
        sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "eval":
        run(args.prompts, args.questions, args.out)
        return 0
    if args.command == "chunks":
        return show_chunks(args.out)
    try:
        if args.command == "search":
            return show_search(args.question)
        if args.command == "ask":
            return show_answer(args.question, args.member)
        if args.command == "rollback":
            return show_rollback()
        return show_chunks(None, save=True)
    except RuntimeError as error:
        print(error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
