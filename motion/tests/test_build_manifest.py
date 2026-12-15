"""build_manifest의 영상 고르기와 표 개수 확인을 영상 없이 시험한다."""

from pathlib import Path

import build_manifest as bm


def wlasl(video_id, youtube, path=None):
    return {
        "gloss": "SKY",
        "dataset": "wlasl",
        "video_id": str(video_id),
        "signer": "1",
        "split": "train",
        "path": path or f"{video_id}.mp4",
        "youtube": youtube,
    }


def test_pick_wlasl_prefers_direct_links_then_video_id():
    cands = [wlasl(30, "1"), wlasl(20, "0"), wlasl(10, "1"), wlasl(40, "0")]
    picked = bm.pick_wlasl(cands, 3, need_motion=False)
    assert [r["video_id"] for r in picked] == ["20", "40", "10"]
    assert all(r["role"] == "train_eval" for r in picked)


def test_pick_wlasl_motion_db_is_largest_direct_video_and_not_reused():
    cands = [wlasl(1, "0", "small"), wlasl(2, "0", "big"), wlasl(3, "1", "huge")]
    area = {"small": 100, "big": 400, "huge": 900}.get
    picked = bm.pick_wlasl(cands, 5, need_motion=True, area=area)
    motion = [r for r in picked if r["role"] == "motion_db"]
    train = [r for r in picked if r["role"] == "train_eval"]
    assert [r["video_id"] for r in motion] == ["2"]  # 유튜브보다 직접 링크 영상 우선
    assert "2" not in {
        r["video_id"] for r in train
    }  # 모션 DB 영상은 학습·평가에서 뺀다
    assert len(train) == 2


def test_expected_counts_match_actual_rows():
    table_row = {
        "motion_db": "P52",
        "wlasl": "1",
        "citizen_train": "2",
        "citizen_val": "0",
        "citizen_test": "1",
        "popsign_train": "1",
        "popsign_val": "0",
        "popsign_test": "0",
    }
    rows = [
        {"dataset": "asl_citizen", "role": "motion_db", "split": "train"},
        {"dataset": "asl_citizen", "role": "train_eval", "split": "train"},
        {"dataset": "asl_citizen", "role": "train_eval", "split": "train"},
        {"dataset": "asl_citizen", "role": "train_eval", "split": "test"},
        {"dataset": "popsign", "role": "train_eval", "split": "train"},
        {"dataset": "wlasl", "role": "train_eval", "split": "val"},
    ]
    assert bm.expected_counts(table_row) == bm.actual_counts(rows)


def test_table_gloss_keeps_our_gloss_name():
    assert bm.table_gloss("FAIRY→WOMAN") == "FAIRY"
    assert bm.table_gloss("SKY") == "SKY"


REPO = Path(__file__).resolve().parents[2]


def test_source_table_words_match_vocab_100():
    table = bm.read_csv(bm.DEFAULT_TABLE)
    vocab = bm.read_csv(REPO / "llm" / "vocab" / "vocab_100.csv")
    assert [bm.table_gloss(t["gloss"]) for t in table] == [v["gloss"] for v in vocab]


def test_source_table_totals_add_up():
    for t in bm.read_csv(bm.DEFAULT_TABLE):
        assert sum(bm.expected_counts(t).values()) == int(t["total"]) + 1, t["gloss"]


def test_citizen_label_drops_entry_number_and_joins_words():
    assert bm.citizen_label("me") == "ME"
    assert bm.citizen_label("eat_1") == "EAT"
    assert bm.citizen_label("TRUE") == "TRUE"
    assert bm.citizen_label("wake_up") == "WAKE-UP"


def test_label_problems_accepts_gloss_or_clip_only():
    tables = {"I": {"clip": "ME"}, "EAT": {"clip": ""}}
    citizen = [
        {"gloss": "I", "label": "ME"},  # clip
        {"gloss": "I", "label": "I"},  # 글로스 그대로
        {"gloss": "EAT", "label": "EAT"},
        {"gloss": "EAT", "label": "FOOD"},  # 다른 단어 영상이 섞임
        {"gloss": "EAT", "label": "FOOD"},
    ]
    assert bm.label_problems(citizen, tables, ["I", "EAT"]) == [
        "EAT: ASL Citizen 'FOOD' 영상 2개가 글로스·clip과 다름"
    ]
    assert bm.label_problems(citizen, tables, ["I"]) == []  # 고른 단어만 본다


def test_source_table_clips_are_known_same_signs():
    clips = {t["gloss"]: t["clip"] for t in bm.read_csv(bm.DEFAULT_TABLE) if t["clip"]}
    assert clips == {"I": "ME", "WAKE-UP": "AWAKE", "SHINE": "SHINY", "REAL": "TRUE"}
