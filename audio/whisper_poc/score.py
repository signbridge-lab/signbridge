"""받아 적은 결과를 정답 가사(lyrics/)와 비교해 단어 오류율(WER)을 낸다.

WER = (바뀐 단어 + 빠진 단어 + 더해진 단어) / 정답 단어 수
사용: python score.py [모델 이름, 기본 small]
"""
import difflib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SONGS = ("1_twinkle", "2_jingle_bells", "3_mary")


def words(text):
    """소문자로 바꾸고, 옛말 표기(o'er)와 하이픈·아포스트로피를 정리해 단어 목록을 만든다."""
    t = text.lower().replace("\u2019", "'").replace("o'er", "over").replace("-", " ")
    return re.findall(r"[a-z0-9]+", t.replace("'", ""))


def count(ref, hyp):
    """편집 거리로 (전체 오류, 바뀜, 빠짐, 더해짐)을 센다."""
    row = [(j, 0, 0, j) for j in range(len(hyp) + 1)]
    for i, r in enumerate(ref, 1):
        new = [(i, 0, i, 0)]
        for j, h in enumerate(hyp, 1):
            a, b, c = row[j - 1], row[j], new[j - 1]
            new.append(min((a[0] + (r != h), a[1] + (r != h), a[2], a[3]),
                           (b[0] + 1, b[1], b[2] + 1, b[3]),
                           (c[0] + 1, c[1], c[2], c[3] + 1)))
        row = new
    return row[-1]


def main(name="small"):
    total = {}
    for song in SONGS:
        ref = words((HERE / "lyrics" / f"{song}.txt").read_text(encoding="utf-8-sig"))
        for kind in ("original", "vocals"):
            d = json.loads((HERE / "work" / "transcripts" / f"{song}_{kind}_{name}.json").read_text(encoding="utf-8"))
            hyp = words(" ".join(s["text"] for s in d["segments"]))
            e, s, dl, ins = count(ref, hyp)
            acc = total.setdefault(kind, [0, 0])
            acc[0] += e
            acc[1] += len(ref)
            print(f"\n### {song} {kind}: 정답 {len(ref)} 오류 {e} (바뀜 {s} 빠짐 {dl} 더해짐 {ins}) WER {e / len(ref):.1%}")
            for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_opcodes():
                if op != "equal":
                    print("  ", " ".join(ref[i1:i2]) or "-", "=>", " ".join(hyp[j1:j2]) or "-")
    for kind, (e, n) in total.items():
        print(kind, f"합계 {e}/{n} = {e / n:.1%}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
