"""어휘 100개에 없는 단어를 비슷한 어휘로 바꾸는 유의어 목록을 읽고 확인한다.

사용법 (레포 루트에서):
    python -m llm.vocab.synonyms

synonyms.csv의 rule 값
- replace: 단어만 보고 바꿔도 된다 (large → BIG)
- context: 문장 뜻을 봐야 한다. 단어만 보고 바꾸지 않는다 (mad는 '화난'일 때만 ANGRY)
- keep: 바꾸지 않는다. 다시 넣지 않도록 이유를 남긴다 (lion은 CAT이 아님)

API를 부르지 않는다 (비용 0).
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from llm.vocab.check_vocab import load_vocab

SYNONYMS = Path(__file__).resolve().parent / "synonyms.csv"
RULES = {"replace", "context", "keep"}


def load_synonyms(path: Path = SYNONYMS) -> list[dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def replacements(rows: list[dict[str, str]]) -> dict[str, str]:
    """단어만 보고 바꿔도 되는 것만 {대문자 단어: 글로스}로 돌려준다."""
    return {r["word"].upper(): r["gloss"] for r in rows if r["rule"] == "replace"}


def find_problems(
    rows: list[dict[str, str]], vocab: set[str], form_to_gloss: dict[str, str]
) -> list[str]:
    """목록의 잘못된 줄을 찾는다. gloss가 여러 개면 ;로 나눈다."""
    problems = [
        f"{word}: 두 번 이상 나옴"
        for word, n in Counter(r["word"] for r in rows).items() if n > 1
    ]
    for r in rows:
        word, rule = r["word"], r["rule"]
        targets = [g for g in r["gloss"].split(";") if g]
        if word != word.strip().lower() or not word:
            problems.append(f"{word!r}: 단어는 소문자로 적어야 함")
        if rule not in RULES:
            problems.append(f"{word}: 모르는 rule 값 {rule!r}")
        if word.upper() in vocab or word in form_to_gloss:
            problems.append(f"{word}: vocab_100.csv에 이미 있음")
        if rule == "keep" and targets:
            problems.append(f"{word}: keep은 gloss를 비워야 함")
        if rule == "replace" and len(targets) != 1:
            problems.append(f"{word}: replace는 gloss가 하나여야 함")
        if rule == "context" and not targets:
            problems.append(f"{word}: context는 gloss가 있어야 함")
        if rule != "replace" and not r["note"].strip():
            problems.append(f"{word}: {rule}은 note에 이유나 조건을 적어야 함")
        problems += [f"{word}: 어휘에 없는 글로스 {g}" for g in targets if g not in vocab]
    return problems


def main() -> None:
    vocab_rows, form_to_gloss = load_vocab()
    rows = load_synonyms()
    counts = Counter(r["rule"] for r in rows)
    print(f"유의어 {len(rows)}개: " + ", ".join(f"{k} {counts[k]}" for k in ("replace", "context", "keep")))
    problems = find_problems(rows, {r["gloss"] for r in vocab_rows}, form_to_gloss)
    for p in problems:
        print(f"[문제] {p}")
    if problems:
        raise SystemExit(1)
    print("문제 없음")


if __name__ == "__main__":
    main()
