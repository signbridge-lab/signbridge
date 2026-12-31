"""시험용 코드(motion/experiments/ref_fill)를 영상 없이, 만들어 낸 키포인트로 확인한다."""

import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

pytest.importorskip("scipy")  # 시험용 코드만 쓰는 패키지라, 없으면 이 파일은 건너뛴다
sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "experiments" / "ref_fill")
)
import hide_test
import ref_fill as rf

WIDTH, HEIGHT = 640, 480
FRAMES = 30
PALM = 0.1  # 손목~가운뎃손가락 뿌리 (화면 높이 비율)


def hand_shape(spread=1.0):
    """손목이 원점인 편 손 21점. spread로 손가락 벌어진 정도를 바꾼다."""
    points = np.zeros((21, 3))
    points[1:5] = [(-0.03 * k, -0.01 * k, 0) for k in range(1, 5)]  # 엄지
    for base, x in ((5, -0.03), (9, 0.0), (13, 0.025), (17, 0.045)):
        root_y = -PALM if base == 9 else -PALM * 0.9
        for k in range(4):
            points[base + k] = (x * (1 + 0.2 * k * spread), root_y - 0.025 * k, 0)
    return points


def video(missing=(), spread=1.0, shift=0.0):
    """오른손이 왼쪽에서 오른쪽으로 움직이는 영상. missing 프레임은 오른손을 놓친 것. 왼손은 없다."""
    rows = []
    for i in range(FRAMES):
        pose = np.zeros((33, 4))
        pose[11, :2], pose[12, :2] = (0.625, 0.3), (0.375, 0.3)
        pose[15, :2] = (0.7, 0.9)  # 왼 손목은 내려가 있다
        wrist = (0.3 + 0.004 * i + shift, 0.45)
        pose[16, :2] = wrist
        right = hand_shape(spread) + [*wrist, 0]
        rows.append(
            {
                "frame": i,
                "time_ms": i * 33,
                "pose": list(pose.reshape(-1)),
                "left_hand": [],
                "right_hand": [] if i in missing else list(right.reshape(-1)),
                "width": WIDTH,
                "height": HEIGHT,
            }
        )
    return pd.DataFrame(rows)


@pytest.fixture
def word(tmp_path):
    """HAPPY: 오른손이 8~22프레임에서 끊긴 모션 DB 영상 하나와, 끊기지 않은 학습용 영상 셋."""
    folder = tmp_path / "kp" / "HAPPY"
    folder.mkdir(parents=True)
    video(missing=range(8, 23)).to_parquet(folder / "asl_citizen_base.parquet")
    head = "gloss,dataset,video_id,start_frame,end_frame\n"
    refs = [head]
    for k, spread in enumerate((0.9, 1.0, 1.1)):
        video(spread=spread, shift=0.01 * k).to_parquet(
            folder / f"asl_citizen_ref{k}.parquet"
        )
        refs.append(f"HAPPY,asl_citizen,ref{k},0,{FRAMES - 1}\n")
    refs.append("HAPPY,asl_citizen,no_file,0,29\nHAPPY,asl_citizen,no_hand,,\n")
    motion, train = tmp_path / "motion.csv", tmp_path / "train.csv"
    motion.write_text(
        head + f"HAPPY,asl_citizen,base,0,{FRAMES - 1}\n", encoding="utf-8"
    )
    train.write_text("".join(refs), encoding="utf-8")
    rf.configure([tmp_path / "kp"], motion, train)
    return tmp_path, motion, train


def test_ranges_shortens_runs():
    assert rf.ranges([7, 1, 2, 3]) == "1~3, 7"
    assert rf.ranges([]) == ""


def test_dtw_matches_a_slower_copy():
    x = np.linspace(0, 1, 10)[:, None]
    y = np.linspace(0, 1, 20)[:, None]
    cost, match = rf.dtw(x, y)
    assert cost < 0.05
    assert match[0] == 0 and match[-1] >= 18
    assert (np.diff(match) >= 0).all()


def test_keep_bones_restores_finger_lengths():
    shape = hand_shape()[None]
    shrunk = rf.keep_bones(shape * 0.5, rf.bone_lengths(shape))
    assert shrunk == pytest.approx(shape)


def test_drop_wrong_removes_the_copy_of_a_hand_drawn_twice():
    size = np.array([WIDTH, HEIGHT])
    pose = np.zeros((1, 33, 2))
    pose[0, 15], pose[0, 16] = (
        (0.52 * WIDTH, 0.5 * HEIGHT),
        (0.48 * WIDTH, 0.5 * HEIGHT),
    )
    spot = hand_shape() + [0.48, 0.5, 0]  # 두 손이 모두 오른 손목 자리에 그려졌다
    hands = {"left": spot[None].copy(), "right": spot[None].copy()}
    wrong, dup, odd, typical = rf.drop_wrong(hands, pose, size)

    assert dup["left"].tolist() == [True] and dup["right"].tolist() == [False]
    assert not wrong["left"].any() and not odd["left"].any()
    assert np.isnan(hands["left"]).all() and not np.isnan(hands["right"]).any()
    assert typical[1] == pytest.approx(PALM * HEIGHT)


def test_segments_skip_videos_without_a_segment(word):
    seg = rf.segments()
    assert set(seg.role) == {"motion_db", "train_eval"}
    assert "no_hand" not in set(seg.video_id)


def test_long_gap_takes_hand_shape_from_other_videos(word):
    _, chosen, res = rf.process("HAPPY")

    assert len(chosen) == 3  # 키포인트 파일이 없는 영상은 건너뛴다
    assert res["unused"] == {"left": True, "right": False}
    assert np.isnan(res["left"]).all()
    assert (res["right_method"][8:23] == "ref_long").all()
    assert (res["right_method"][:8] == "").all()
    # 메운 손의 손목은 base의 몸 손목을 따라간다
    truth = video()["right_hand"].map(lambda v: np.reshape(v, (21, 3))[0, :2])
    filled = res["right"][8:23, 0, :2]
    assert filled == pytest.approx(np.stack(truth[8:23].to_list()), abs=0.01)
    # 안 쓰는 왼팔은 어깨 바로 아래로 내린 자세로 고정된다 (원래 손목 x는 0.7)
    assert res["pose_xy"][:, 15, 0] == pytest.approx(0.664)


def test_main_writes_report_and_results(word, capsys):
    tmp_path, motion, train = word
    out, save = tmp_path / "out" / "report.csv", tmp_path / "saved"
    args = ["--keypoints", tmp_path / "kp", "--motion-segments", motion]
    args += ["--ref-segments", train, "--out", out, "--save", save]
    assert rf.main([str(a) for a in args]) == 0

    with out.open(encoding="utf-8-sig") as f:
        (row,) = csv.DictReader(f)
    assert row["gloss"] == "HAPPY" and row["refs"] == "3"
    assert row["r_long"] == "8~22" and row["l_unused"] == "True"
    saved = np.load(save / "HAPPY.npz")
    assert saved["right"].shape == (FRAMES, 21, 3)
    assert saved["right_method"][10] == "ref_long"


def test_hide_test_measures_error_against_the_hidden_frames(word):
    rows = pd.DataFrame(hide_test.hide_word("HAPPY", lengths=(1, 3)))

    assert set(rows.test) >= {"inner01", "inner03", "open(one end)", "none(no end)"}
    assert set(rows.side) == {"right"}  # 왼손은 한 번도 안 잡혀 가릴 것이 없다
    # 일정하게 움직이는 손이라 앞뒤를 이으면 거의 그대로 되살아난다
    assert rows[rows.test == "inner01"].err.max() < 0.05
