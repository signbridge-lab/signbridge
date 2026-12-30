"""짧은 끊김 보간을 영상 없이, 작은 키포인트 표로 시험한다."""

import csv

import fill_gaps as fg
import numpy as np
import pandas as pd
import pytest

WIDTH, HEIGHT = 640, 480
SHOULDER_Y = 0.5
UP, DOWN = 0.3, 2.0  # 손목이 어깨에서 어깨 너비의 몇 배 아래인지 (기준선은 1.1)


def hand_at(x, y, z=0.0):
    """점 21개가 모두 (x, y, z)에 있는 손."""
    return np.tile([x, y, z], 21).astype(float)


def hands(pattern, step=0.01):
    """'#'=손이 잡힘, '.'=놓침. 잡힌 손은 프레임마다 x, y, z가 step씩 커진다."""
    out = np.full((len(pattern), fg.HAND_VALUES), np.nan)
    for i, c in enumerate(pattern):
        if c == "#":
            out[i] = hand_at(i * step, i * step, i * step)
    return out


def pose_row(wrist_xy=(0.5, 0.5), drop=UP):
    """어깨 너비 160픽셀. 두 손목은 wrist_xy의 x와, 어깨에서 drop배 아래인 y에 둔다."""
    p = np.zeros((33, 4))
    p[11, :2] = (0.625, SHOULDER_Y)
    p[12, :2] = (0.375, SHOULDER_Y)
    y = SHOULDER_Y + drop * 160 / HEIGHT
    for wrist in fg.POSE_WRIST.values():
        p[wrist, :2] = (wrist_xy[0], y)
    return p.reshape(-1)


def as_lists(array):
    """놓친 프레임(NaN 줄)을 Parquet에서처럼 빈 리스트로 바꾼다."""
    return [[] if np.isnan(row[0]) else list(row) for row in array]


def table(left, right, drop=None, time_ms=None):
    """키포인트 표. left·right는 hands()의 패턴, drop은 프레임별 손목 높이('u'/'d')."""
    n = len(left)
    drop = drop or "u" * n
    return pd.DataFrame(
        {
            "time_ms": time_ms or [i * 33 for i in range(n)],
            "pose": [list(pose_row(drop=UP if c == "u" else DOWN)) for c in drop],
            "left_hand": as_lists(hands(left)),
            "right_hand": as_lists(hands(right)),
            "width": WIDTH,
            "height": HEIGHT,
        }
    )


def test_runs_names_each_kind():
    mask = [c == "x" for c in "xx..x..xxx"]
    assert fg.runs(mask) == [(0, 1, "lead"), (4, 4, "inner"), (7, 9, "trail")]
    assert fg.runs([True, True]) == [(0, 1, "all")]
    assert fg.runs([False, False]) == []
    assert fg.runs([]) == []


def test_fill_hand_joins_neighbours_in_a_straight_line():
    hand = hands("##..#")
    out, filled = fg.fill_hand(hand, [0, 30, 60, 90, 120])
    assert filled.tolist() == [False, False, True, True, False]
    # 1번(0.01)과 4번(0.04) 사이를 시간에 비례해서 잇는다
    assert out[2] == pytest.approx(hand_at(0.02, 0.02, 0.02))
    assert out[3] == pytest.approx(hand_at(0.03, 0.03, 0.03))
    assert out[[0, 1, 4]] == pytest.approx(hand[[0, 1, 4]])


def test_fill_hand_uses_time_not_frame_number():
    # 원본 프레임이 하나 건너뛰어져서 2번이 시간으로는 1번과 3번의 4분의 1 지점이다
    out, _ = fg.fill_hand(hands("##.#"), [0, 100, 125, 200])
    assert out[2] == pytest.approx(hand_at(0.015, 0.015, 0.015))


def times(n, fps=30.0):
    """프레임 n개의 시각(ms). 실제 표처럼 정수로 반올림한다."""
    return [round(i * 1000 / fps) for i in range(n)]


def test_fill_hand_leaves_edges_and_long_gaps():
    # 30fps에서 10프레임을 놓치면 앞뒤 사이가 367ms라 메우지 않는다
    hand = hands(".##" + "." * 10 + "##.")
    out, filled = fg.fill_hand(hand, times(len(hand)))
    assert not filled.any()
    assert np.isnan(out[:, 0]).sum() == 12
    # 9프레임(333ms)까지는 메운다
    out, filled = fg.fill_hand(hands("#" + "." * 9 + "#"), times(11))
    assert filled.sum() == 9
    assert not np.isnan(out).any()


def test_fill_hand_measures_the_gap_in_time_not_frames():
    # 프레임이 건너뛴 영상: 9프레임만 놓쳤지만 앞뒤 사이가 633ms라 메우지 않는다
    skipped = [0, *range(300, 597, 33), 633]
    assert len(skipped) == 11
    assert not fg.fill_hand(hands("#" + "." * 9 + "#"), skipped)[1].any()
    # 15fps 영상: 5프레임(400ms)은 안 메우고 4프레임(333ms)은 메운다
    assert not fg.fill_hand(hands("#.....#"), times(7, 15))[1].any()
    assert fg.fill_hand(hands("#....#"), times(6, 15))[1].sum() == 4
    # 60fps 영상: 15프레임을 놓쳐도 267ms라 메운다
    assert fg.fill_hand(hands("#" + "." * 15 + "#"), times(17, 60))[1].sum() == 15
    # 기준을 바꿀 수 있다
    assert not fg.fill_hand(hands("#..#"), times(4), max_gap_ms=90)[1].any()


def test_fill_hand_counts_frames_when_times_do_not_advance():
    # 시각이 모두 같으면 30fps로 보고 잰다: 9프레임은 메우고 10프레임은 남긴다
    assert fg.gap_ms([0, 0, 0], 0, 2) == pytest.approx(66.67, abs=0.01)
    assert fg.fill_hand(hands("#" + "." * 9 + "#"), [0] * 11)[1].sum() == 9
    assert not fg.fill_hand(hands("#" + "." * 10 + "#"), [0] * 12)[1].any()


def test_fill_hand_follows_pose_wrist_in_longer_gaps():
    hand = hands("#....#", step=0.0)  # 손은 앞뒤 모두 (0, 0, 0)
    wrist = np.zeros((6, 2))
    wrist[2] = (0.1, -0.2)  # 몸의 손목이 2번 프레임에서 직선을 벗어난다
    out, filled = fg.fill_hand(hand, range(6), wrist)
    assert filled.sum() == 4
    points = out.reshape(6, 21, 3)
    assert points[2, :, 0] == pytest.approx(0.1)
    assert points[2, :, 1] == pytest.approx(-0.2)
    assert points[2, :, 2] == pytest.approx(0.0)  # z는 옮기지 않는다
    assert points[3] == pytest.approx(0.0)  # 손목이 직선 위에 있으면 그대로


def test_fill_hand_ignores_pose_wrist_in_short_gaps_or_when_it_is_missing():
    wrist = np.zeros((6, 2))
    wrist[2] = (0.1, -0.2)
    # ANCHOR_FROM(4)보다 짧은 끊김은 직선만 쓴다
    out, _ = fg.fill_hand(hands("##.###", step=0.0), range(6), wrist)
    assert out[2] == pytest.approx(0.0)
    # 끊김 안에 몸의 손목이 없으면 직선만 쓴다
    wrist[3] = np.nan
    out, filled = fg.fill_hand(hands("#....#", step=0.0), range(6), wrist)
    assert filled.sum() == 4
    assert out[1:5] == pytest.approx(0.0)


def test_fill_video_reads_list_columns_and_fills_each_hand():
    out = fg.fill_video(table("##.##", "....."))
    assert out["left_filled"].tolist() == [False, False, True, False, False]
    assert out["left_hand"].shape == (5, fg.HAND_VALUES)
    assert out["left_hand"][2] == pytest.approx(hand_at(0.02, 0.02, 0.02), abs=1e-4)
    assert not out["right_filled"].any()
    assert np.isnan(out["right_hand"]).all()


def test_video_report_fills_before_cutting_the_segment():
    #         0123456789
    left = "#..#######"
    # 구간이 1번에서 시작해도, 0번에 잡힌 손 덕분에 1~2번이 메워진다
    row = fg.video_report(table(left, "." * 10), start=1, end=8)
    assert (row["start_frame"], row["end_frame"]) == (1, 8)
    assert row["left_filled"] == 2
    assert row["left_hand_frames"] == 8
    assert row["gaps_filled"] == 1
    assert row["longest_filled"] == 2
    assert row["longest_filled_ms"] == 99  # 0번과 3번 사이
    assert row["right_hand_frames"] == 0
    assert row["edge_missing"] == 0  # 한 번도 안 잡힌 손은 세지 않는다
    assert row["flags"] == ""


def test_video_report_flags_long_gap_only_when_the_wrist_is_raised():
    gap = "##" + "." * 12 + "##"
    row = fg.video_report(table(gap, "." * 16))
    assert row["long_gaps"] == 1
    assert row["longest_left"] == 12
    assert row["longest_left_ms"] == 429  # 1번과 14번 사이, 33ms x 13
    assert row["flags"] == "long_gap"
    # 손을 내린 채 놓친 끊김은 표시하지 않는다
    row = fg.video_report(table(gap, "." * 16, drop="uu" + "d" * 12 + "uu"))
    assert (row["long_gaps"], row["down_gaps"], row["flags"]) == (0, 1, "")
    assert row["longest_left_ms"] == 0


def test_long_gaps_lists_only_raised_gaps_inside_the_segment():
    #        0         1
    #        0123456789012345678
    left = "##............##..#"
    right = "..#############...."
    d = table(left, right)
    gaps = fg.long_gaps(d, fg.fill_video(d))
    # 왼손 2~13번만 남는다. 16~17번은 짧아서 메워지고, 오른손은 맨 앞·맨 뒤라 넣지 않는다
    assert gaps == [{"hand": "left", "first_frame": 2, "last_frame": 13, "ms": 429}]
    # 구간에 걸친 끊김은 가장자리로 본다
    assert fg.long_gaps(d, fg.fill_video(d), start=5, end=18) == []
    # 한 손 수어에서 안 쓰는 손을 내린 구간은 넣지 않는다
    d = table(left, right, drop="uu" + "d" * 12 + "uuuuu")
    assert fg.long_gaps(d, fg.fill_video(d)) == []


def test_video_report_leaves_a_short_gap_that_is_long_in_time():
    # 15fps 영상의 6프레임 끊김: 프레임 수는 9개 이하지만 466ms라 남기고 표시한다
    gap = "##......##"
    row = fg.video_report(table(gap, "." * 10, time_ms=times(10, 15)))
    assert (row["gaps_filled"], row["long_gaps"], row["longest_left"]) == (0, 1, 6)
    assert row["longest_left_ms"] == 466
    assert row["flags"] == "long_gap"


def test_video_report_counts_missing_frames_at_segment_edges():
    row = fg.video_report(table("..####..", "#######."))
    assert row["edge_missing"] == 5
    assert row["gaps_filled"] == 0


def write_keypoints(folder, gloss, video_id, left, right):
    d = table(left, right)
    d["gloss"], d["dataset"], d["video_id"] = gloss, "asl_citizen", video_id
    path = folder / gloss / f"asl_citizen_{video_id}.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(path)


def test_main_reports_inside_segments(tmp_path, capsys):
    kp = tmp_path / "kp"
    write_keypoints(kp, "FISH", "a", "##.####...", "..........")
    write_keypoints(
        kp, "CAT", "b", "##########", "##########"
    )  # 구간 목록에 없어서 빠진다
    segments = tmp_path / "segments.csv"
    segments.write_text(
        "gloss,dataset,video_id,start_frame,end_frame\n"
        "FISH,asl_citizen,a,0,7\n"
        "DOG,asl_citizen,none,,\n",  # 구간이 없는 영상은 건너뛴다
        encoding="utf-8",
    )
    out = tmp_path / "gaps.csv"
    assert fg.main([str(kp), "--segments", str(segments), "--out", str(out)]) == 0
    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [r["gloss"] for r in rows] == ["FISH"]
    assert rows[0]["left_filled"] == "1"
    assert rows[0]["left_hand_frames"] == "7"
    assert rows[0]["edge_missing"] == "1"
    assert "메운 끊김 1개" in capsys.readouterr().out


def test_main_without_segments_reports_every_video(tmp_path):
    kp = tmp_path / "kp"
    write_keypoints(kp, "FISH", "a", "##.##", ".....")
    write_keypoints(kp, "CAT", "b", "#####", "#####")
    out = tmp_path / "gaps.csv"
    assert fg.main([str(kp), "--out", str(out)]) == 0
    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert [(r["gloss"], r["video_id"], r["left_filled"]) for r in rows] == [
        ("CAT", "b", "0"),
        ("FISH", "a", "1"),
    ]


def test_main_fails_when_keypoints_are_missing(tmp_path, capsys):
    segments = tmp_path / "segments.csv"
    segments.write_text(
        "gloss,dataset,video_id,start_frame,end_frame\nFISH,asl_citizen,a,0,7\n",
        encoding="utf-8",
    )
    out = tmp_path / "gaps.csv"
    code = fg.main([str(tmp_path), "--segments", str(segments), "--out", str(out)])
    assert code == 1
    assert not out.exists()
    assert "키포인트 파일이 없는 영상 1개" in capsys.readouterr().err


def real_hand(wrist_x, wrist_y, palm=0.1):
    """손목이 (wrist_x, wrist_y)에 있고 가운뎃손가락 뿌리(9번)가 palm만큼 위에 있는 손."""
    points = np.tile([wrist_x, wrist_y, 0.0], (21, 1)).astype(float)
    points[9, 1] = wrist_y - palm
    return points.reshape(-1)


def two_hands(left_xy, right_xy, frames=1):
    return {
        "left": np.tile(real_hand(*left_xy), (frames, 1)),
        "right": np.tile(real_hand(*right_xy), (frames, 1)),
    }


def test_misplaced_finds_hand_drawn_on_the_other_hand():
    # 몸의 손목: 왼손 (0.7, 0.5), 오른손 (0.3, 0.5). 손바닥 길이 0.1 x 480 = 48픽셀
    wrists = {"left": np.array([[0.7, 0.5]]), "right": np.array([[0.3, 0.5]])}
    # 왼손 키포인트가 오른손 위에 겹쳐 그려졌다
    wrong = fg.misplaced(two_hands((0.31, 0.5), (0.3, 0.5)), wrists, WIDTH, HEIGHT)
    assert (wrong["left"].tolist(), wrong["right"].tolist()) == ([True], [False])
    # 제자리에 있으면 그대로 둔다
    wrong = fg.misplaced(two_hands((0.7, 0.5), (0.3, 0.5)), wrists, WIDTH, HEIGHT)
    assert not wrong["left"].any() and not wrong["right"].any()
    # 같은 쪽 손목에서 멀어도 반대쪽 손목보다 가까우면 그대로 둔다 (팔뚝 쪽으로 밀려 잡힌 손)
    wrong = fg.misplaced(two_hands((0.9, 0.5), (0.3, 0.5)), wrists, WIDTH, HEIGHT)
    assert not wrong["left"].any()


def test_misplaced_keeps_touching_hands_and_frames_without_pose():
    # 두 손을 모은 수어: 몸의 손목도 서로 가까워서 같은 쪽 손목에서 멀지 않다
    wrists = {"left": np.array([[0.52, 0.5]]), "right": np.array([[0.48, 0.5]])}
    wrong = fg.misplaced(two_hands((0.5, 0.5), (0.5, 0.5)), wrists, WIDTH, HEIGHT)
    assert not wrong["left"].any() and not wrong["right"].any()
    # 몸이 안 잡힌 프레임은 판단하지 않는다
    wrists = {"left": np.full((1, 2), np.nan), "right": np.full((1, 2), np.nan)}
    wrong = fg.misplaced(two_hands((0.31, 0.5), (0.3, 0.5)), wrists, WIDTH, HEIGHT)
    assert not wrong["left"].any()
    # 손이 한 번도 안 잡힌 영상
    none = {s: np.full((2, fg.HAND_VALUES), np.nan) for s in fg.SIDES}
    wrists = {s: np.zeros((2, 2)) for s in fg.SIDES}
    assert not fg.misplaced(none, wrists, WIDTH, HEIGHT)["left"].any()


def placed_table(left_xs, right_xs):
    """프레임마다 왼손·오른손 손목의 x를 준다(None이면 놓침). 몸의 손목은 왼 0.7, 오른 0.3."""
    pose = np.zeros((33, 4))
    pose[11, :2], pose[12, :2] = (0.625, 0.3), (0.375, 0.3)
    pose[15, :2], pose[16, :2] = (0.7, 0.5), (0.3, 0.5)

    def hand(x):
        return [] if x is None else list(real_hand(x, 0.5))

    n = len(left_xs)
    return pd.DataFrame(
        {
            "time_ms": [i * 33 for i in range(n)],
            "pose": [list(pose.reshape(-1))] * n,
            "left_hand": [hand(x) for x in left_xs],
            "right_hand": [hand(x) for x in right_xs],
            "width": WIDTH,
            "height": HEIGHT,
        }
    )


def test_fill_video_drops_misplaced_frame_then_fills_it():
    # 왼손이 2번 프레임에서만 오른손 위(0.3)에 잡혔다
    d = placed_table([0.7, 0.7, 0.3, 0.7, 0.7], [0.3] * 5)
    out = fg.fill_video(d)
    assert out["left_dropped"].tolist() == [False, False, True, False, False]
    assert out["left_filled"].tolist() == [False, False, True, False, False]
    assert out["left_hand"][2] == pytest.approx(real_hand(0.7, 0.5))
    assert not out["right_dropped"].any()


def test_fill_video_does_not_fill_from_a_misplaced_frame():
    # 0번의 왼손은 오른손 위에 잘못 잡힌 것이라, 1~2번은 메울 출발점이 없다
    d = placed_table([0.3, None, None, 0.7, 0.7], [0.3] * 5)
    out = fg.fill_video(d)
    assert out["left_dropped"].tolist() == [True, False, False, False, False]
    assert not out["left_filled"].any()
    assert np.isnan(out["left_hand"][:3, 0]).all()
    row = fg.video_report(d)
    assert (row["dropped"], row["left_hand_frames"], row["edge_missing"]) == (1, 2, 3)


def test_fill_video_fills_world_hands_the_same_way():
    d = placed_table([0.7, 0.3, 0.7, 0.7], [0.3, 0.3, 0.3, 0.3])
    d["left_hand_world"] = [list(hand_at(i, i, i)) for i in range(4)]
    out = fg.fill_video(d)
    # 엉뚱하게 잡힌 1번 프레임은 3D 값도 버리고 앞뒤(0, 2)로 다시 잇는다
    assert out["left_dropped"].tolist() == [False, True, False, False]
    assert out["left_hand_world"][:, 0] == pytest.approx([0, 1, 2, 3])
    assert "right_hand_world" not in out  # 표에 없는 열은 만들지 않는다
    d["left_hand_world"] = [list(hand_at(0, 0, 0)), list(hand_at(9, 9, 9)), [], []]
    assert np.isnan(fg.fill_video(d)["left_hand_world"][1:]).all()


def test_fill_video_keeps_misplaced_frames_when_told_to():
    # WiLoR 손: 2번 프레임의 왼손이 오른손 가까이(0.3)에 있어도 맞게 잡힌 손이라 지우지 않는다
    d = placed_table([0.7, 0.7, 0.3, 0.7, 0.7], [0.3] * 5)
    d["left_hand_world"] = [list(hand_at(x, x, x)) for x in (0, 1, 9, 3, 4)]
    assert fg.fill_video(d)["left_dropped"].tolist() == [
        False,
        False,
        True,
        False,
        False,
    ]
    out = fg.fill_video(d, drop_misplaced=False)
    assert not out["left_dropped"].any() and not out["left_filled"].any()
    assert out["left_hand"][2] == pytest.approx(real_hand(0.3, 0.5))
    assert out["left_hand_world"][:, 0].tolist() == [0, 1, 9, 3, 4]
    # 짧은 끊김은 똑같이 메운다. 0번이 지워지지 않아서 1번을 메울 출발점이 된다
    d = placed_table([0.3, None, 0.7, 0.7], [0.3] * 4)
    out = fg.fill_video(d, drop_misplaced=False)
    assert out["left_filled"].tolist() == [False, True, False, False]
    assert out["left_hand"][1, 0] == pytest.approx(0.5)
    assert fg.video_report(d, drop_misplaced=False)["dropped"] == 0
    assert fg.video_report(d)["dropped"] == 1


def test_main_keep_misplaced_drops_nothing(tmp_path):
    d = placed_table([0.7, 0.7, 0.3, 0.7, 0.7], [0.3] * 5)
    d["gloss"], d["dataset"], d["video_id"] = "GROW", "asl_citizen", "a"
    path = tmp_path / "kp" / "GROW" / "asl_citizen_a.parquet"
    path.parent.mkdir(parents=True)
    d.to_parquet(path)
    out = tmp_path / "gaps.csv"

    def dropped(*options):
        assert fg.main([str(tmp_path / "kp"), "--out", str(out), *options]) == 0
        with out.open(encoding="utf-8", newline="") as f:
            return [(r["dropped"], r["left_filled"]) for r in csv.DictReader(f)]

    assert dropped() == [("1", "1")]  # 기본: 지우고 다시 메운다
    assert dropped("--keep-misplaced") == [("0", "0")]
