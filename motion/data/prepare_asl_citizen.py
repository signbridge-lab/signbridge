"""ASL Citizen 압축 파일에서 어휘 단어 영상만 풀고 manifest를 만든다.

ASL Citizen은 Microsoft Research 라이선스라 각자 받는다(공유 금지, 프로젝트 종료 후 삭제).
받은 압축 파일과 ASL-LEX 표는 레포 밖 데이터 폴더(--data)에 둔다.
- <data>/asl-citizen/ASL_Citizen.zip  (압축 파일 그대로)
- <data>/asl-citizen/ASL_Citizen/splits/{train,val,test}.csv  (압축 파일 안의 splits 폴더를 풀어 둔 것)
- <data>/asllex/signdata-11-5-20.csv  (ASL-LEX 2.0 항목 표)

손짓 맞추기: 우리 글로스 → ASL-LEX 항목(EntryID) → ASL-LEX Code → ASL Citizen 영상.
- 찾는 이름: 출처 표에 clip이 있으면 clip만(I → me), 없으면 글로스와 vocab_100.csv의 english_forms.
- 이름마다 ASL-LEX 항목 'name'과 'name_숫자'를 찾고, ASL Citizen 영상이 가장 많은 항목 하나를 쓴다.
- 출처 표에서 ASL Citizen 개수가 모두 0이고 모션 DB도 ASL Citizen(P52)이 아니면 건너뛴다(SAY, SKY).
- 단어별 split 개수가 출처 표와 다르면 아무것도 쓰지 않고 실패한다.

출력: <data>/asl-citizen/videos/<GLOSS>/<영상 파일>, <data>/asl-citizen/videos/manifest.csv
(gloss, asllex_entry, split, participant, use, file, path). 이미 풀린 영상은 다시 풀지 않는다.

사용법 (레포 루트에서):
    python motion/data/prepare_asl_citizen.py --data C:/signbridge-data
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VOCAB = ROOT / "llm" / "vocab" / "vocab_100.csv"
DEFAULT_TABLE = Path(__file__).with_name("vocab_sources.csv")
SEED_SIGNER = "P52"
SPLITS = ("train", "val", "test")
FIELDS = ["gloss", "asllex_entry", "split", "participant", "use", "file", "path"]


def read_csv(path: Path, encoding: str = "utf-8-sig") -> list[dict[str, str]]:
    with path.open(encoding=encoding, errors="replace") as f:
        return list(csv.DictReader(f))


def search_names(vocab_row: dict[str, str], table_row: dict[str, str]) -> list[str]:
    """ASL-LEX에서 찾을 이름들. clip이 있으면 clip만 쓴다."""
    clip = table_row.get("clip", "").strip()
    if clip:
        names = [clip]
    else:
        names = [vocab_row["gloss"]]
        names += [x for x in vocab_row.get("english_forms", "").split(";") if x.strip()]
    return list(
        dict.fromkeys(
            n.strip().lower().replace("-", "_").replace(" ", "_") for n in names
        )
    )


def matching_entries(names: list[str], entry_ids: list[str]) -> list[str]:
    """이름마다 ASL-LEX 항목 'name' 또는 'name_숫자'를 찾는다(대소문자 무시)."""
    hits: list[str] = []
    for name in names:
        pattern = re.compile(re.escape(name) + r"(_\d+)?", re.IGNORECASE)
        hits += [e for e in entry_ids if pattern.fullmatch(e)]
    return list(dict.fromkeys(hits))


def skip_citizen(table_row: dict[str, str]) -> bool:
    """출처 표상 ASL Citizen을 전혀 쓰지 않는 단어인지 본다."""
    no_videos = all(int(table_row[f"citizen_{s}"]) == 0 for s in SPLITS)
    return no_videos and table_row["motion_db"].strip() != SEED_SIGNER


def plan_rows(
    vocab: list[dict[str, str]],
    tables: dict[str, dict[str, str]],
    lex: dict[str, dict[str, str]],
    citizen: dict[str, list[tuple[str, str, str]]],
) -> tuple[list[dict[str, str]], list[str]]:
    """단어마다 고른 ASL-LEX 항목의 영상 목록과, 출처 표와 개수가 다른 단어를 돌려준다."""
    entry_ids = list(lex)
    rows: list[dict[str, str]] = []
    problems: list[str] = []
    for v in vocab:
        gloss = v["gloss"]
        table = tables[gloss]
        if skip_citizen(table):
            continue
        entries = matching_entries(search_names(v, table), entry_ids)
        keys = [(e, lex[e]["Code"].strip()) for e in entries if lex[e]["Code"].strip()]
        keys = keys or [(gloss, "GLOSS:" + gloss)]
        entry, code = max(keys, key=lambda k: len(citizen.get(k[1], [])))
        videos = citizen.get(code, [])
        got = Counter(s for s, p, _ in videos if p != SEED_SIGNER)
        want = {s: int(table[f"citizen_{s}"]) for s in SPLITS}
        if any(got[s] != want[s] for s in SPLITS):
            problems.append(f"{gloss}({entry}): 영상 {dict(got)}, 표 {want}")
        for split, participant, file in videos:
            use = "motion_db" if participant == SEED_SIGNER else "train_eval"
            rows.append(
                {
                    "gloss": gloss,
                    "asllex_entry": entry,
                    "split": split,
                    "participant": participant,
                    "use": use,
                    "file": file,
                }
            )
    return rows, problems


def read_citizen_splits(folder: Path) -> dict[str, list[tuple[str, str, str]]]:
    """ASL-LEX Code(없으면 'GLOSS:<이름>') → [(split, 수어자, 영상 파일)]."""
    citizen: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for split in SPLITS:
        for r in read_csv(folder / f"{split}.csv", encoding="utf-8"):
            key = r["ASL-LEX Code"].strip() or "GLOSS:" + r["Gloss"].strip().upper()
            citizen[key].append(
                (split, r["Participant ID"].strip(), r["Video file"].strip())
            )
    return citizen


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True, help="레포 밖 데이터 폴더")
    parser.add_argument("--vocab", type=Path, default=DEFAULT_VOCAB)
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument(
        "--manifest", type=Path, help="기본: <data>/asl-citizen/videos/manifest.csv"
    )
    args = parser.parse_args(argv)

    base = args.data / "asl-citizen"
    videos_dir = base / "videos"
    manifest = args.manifest or videos_dir / "manifest.csv"
    vocab = read_csv(args.vocab)
    tables = {r["gloss"]: r for r in read_csv(args.table)}
    lex = {
        r["EntryID"]: r for r in read_csv(args.data / "asllex" / "signdata-11-5-20.csv")
    }
    citizen = read_citizen_splits(base / "ASL_Citizen" / "splits")

    rows, problems = plan_rows(vocab, tables, lex, citizen)
    if problems:
        print("출처 표와 개수가 다름(아무것도 쓰지 않음):", *problems, sep="\n  ")
        return 1

    with zipfile.ZipFile(base / "ASL_Citizen.zip") as z:
        for row in rows:
            target = videos_dir / row["gloss"] / row["file"]
            row["path"] = str(target)
            if target.exists() and target.stat().st_size > 0:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with (
                z.open("ASL_Citizen/videos/" + row["file"]) as src,
                target.open("wb") as dst,
            ):
                shutil.copyfileobj(src, dst)

    manifest.parent.mkdir(parents=True, exist_ok=True)
    with manifest.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    uses = Counter(r["use"] for r in rows)
    print(
        f"단어 {len({r['gloss'] for r in rows})}개, 영상 {len(rows)}개 "
        f"(모션 DB {uses['motion_db']}, 학습·평가 {uses['train_eval']}) -> {manifest}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
