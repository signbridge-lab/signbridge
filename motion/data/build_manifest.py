"""단어별 출처 표에 맞춰 키포인트 추출에 쓸 영상 목록(manifest CSV)을 만든다.

입력은 모두 레포 밖 데이터 폴더(--data)에 있다. 영상은 레포에 넣지 않는다.
- ASL Citizen: <data>/asl-citizen/videos/manifest.csv  (gloss, asllex_entry, split, participant, use, file, path)
- WLASL:       <data>/wlasl/videos/manifest.csv, manifest_youtube.csv  (gloss, video_id, signer_id, split, path)
- PopSign:     <data>/popsign/<폴더>/<split>/<파일>  (받을 영상은 popsign_picks.csv, download_popsign.py로 받음)
- 단어별 출처 표: --table, 기본값은 이 폴더의 vocab_sources.csv
  (gloss, clip, motion_db, wlasl, citizen_*, popsign_*). 단어 목록은 llm/vocab/vocab_100.csv와 같다.
  clip은 데이터셋이 같은 손짓을 다른 이름으로 부를 때 그 이름이다(예: I → ASL Citizen의 ME).
- 이 폴더의 품질 정리 목록 (check_quality.py 기준, #96)
  exclude_videos.csv: 손 인식이 심각하게 낮아 학습·평가에서 빼는 ASL Citizen·WLASL 영상
  popsign_picks.csv: 쓸 PopSign 영상 (한 손 수어 단어만, 손 인식 통과한 영상)
  wlasl_signer_split.csv: WLASL 수어자별 split (원래 split은 영상 기준이라 수어자 기준으로 다시 나눔)

규칙
- role=motion_db: 모션 DB용 영상(단어당 1개). ASL Citizen 기준 수어자 P52, 표에서 motion_db=WLASL이면
  WLASL 직접 링크 영상 중 해상도가 가장 큰 것. 모션 DB 영상은 인식 모델 학습·평가에 쓰지 않는다.
- role=train_eval: 학습·평가용. WLASL은 표의 개수만큼 직접 링크 영상 → 유튜브 순, video_id 순으로 고른다.
- 표의 개수와 실제 목록이 다르면 경고를 내고, --strict면 실패한다.
- 같은 데이터셋에서 한 수어자의 학습·평가 영상이 여러 split에 나뉘면 --strict 없이도 실패한다
  (같은 사람이 학습과 평가에 섞이면 점수가 부풀려진다).
- ASL Citizen 영상의 원래 항목 이름(asllex_entry, 예: me, eat_1)이 우리 글로스나 표의 clip과 다르면
  잘못 분류된 영상으로 보고 같은 방식으로 경고·실패한다.

사용법 (레포 루트에서):
    python motion/data/build_manifest.py --data C:/signbridge-data \
        --words HAPPY,SAD,BOOK,FISH,SKY --out C:/signbridge-data/manifests/test5.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

FIELDS = ["gloss", "dataset", "video_id", "signer", "split", "role", "path"]
SEED_SIGNER = "P52"
HERE = Path(__file__).parent
DEFAULT_TABLE = HERE / "vocab_sources.csv"
DEFAULT_EXCLUDE = HERE / "exclude_videos.csv"
DEFAULT_PICKS = HERE / "popsign_picks.csv"
DEFAULT_WLASL_SPLIT = HERE / "wlasl_signer_split.csv"


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def table_gloss(raw: str) -> str:
    """표의 'FAIRY→WOMAN' 같은 표기는 앞쪽(우리 글로스)만 쓴다."""
    return raw.split("→")[0].strip()


def citizen_label(entry: str) -> str:
    """ASL-LEX 항목 이름을 글로스 표기로 바꾼다: 'me'→'ME', 'eat_1'→'EAT', 'wake_up'→'WAKE-UP'.

    끝의 '_숫자'는 같은 단어의 항목 번호라 뺀다.
    """
    return (
        re.sub(r"_\d+$", "", entry.strip()).replace("_", "-").replace(" ", "-").upper()
    )


def label_problems(
    citizen: list[dict[str, str]], tables: dict[str, dict[str, str]], words: list[str]
) -> list[str]:
    """ASL Citizen 영상의 원래 이름이 우리 글로스나 표의 clip과 맞지 않는 것을 찾는다."""
    bad: Counter[tuple[str, str]] = Counter()
    for r in citizen:
        if r["gloss"] not in words:
            continue
        allowed = {r["gloss"], tables[r["gloss"]].get("clip", "").strip().upper()}
        if r["label"] not in allowed:
            bad[r["gloss"], r["label"]] += 1
    return [
        f"{gloss}: ASL Citizen '{label}' 영상 {n}개가 글로스·clip과 다름"
        for (gloss, label), n in sorted(bad.items())
    ]


def citizen_rows(data: Path, exclude: set[tuple[str, str]]) -> list[dict[str, str]]:
    rows = []
    for r in read_csv(data / "asl-citizen" / "videos" / "manifest.csv"):
        if ("asl_citizen", Path(r["file"]).stem) in exclude:
            continue
        rows.append(
            {
                "gloss": r["gloss"],
                "label": citizen_label(r["asllex_entry"]),
                "dataset": "asl_citizen",
                "video_id": Path(r["file"]).stem,
                "signer": r["participant"],
                "split": r["split"],
                "role": "motion_db"
                if r["participant"] == SEED_SIGNER
                else "train_eval",
                "path": r["path"],
            }
        )
    return rows


def video_area(path: str) -> int:
    import cv2

    cap = cv2.VideoCapture(path)
    area = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) * cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return area


def pick_wlasl(
    candidates: list[dict[str, str]], n_train: int, need_motion: bool, area=video_area
) -> list[dict[str, str]]:
    """한 단어의 WLASL 후보에서 모션 DB 1개(필요하면)와 학습·평가 n_train개를 고른다."""
    ordered = sorted(
        candidates, key=lambda r: (r["youtube"] == "1", int(r["video_id"]))
    )
    picked = []
    if need_motion:
        direct = [r for r in ordered if r["youtube"] == "0"] or ordered
        best = max(direct, key=lambda r: area(r["path"]))
        picked.append({**best, "role": "motion_db"})
        ordered = [r for r in ordered if r is not best]
    picked += [{**r, "role": "train_eval"} for r in ordered[:n_train]]
    return picked


def wlasl_candidates(
    data: Path, exclude: set[tuple[str, str]]
) -> dict[str, list[dict[str, str]]]:
    folder = data / "wlasl" / "videos"
    out: dict[str, list[dict[str, str]]] = {}
    for name, youtube in (("manifest.csv", "0"), ("manifest_youtube.csv", "1")):
        for r in read_csv(folder / name):
            if r["result"] not in ("ok", "exists"):
                continue
            if ("wlasl", r["video_id"]) in exclude:
                continue
            out.setdefault(r["gloss"], []).append(
                {
                    "gloss": r["gloss"],
                    "dataset": "wlasl",
                    "video_id": r["video_id"],
                    "signer": r["signer_id"],
                    "split": r["split"],
                    "path": r["path"],
                    "youtube": youtube,
                }
            )
    return out


def popsign_rows(data: Path, picks: Sequence[dict[str, str]]) -> list[dict[str, str]]:
    """popsign_picks.csv에 적힌 영상만 쓴다. 수어자는 파일 이름의 첫 '-' 앞이다."""
    return [
        {
            "gloss": r["gloss"],
            "dataset": "popsign",
            "video_id": Path(r["file"]).stem,
            "signer": r["file"].split("-")[0],
            "split": r["split"],
            "role": "train_eval",
            "path": str(data / "popsign" / r["folder"] / r["split"] / r["file"]),
        }
        for r in picks
    ]


def apply_wlasl_split(
    rows: list[dict[str, str]], signer_split: dict[str, str]
) -> list[str]:
    """WLASL 학습·평가 영상의 split을 수어자 표로 바꾼다. 표에 없는 수어자는 문제로 돌려준다."""
    missing = set()
    for r in rows:
        if r["dataset"] != "wlasl" or r["role"] != "train_eval":
            continue
        if r["signer"] in signer_split:
            r["split"] = signer_split[r["signer"]]
        else:
            missing.add(r["signer"])
    return [f"WLASL 수어자 {s}가 수어자별 split 표에 없음" for s in sorted(missing)]


def signer_overlaps(rows: list[dict[str, str]]) -> list[str]:
    """같은 데이터셋에서 학습·평가 영상이 여러 split에 나뉜 수어자를 찾는다."""
    splits: dict[tuple[str, str], set[str]] = {}
    for r in rows:
        if r["role"] == "train_eval":
            splits.setdefault((r["dataset"], r["signer"]), set()).add(r["split"])
    return [
        f"{dataset} 수어자 {signer}가 여러 split에 있음: {sorted(s)}"
        for (dataset, signer), s in sorted(splits.items())
        if len(s) > 1
    ]


def expected_counts(t: dict[str, str]) -> Counter:
    """표 한 줄에서 (dataset, role, split)별 기대 개수. WLASL은 split 구분 없이 센다."""
    want: Counter[tuple[str, str, str]] = Counter()
    for s in ("train", "val", "test"):
        want["asl_citizen", "train_eval", s] = int(t[f"citizen_{s}"])
        want["popsign", "train_eval", s] = int(t[f"popsign_{s}"])
    want["wlasl", "train_eval", "*"] = int(t["wlasl"])
    if t["motion_db"] == "P52":
        want["asl_citizen", "motion_db", "*"] = 1
    else:
        want["wlasl", "motion_db", "*"] = 1
    return +want


def actual_counts(rows: list[dict[str, str]]) -> Counter:
    got: Counter[tuple[str, str, str]] = Counter()
    for r in rows:
        split = (
            r["split"] if r["role"] == "train_eval" and r["dataset"] != "wlasl" else "*"
        )
        got[r["dataset"], r["role"], split] += 1
    return got


def build(
    data: Path,
    table: list[dict[str, str]],
    words: list[str] | None,
    exclude: Sequence[dict[str, str]] = (),
    picks: Sequence[dict[str, str]] = (),
    wlasl_split: Sequence[dict[str, str]] = (),
) -> tuple[list, list, list[str], list[str]]:
    """목록, 표와 개수 차이, 라벨 문제, 수어자 split 문제를 돌려준다."""
    tables = {table_gloss(t["gloss"]): t for t in table}
    words = words or list(tables)
    skip = {(r["dataset"], r["video_id"]) for r in exclude}
    citizen = citizen_rows(data, skip)
    labels = label_problems(citizen, tables, words)
    popsign = popsign_rows(data, picks)
    wlasl = wlasl_candidates(data, skip)

    manifest, problems = [], []
    for gloss in words:
        t = tables[gloss]
        rows = [r for r in citizen + popsign if r["gloss"] == gloss]
        rows += pick_wlasl(
            wlasl.get(gloss, []), int(t["wlasl"]), t["motion_db"] == "WLASL"
        )
        want, got = expected_counts(t), actual_counts(rows)
        if want != got:
            problems.append((gloss, dict(want), dict(got)))
        manifest += [{k: r[k] for k in FIELDS} for r in rows]
    split_signers = {r["signer"]: r["split"] for r in wlasl_split}
    splits = apply_wlasl_split(manifest, split_signers) + signer_overlaps(manifest)
    return manifest, problems, labels, splits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--table", type=Path, default=DEFAULT_TABLE)
    parser.add_argument("--exclude", type=Path, default=DEFAULT_EXCLUDE)
    parser.add_argument("--popsign-picks", type=Path, default=DEFAULT_PICKS)
    parser.add_argument("--wlasl-split", type=Path, default=DEFAULT_WLASL_SPLIT)
    parser.add_argument(
        "--words", default="", help="쉼표로 구분, 비우면 표의 모든 단어"
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--strict", action="store_true", help="표와 개수나 영상 이름이 다르면 실패"
    )
    args = parser.parse_args(argv)

    words = [w.strip().upper() for w in args.words.split(",") if w.strip()] or None
    manifest, problems, labels, splits = build(
        args.data,
        read_csv(args.table),
        words,
        read_csv(args.exclude),
        read_csv(args.popsign_picks),
        read_csv(args.wlasl_split),
    )
    for gloss, want, got in problems:
        print(f"경고: {gloss} 표와 개수가 다름\n  표   {want}\n  실제 {got}")
    for message in labels:
        print(f"경고: {message}")
    for message in splits:
        print(f"오류: {message}")
    if splits or ((problems or labels) and args.strict):
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(manifest)
    roles = Counter(r["role"] for r in manifest)
    sources = Counter(r["dataset"] for r in manifest)
    print(
        f"단어 {len({r['gloss'] for r in manifest})}개, 영상 {len(manifest)}개 "
        f"(모션 DB {roles['motion_db']}, 학습·평가 {roles['train_eval']}) {dict(sources)}"
    )
    print(f"저장: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
