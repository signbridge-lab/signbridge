"""어휘 목록이 동화·동요 원고를 얼마나 덮는지 확인한다.

사용법 (레포 루트에서):
    python -m llm.vocab.check_vocab

하는 일
- vocab_100.csv: 개수, 중복 글로스, 중복 영어 형태, 글로스 표기 규칙(^[A-Z][A-Z0-9-]*$) 확인
- motion/data/vocab_sources.csv (황유민 님 단어별 출처 표, 읽기만 함): 모션 데이터가 적거나
  다른 손짓 클립을 쓰는 단어 표시
- texts/*.md: 문장마다 내용어가 어휘 안에 드는 비율 계산 (지침서 기준 80% 이상)
- coverage.csv: 문장별 결과 저장

API를 부르지 않는다 (비용 0).
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SOURCES = REPO / "motion" / "data" / "vocab_sources.csv"
GLOSS_RE = re.compile(r"^[A-Z][A-Z0-9-]*$")

# 글로스 규칙상 수어로 옮기지 않는 단어 (관사, be동사, do 조동사, 일부 전치사·접속사)
DROP = {
    "a", "an", "the",
    "is", "are", "am", "be",
    "does", "do", "did",
    "to", "of", "and", "so", "at",
}
# 지문자(fingerspell)로 처리하는 이름
NAMES = {"geppetto", "pinocchio"}
# 두 단어가 글로스 하나가 되는 경우: 첫 단어 → 뒤에 붙는 단어
PHRASES = {"wakes": "up", "wake": "up", "every": "day"}
# 부정하는 no가 넘어가지 않는 경계 (다른 절의 동사 앞에 NOT을 두지 않게)
CLAUSE_BREAKS = {"BUT", "THEN"}
# 질문에서는 의문사를 맨 끝에 둔다 (제안서 0002)
WH_GLOSSES = {"WHERE", "WHAT", "HOW"}
# "tells a lie"는 세 단어지만 손짓은 LIE 하나다
TELL_LIE = re.compile(r"\b(?:tells?|told)\s+(?:a\s+)?lies?\b")
# "How I wonder"의 how는 느낌을 더하는 말이라 옮기지 않는다 (제안서 0002)
HOW_WONDER = re.compile(r"\bhow\s+(?=i\s+wonder\b)")
# "I wonder what ..."은 질문이 아니어도 의문사를 끝에 둔다 (제안서 0002)
WONDER_WH = re.compile(r"\bwonder\s+(?:where|what|how)\b")
# 책 원고의 둥근 따옴표를 곧은 따옴표로 바꿔 같은 문장으로 다룬다
STRAIGHT_QUOTES = str.maketrans("“”‘’", "\"\"''")
# "..." he says / "..." says the fairy: 말하는 사람을 먼저 쓴다 (2026-12-31 김형준 결정)
QUOTE_THEN_SPEAKER = re.compile(
    r'^"(?P<quote>[^"]+)"\s+(?:(?P<who>[\w ]+?)\s+(?:says|said)|(?:says|said)\s+(?P<who2>[\w ]+))\.?$',
    re.IGNORECASE,
)
# "..., my son", "..., my small boy"처럼 끝에서 부르는 말도 앞에 쓴다.
# 사이에는 꾸미는 말만 받는다: "..., my son runs"는 부르는 말이 아니라 문장이다
CALLED_LAST = re.compile(
    r"^(?P<rest>.+),\s+"
    r"(?P<called>my\s+(?:(?:old|poor|good|bad|big|small|little|real|dear|happy|sad)\s+)*\w+)"
    r"(?P<end>[,.!?]*)$",
    re.IGNORECASE,
)
MIN_COVERAGE = 0.8
MIN_TRAIN = 30  # 학습 영상이 이보다 적으면 인식이 불안할 수 있다


def load_vocab() -> tuple[list[dict], dict[str, str]]:
    with open(HERE / "vocab_100.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    form_to_gloss: dict[str, str] = {}
    for r in rows:
        for form in r["english_forms"].split(";"):
            form = form.strip().lower()
            if form in form_to_gloss and form_to_gloss[form] != r["gloss"]:
                print(f"[경고] 영어 형태 '{form}'가 {form_to_gloss[form]}와 {r['gloss']}에 겹침")
            form_to_gloss[form] = r["gloss"]
    return rows, form_to_gloss


def load_sources() -> dict[str, dict]:
    """단어별 출처 표. clip 열은 실제로 쓰는 영상 이름이고, 글로스와 같으면 비어 있다."""
    with open(SOURCES, encoding="utf-8-sig", newline="") as f:
        out = {}
        for r in csv.DictReader(f):
            out[r["gloss"].strip()] = {**r, "clip": r["clip"].strip()}
        return out


def split_sentences(path: Path) -> list[tuple[str, str]]:
    """'## 숫자' 단위(쪽·줄)로 나누고, 그 안을 문장으로 나눈다."""
    text = path.read_text(encoding="utf-8")
    out = []
    for block in re.split(r"^## ", text, flags=re.MULTILINE)[1:]:
        num, body = block.split("\n", 1)
        for sent in re.split(r"(?<=[.!?])\s+", body.strip()):
            if re.search(r"[A-Za-z]", sent):
                out.append((num.strip(), sent.strip()))
    return out


def place_not(glosses: list[str], index: int, verbs: set[str]) -> list[str]:
    """index 자리의 NO(no + 명사)를 NOT으로 바꿔 부정하는 단어 앞에 둔다 (제안서 0003).

    같은 절에서 앞쪽의 가장 가까운 동사, 없으면 뒤쪽 첫 동사 앞에 둔다.
    동사가 없으면 제자리(명사 앞)에 둔다.
    """
    before, after = glosses[:index], glosses[index + 1:]
    for i in range(len(before) - 1, -1, -1):
        if before[i] in CLAUSE_BREAKS:
            break
        if before[i] in verbs:
            return before[:i] + ["NOT"] + before[i:] + after
    for i, g in enumerate(after):
        if g in CLAUSE_BREAKS:
            break
        if g in verbs:
            return before + after[:i] + ["NOT"] + after[i:]
    return before + ["NOT"] + after


def move_wh_last(glosses: list[str]) -> list[str]:
    """질문의 첫 의문사를 맨 끝으로 옮긴다. 의문사가 없으면 그대로 둔다."""
    for i, g in enumerate(glosses):
        if g in WH_GLOSSES:
            return glosses[:i] + glosses[i + 1:] + [g]
    return glosses


def speaker_first(sentence: str) -> list[str]:
    """대화는 말하는 사람, 부르는 말, 한 말 순서로 나눈다. 대화가 아니면 물음표에서만 나눈다.

    조각마다 따로 옮기므로 NOT과 의문사가 다른 조각으로 넘어가지 않는다.
    """
    m = QUOTE_THEN_SPEAKER.match(sentence.strip())
    if not m:
        return re.split(r"(?<=\?)", sentence)
    parts = [f"{m['who'] or m['who2']} says"]
    quote = m["quote"]
    if called := CALLED_LAST.match(quote):
        parts.append(called["called"])
        quote = called["rest"] + called["end"]
    return parts + re.split(r"(?<=\?)", quote)


def analyze(
    sentence: str, form_to_gloss: dict[str, str], verbs: set[str]
) -> tuple[list[str], list[str]]:
    """문장을 글로스로 옮긴다. 대화와 물음표에서 나눠 질문과 "wonder what" 부분에만 의문사 규칙을 쓴다."""
    glosses, oov = [], []
    for part in speaker_first(sentence.translate(STRAIGHT_QUOTES)):
        g, o = analyze_part(part, form_to_gloss, verbs)
        wh_last = part.endswith("?") or WONDER_WH.search(part.lower())
        glosses += move_wh_last(g) if wh_last else g
        oov += o
    return glosses, oov


def analyze_part(
    sentence: str, form_to_gloss: dict[str, str], verbs: set[str]
) -> tuple[list[str], list[str]]:
    sentence = HOW_WONDER.sub("", TELL_LIE.sub("lie", sentence.lower()))
    # "No."나 "No, ..."처럼 바로 뒤에 문장 부호가 오면 대답이라 NO 그대로 둔다
    negating = [bool(m[1]) for m in re.finditer(r"\bno\b(\s+[a-z])?", sentence)]
    words = re.findall(r"[a-z']+", sentence)
    glosses, oov = [], []
    not_at = []
    skip_next = None
    for w in words:
        if skip_next and w == skip_next:
            skip_next = None
            continue
        skip_next = None
        if w in DROP:
            continue
        if w in NAMES:
            glosses.append(f"fs-{w.upper()}")
            continue
        if w == "no" and negating.pop(0):
            not_at.append(len(glosses))
        if w in form_to_gloss:
            glosses.append(form_to_gloss[w])
            skip_next = PHRASES.get(w)
        else:
            oov.append(w)
    for i in not_at:  # NO 하나가 NOT 하나로 바뀌어 길이는 그대로다
        glosses = place_not(glosses, i, verbs)
    return glosses, oov


def main() -> None:
    rows, form_to_gloss = load_vocab()
    sources = load_sources()
    glosses = [r["gloss"] for r in rows]
    verbs = {r["gloss"] for r in rows if r["category"] == "행동"}

    print(f"어휘 개수: {len(glosses)} (고유 {len(set(glosses))})")
    for g, n in Counter(glosses).items():
        if n > 1:
            print(f"[경고] 중복 글로스: {g}")
    for g in glosses:
        if not GLOSS_RE.match(g):
            print(f"[경고] 글로스 표기 규칙 위반: {g}")

    used: Counter[str] = Counter()
    oov_all: Counter[str] = Counter()
    report = []
    for path in sorted((HERE / "texts").glob("*.md")):
        for num, sent in split_sentences(path):
            g, oov = analyze(sent, form_to_gloss, verbs)
            content = len(g) + len(oov)
            cov = len(g) / content if content else 1.0
            used.update(x for x in g if not x.startswith("fs-"))
            oov_all.update(oov)
            report.append({
                "text": path.stem, "unit": num, "sentence": sent,
                "gloss_guess": " ".join(g), "oov": " ".join(oov),
                "coverage": f"{cov:.2f}",
            })

    with open(HERE / "coverage.csv", "w", encoding="utf-8-sig", newline="") as f:
        # 줄바꿈을 \n으로 고정: 운영체제마다 결과 파일이 달라지지 않게
        w = csv.DictWriter(f, fieldnames=list(report[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(report)

    low = [r for r in report if float(r["coverage"]) < MIN_COVERAGE]
    print(f"\n문장 {len(report)}개 중 80% 미만: {len(low)}개")
    for r in low:
        print(f"  {r['text']} {r['unit']}쪽 ({r['coverage']}): {r['sentence']}  → 없는 단어: {r['oov']}")
    print(f"어휘에 없는 단어: {dict(oov_all) or '없음'}")
    print(f"원고에 한 번도 안 나오는 어휘: {[g for g in glosses if g not in used] or '없음'}")

    print("\n모션 데이터 확인이 필요한 단어")
    for g in glosses:
        s = sources.get(g)
        if s is None:
            print(f"  {g}: 출처 표에 없음 (데이터 찾기 필요)")
        elif int(s["total"]) < MIN_TRAIN:
            print(f"  {g}: 학습 영상 {s['total']}개, 모션 DB {s['motion_db']}")
        elif s["clip"]:
            print(f"  {g}: {s['clip']} 클립 사용 ({s['change']})")
    print(f"\n문장별 결과: {HERE / 'coverage.csv'}")


if __name__ == "__main__":
    main()
