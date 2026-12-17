"""손 인식 품질 계산, 제외·수어자 split 규칙, 레포에 넣은 품질 목록을 영상 없이 시험한다."""

import csv
from collections import Counter
from pathlib import Path

import build_manifest as bm
import check_quality as cq

DATA = Path(__file__).resolve().parents[1] / "data"


def read(name):
    with (DATA / name).open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def missing(pattern):
    """'L'=왼손만, 'R'=오른손만, 'B'=두 손, '.'=손 없음 → (left_missing, right_missing)."""
    return [c not in "LB" for c in pattern], [c not in "RB" for c in pattern]


def test_hand_stats_ignores_lead_and_tail_and_finds_longest_gap():
    s = cq.hand_stats(*missing("...LL..RRB...B.."))
    assert s["frames"] == 16
    assert s["hand_frames"] == 6
    # 첫 손(3)~마지막 손(13) 11프레임 중 6프레임에 손이 있음, 가장 긴 끊김 3프레임
    assert s["in_span"] == round(6 / 11, 3)
    assert s["max_gap"] == 3


def test_hand_stats_without_hands():
    assert cq.hand_stats(*missing("....")) == {
        "frames": 4,
        "hand_frames": 0,
        "in_span": 0.0,
        "max_gap": 0,
    }


def test_drop_needs_low_span_and_long_gap_or_few_hands():
    assert cq.is_drop({"in_span": 0.7, "max_gap": 9, "hand_frames": 40})
    assert not cq.is_drop(
        {"in_span": 0.7, "max_gap": 8, "hand_frames": 40}
    )  # 짧은 끊김은 보간
    assert not cq.is_drop({"in_span": 0.8, "max_gap": 20, "hand_frames": 40})
    assert cq.is_drop({"in_span": 1.0, "max_gap": 0, "hand_frames": 9})


def test_popsign_ok_needs_20_hand_frames():
    assert cq.popsign_ok({"in_span": 0.8, "hand_frames": 20})
    assert not cq.popsign_ok({"in_span": 0.79, "hand_frames": 50})
    assert not cq.popsign_ok({"in_span": 1.0, "hand_frames": 19})


def test_exclude_rows_only_train_eval_citizen_and_wlasl():
    def q(dataset, video_id, drop, role="train_eval"):
        return {
            "dataset": dataset,
            "video_id": video_id,
            "role": role,
            "gloss": "FISH",
            "hand_frames": 5,
            "in_span": 0.5,
            "max_gap": 30,
            "drop": drop,
        }

    quality = [
        q("wlasl", "1", True),
        q("asl_citizen", "a", True),
        q("asl_citizen", "seed", True, role="motion_db"),
        q("wlasl", "2", False),
        q("popsign", "p", True),
    ]
    rows = cq.exclude_rows(quality)
    assert [(r["dataset"], r["video_id"]) for r in rows] == [
        ("asl_citizen", "a"),
        ("wlasl", "1"),
    ]


def row(dataset, signer, split, role="train_eval"):
    return {"dataset": dataset, "signer": signer, "split": split, "role": role}


def test_apply_wlasl_split_changes_only_wlasl_train_eval():
    rows = [
        row("wlasl", "5", "test"),
        row("wlasl", "5", "val", role="motion_db"),
        row("asl_citizen", "5", "test"),
        row("wlasl", "9", "train"),
    ]
    problems = bm.apply_wlasl_split(rows, {"5": "train"})
    assert [r["split"] for r in rows] == ["train", "val", "test", "train"]
    assert problems == ["WLASL 수어자 9가 수어자별 split 표에 없음"]


def test_signer_overlaps_ignore_motion_db_and_other_datasets():
    ok = [
        row("asl_citizen", "P1", "train"),
        row("asl_citizen", "P52", "test", role="motion_db"),
        row("asl_citizen", "P52", "train"),
        row("wlasl", "P1", "test"),
    ]
    assert bm.signer_overlaps(ok) == []
    bad = ok + [row("wlasl", "P1", "val")]
    assert bm.signer_overlaps(bad) == [
        "wlasl 수어자 P1가 여러 split에 있음: ['test', 'val']"
    ]


def test_popsign_rows_take_signer_and_path_from_picks(tmp_path):
    picks = [
        {"gloss": "HE", "folder": "hesheit", "split": "val", "file": "ab12-he-1.mp4"}
    ]
    (r,) = bm.popsign_rows(tmp_path, picks)
    assert (r["gloss"], r["video_id"], r["signer"], r["split"]) == (
        "HE",
        "ab12-he-1",
        "ab12",
        "val",
    )
    assert Path(r["path"]) == tmp_path / "popsign" / "hesheit" / "val" / "ab12-he-1.mp4"


def test_popsign_picks_match_source_table_counts():
    table = {bm.table_gloss(t["gloss"]): t for t in read("vocab_sources.csv")}
    picks = Counter((r["gloss"], r["split"]) for r in read("popsign_picks.csv"))
    want = Counter(
        {
            (g, s): int(t[f"popsign_{s}"])
            for g, t in table.items()
            for s in ("train", "val", "test")
            if int(t[f"popsign_{s}"])
        }
    )
    assert picks == want


def test_quality_lists_have_no_duplicates_or_overlap():
    picks = read("popsign_picks.csv")
    assert len({r["file"] for r in picks}) == len(picks)
    exclude = read("exclude_videos.csv")
    keys = {(r["dataset"], r["video_id"]) for r in exclude}
    assert len(keys) == len(exclude)
    assert {d for d, _ in keys} <= {"asl_citizen", "wlasl"}
    # PopSign 영상도 수어자 기준으로 split이 나뉘어 있어야 한다
    splits = {}
    for r in picks:
        splits.setdefault(r["file"].split("-")[0], set()).add(r["split"])
    assert all(len(s) == 1 for s in splits.values())


def test_wlasl_signer_split_one_split_per_signer():
    rows = read("wlasl_signer_split.csv")
    assert len({r["signer"] for r in rows}) == len(rows)
    assert {r["split"] for r in rows} == {"train", "val", "test"}
