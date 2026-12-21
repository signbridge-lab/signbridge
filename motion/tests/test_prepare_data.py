"""데이터셋 준비 스크립트의 고르기·이름 맞추기를 네트워크와 영상 없이 시험한다."""

import check_wlasl_links as links
import clip_wlasl_youtube as yt
import download_popsign as popsign
import download_wlasl as wlasl
import prepare_asl_citizen as citizen
import pytest


def table_row(gloss, clip="", motion_db="P52", counts=(2, 1, 1)):
    train, val, test = counts
    return {
        "gloss": gloss,
        "clip": clip,
        "motion_db": motion_db,
        "citizen_train": str(train),
        "citizen_val": str(val),
        "citizen_test": str(test),
    }


def test_search_names_uses_clip_only_when_present():
    vocab = {"gloss": "I", "english_forms": "i; me"}
    assert citizen.search_names(vocab, table_row("I", clip="ME")) == ["me"]
    vocab = {"gloss": "WAKE-UP", "english_forms": "wake up; woke"}
    assert citizen.search_names(vocab, table_row("WAKE-UP")) == ["wake_up", "woke"]


def test_matching_entries_takes_name_and_numbered_entries():
    ids = ["eat_1", "eat_2", "eaten", "Eat", "TRUE", "really"]
    assert citizen.matching_entries(["eat"], ids) == ["eat_1", "eat_2", "Eat"]
    assert citizen.matching_entries(["true"], ids) == ["TRUE"]


def test_skip_citizen_only_when_no_videos_and_motion_db_elsewhere():
    assert citizen.skip_citizen(table_row("SAY", motion_db="WLASL", counts=(0, 0, 0)))
    assert not citizen.skip_citizen(table_row("SKY", motion_db="P52", counts=(0, 0, 0)))
    assert not citizen.skip_citizen(table_row("HAPPY", motion_db="WLASL"))


def test_plan_rows_picks_entry_with_most_videos_and_marks_seed_signer():
    vocab = [{"gloss": "EAT", "english_forms": "eat"}]
    tables = {"EAT": table_row("EAT", counts=(2, 0, 1))}
    lex = {"eat_1": {"Code": "A_1"}, "eat_2": {"Code": "B_2"}}
    videos = {
        "A_1": [
            ("train", "P1", "a.mp4"),
            ("train", "P52", "s.mp4"),
            ("train", "P2", "b.mp4"),
            ("test", "P3", "c.mp4"),
        ],
        "B_2": [("train", "P1", "x.mp4")],
    }
    rows, problems = citizen.plan_rows(vocab, tables, lex, videos)
    assert problems == []
    assert {r["asllex_entry"] for r in rows} == {"eat_1"}
    assert [r["use"] for r in rows] == [
        "train_eval",
        "motion_db",
        "train_eval",
        "train_eval",
    ]


def test_plan_rows_reports_count_mismatch():
    vocab = [{"gloss": "EAT", "english_forms": ""}]
    tables = {"EAT": table_row("EAT", counts=(5, 0, 0))}
    _rows, problems = citizen.plan_rows(
        vocab, tables, {"eat": {"Code": "A"}}, {"A": [("train", "P1", "a.mp4")]}
    )
    assert len(problems) == 1 and problems[0].startswith("EAT(eat)")


def test_popsign_wanted_uses_folder_names_and_nonzero_counts():
    table = [
        {"gloss": "HE", "popsign_train": "1", "popsign_val": "0", "popsign_test": "0"},
        {
            "gloss": "SKY",
            "popsign_train": "11",
            "popsign_val": "3",
            "popsign_test": "10",
        },
        {
            "gloss": "HAPPY",
            "popsign_train": "0",
            "popsign_val": "0",
            "popsign_test": "0",
        },
    ]
    assert popsign.wanted(table) == {
        "hesheit": {"train": 1},
        "sky": {"train": 11, "val": 3, "test": 10},
    }
    with pytest.raises(KeyError):
        popsign.wanted(
            [
                {
                    "gloss": "CAT",
                    "popsign_train": "1",
                    "popsign_val": "0",
                    "popsign_test": "0",
                }
            ]
        )


def test_popsign_pick_rotates_signers_in_name_order():
    names = ["b-sky-2.mp4", "a-sky-2.mp4", "a-sky-1.mp4", "c-sky-1.mp4", "a-sky-1.mp4"]
    assert popsign.pick(names, 4) == [
        "a-sky-1.mp4",
        "b-sky-2.mp4",
        "c-sky-1.mp4",
        "a-sky-2.mp4",
    ]
    assert popsign.pick(names, 10) == [
        "a-sky-1.mp4",
        "b-sky-2.mp4",
        "c-sky-1.mp4",
        "a-sky-2.mp4",
    ]


@pytest.mark.parametrize(
    ("url", "video_id"),
    [
        ("https://www.youtube.com/watch?v=0UsjUE-TXns", "0UsjUE-TXns"),
        ("https://youtu.be/0UsjUE-TXns", "0UsjUE-TXns"),
        ("https://www.youtube.com/embed/0UsjUE-TXns", "0UsjUE-TXns"),
    ],
)
def test_youtube_id(url, video_id):
    assert yt.yt_id(url) == video_id


def test_clip_times_converts_frames_with_json_fps():
    assert yt.clip_times({"frame_start": 31, "frame_end": 90, "fps": 30}) == (1.0, 3.0)
    assert yt.clip_times({"frame_start": 1, "frame_end": -1, "fps": 25}) == (
        0.0,
        float("inf"),
    )


def test_video_markers_reject_html():
    assert links.looks_like_video(b"\x00\x00\x00\x18ftypmp42")
    assert links.looks_like_video(b"\x1a\x45\xdf\xa3webm")
    assert not links.looks_like_video(b"<!DOCTYPE html><html>")


def test_download_target_keeps_url_extension(tmp_path):
    row = {"gloss": "BOOK", "video_id": "69241", "url": "http://x.org/v/book.MOV?x=1"}
    assert wlasl.target_path(tmp_path, row) == tmp_path / "BOOK" / "69241.mov"
