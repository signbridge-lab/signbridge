"""수어 구간 자르기 규칙을 영상 없이, 작은 키포인트 표로 시험한다."""

import csv

import numpy as np
import pandas as pd
import pytest
import trim_segments as ts

WIDTH, HEIGHT = 640, 480
SHOULDER_Y = 0.5  # 어깨 높이 (화면 좌표)
SHOULDER_HALF = 0.125  # 어깨 너비 0.25 x 640 = 160픽셀


def pose_row(left_drop=2.0, right_drop=2.0):
    """손목이 어깨에서 어깨 너비의 left_drop/right_drop배 아래에 있는 몸 좌표."""
    p = np.zeros((33, 4))
    p[ts.L_SHOULDER, :2] = (0.5 + SHOULDER_HALF, SHOULDER_Y)
    p[ts.R_SHOULDER, :2] = (0.5 - SHOULDER_HALF, SHOULDER_Y)
    for wrist, drop in ((ts.L_WRIST, left_drop), (ts.R_WRIST, right_drop)):
        p[wrist, :2] = (0.5, SHOULDER_Y + drop * 160 / HEIGHT)
    return p.reshape(-1)


def missing(pattern):
    """'L'=왼손만, 'R'=오른손만, 'B'=양손, '.'=손 없음 → (left_missing, right_missing)."""
    return [c not in "LB" for c in pattern], [c not in "RB" for c in pattern]


def drops(pattern, up=0.3, down=2.0):
    """'u'=양 손목이 기준선 위, 'd'=아래."""
    return np.array([[up, up] if c == "u" else [down, down] for c in pattern])


def test_wrist_drop_uses_pixels_not_screen_ratio():
    pose = [pose_row(left_drop=1.0, right_drop=-0.5), pose_row(0.0, 2.0)]
    drop = ts.wrist_drop(pose, WIDTH, HEIGHT)
    # 가로세로 비율이 달라도 "어깨 너비의 몇 배"가 그대로 나온다
    assert drop == pytest.approx(np.array([[1.0, -0.5], [0.0, 2.0]]))


def test_wrist_drop_marks_frames_without_pose_as_nan():
    drop = ts.wrist_drop([pose_row(1.0, 1.0), np.array([])], WIDTH, HEIGHT)
    assert drop[0] == pytest.approx([1.0, 1.0])
    assert np.isnan(drop[1]).all()
    assert np.isnan(ts.wrist_drop([np.array([])], WIDTH, HEIGHT)).all()


def test_find_segment_cuts_rest_and_low_hands_and_keeps_margin():
    #          0123456789012345678
    hands = "....BBBBBBBBBBB...."
    wrist = "dddddduuuuuuuddddddd"[: len(hands)]
    seg = ts.find_segment(*missing(hands), drops(wrist))
    # 손은 4~14에 잡혔지만 기준선 위는 6~12, 앞뒤 3프레임 여유
    assert (seg["start_frame"], seg["end_frame"]) == (3, 15)
    assert seg["core_frames"] == 7
    assert seg["method"] == "auto"
    assert seg["pieces"] == 1


def test_find_segment_margin_stays_inside_video():
    seg = ts.find_segment(*missing("BBBB"), drops("uuuu"))
    assert (seg["start_frame"], seg["end_frame"]) == (0, 3)


def test_find_segment_one_raised_hand_is_enough():
    left_missing, right_missing = missing(".....RRRRR.....")
    drop = np.array([[2.0, 0.2]] * 15)  # 왼손목은 내려가 있고 오른손목만 올라옴
    seg = ts.find_segment(left_missing, right_missing, drop, margin=0)
    assert (seg["start_frame"], seg["end_frame"]) == (5, 9)


def test_find_segment_needs_the_detected_hand_itself_to_be_raised():
    # 잡힌 손은 왼손인데 올라온 손목은 오른쪽뿐이면 수어 중이 아니다
    left_missing, right_missing = missing("LLLL")
    seg = ts.find_segment(left_missing, right_missing, np.array([[2.0, 0.2]] * 4))
    assert seg["method"] == "hand_span"


def test_find_segment_keeps_short_dip_and_hand_above_shoulder():
    wrist = drops("uuuudduuuu")
    wrist[7:] = -0.8  # 머리 높이
    seg = ts.find_segment(*missing("BBBBBBBBBB"), wrist, margin=0)
    assert (seg["start_frame"], seg["end_frame"]) == (0, 9)
    assert seg["pieces"] == 1


def test_find_segment_splits_at_long_rest_and_takes_longest_piece():
    # 잠깐 들었다 내리고(4프레임), 11프레임 쉬고, 다시 들어서 수어(8프레임)
    hands = "BBBB" + "." * (ts.REST_GAP + 1) + "BBBBBBBB" + "...."
    seg = ts.find_segment(*missing(hands), drops("u" * len(hands)), margin=0)
    assert (seg["start_frame"], seg["end_frame"]) == (15, 22)
    assert seg["pieces"] == 2
    assert "rest_gap" in ts.segment_flags(seg)
    # 쉰 프레임이 REST_GAP 이하면 나누지 않는다
    hands = "BBBB" + "." * ts.REST_GAP + "BBBBBBBB"
    seg = ts.find_segment(*missing(hands), drops("u" * len(hands)), margin=0)
    assert (seg["start_frame"], seg["end_frame"]) == (0, len(hands) - 1)
    assert seg["pieces"] == 1


def test_find_segment_falls_back_to_hand_span_when_never_raised():
    seg = ts.find_segment(*missing("..BBBBB.."), drops("ddddddddd"), margin=1)
    assert (seg["start_frame"], seg["end_frame"]) == (1, 7)
    assert seg["method"] == "hand_span"
    assert "no_raise" in ts.segment_flags(seg)


def test_find_segment_without_hands():
    seg = ts.find_segment(*missing("...."), drops("uuuu"))
    assert seg["start_frame"] is None
    assert seg["method"] == "none"
    assert ts.segment_flags(seg) == ["no_hand"]


def test_segment_flags_short_and_barely_cut():
    seg = {
        "frames": 100,
        "start_frame": 0,
        "end_frame": 90,
        "core_frames": ts.SHORT_FRAMES,
        "pieces": 1,
        "method": "auto",
    }
    assert ts.segment_flags(seg) == ["barely_cut"]
    seg.update(end_frame=89, core_frames=ts.SHORT_FRAMES - 1)
    assert ts.segment_flags(seg) == ["short"]
    assert ts.segment_flags({**seg, "method": "manual"}) == []


def test_frames_for_ms():
    time_ms = [0, 33, 67, 100, 133]
    assert ts.frames_for_ms(time_ms, 33, 100) == (1, 3)
    assert ts.frames_for_ms(time_ms, 34, 99) == (2, 2)
    assert ts.frames_for_ms(time_ms, 200, 300) is None


def write_keypoints(path, hands, wrist):
    left_missing, right_missing = missing(hands)
    frame = pd.DataFrame(
        {
            "time_ms": [round(i * 1000 / 30) for i in range(len(hands))],
            "pose": [pose_row(0.3, 0.3) if c == "u" else pose_row() for c in wrist],
            "left_missing": left_missing,
            "right_missing": right_missing,
            "width": WIDTH,
            "height": HEIGHT,
            "role": "train_eval",  # 추출 당시 값. 목록의 role을 써야 한다
        }
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path)


def test_main_writes_segments_and_applies_override(tmp_path, capsys):
    hands = "....BBBBBBBBBBBBBBBBBBBB...."
    wrist = "dddd" + "u" * 20 + "dddd"
    write_keypoints(tmp_path / "kp/FISH/asl_citizen_a.parquet", hands, wrist)
    write_keypoints(tmp_path / "kp2/SKY/wlasl_b.parquet", hands, wrist)
    write_keypoints(tmp_path / "kp/HAPPY/asl_citizen_c.parquet", hands, wrist)
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "gloss,dataset,video_id,signer,split,role,path\n"
        "FISH,asl_citizen,a,P1,train,motion_db,x\n"
        "SKY,wlasl,b,1,train,motion_db,x\n"
        "HAPPY,asl_citizen,c,P2,train,train_eval,x\n",
        encoding="utf-8",
    )
    overrides = tmp_path / "overrides.csv"
    overrides.write_text(
        "gloss,dataset,video_id,start_ms,end_ms,reason\n"
        "FISH,asl_citizen,a,300,500,직접 확인\n"
        "HAPPY,asl_citizen,c,300,500,role이 달라도 목록에 있으면 경고하지 않는다\n"
        "FISH,asl_citizen,typo,300,500,영상 ID를 잘못 적음\n",
        encoding="utf-8",
    )
    out = tmp_path / "out/segments.csv"
    code = ts.main(
        [
            str(tmp_path / "kp"),
            str(tmp_path / "kp2"),
            "--manifest",
            str(manifest),
            "--role",
            "motion_db",
            "--overrides",
            str(overrides),
            "--out",
            str(out),
        ]
    )
    assert code == 0
    warning = capsys.readouterr().err
    assert "목록에 없는 직접 지정 구간 1개" in warning
    assert "asl_citizen/typo" in warning and "asl_citizen/c" not in warning
    with out.open(encoding="utf-8") as f:
        rows = {r["gloss"]: r for r in csv.DictReader(f)}
    assert set(rows) == {"FISH", "SKY"}  # train_eval인 HAPPY는 빠진다
    assert rows["FISH"]["role"] == "motion_db"
    assert (rows["FISH"]["start_frame"], rows["FISH"]["end_frame"]) == ("9", "15")
    assert (rows["FISH"]["start_ms"], rows["FISH"]["end_ms"]) == ("300", "500")
    assert rows["FISH"]["method"] == "manual"
    assert (rows["SKY"]["start_frame"], rows["SKY"]["end_frame"]) == ("1", "26")
    assert rows["SKY"]["kept_frames"] == "26"
    assert rows["SKY"]["method"] == "auto"
    assert "barely_cut" in rows["SKY"]["flags"]


def test_main_fails_when_keypoints_are_missing(tmp_path, capsys):
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "gloss,dataset,video_id,role\nFISH,asl_citizen,a,motion_db\n", encoding="utf-8"
    )
    code = ts.main(
        [str(tmp_path), "--manifest", str(manifest), "--out", str(tmp_path / "o.csv")]
    )
    assert code == 1
    assert "키포인트가 없는 영상 1개" in capsys.readouterr().out
