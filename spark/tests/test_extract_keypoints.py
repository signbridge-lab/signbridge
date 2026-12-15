"""extract_keypoints의 영상 없이 확인할 수 있는 부분(점 펴기, 프레임 고르기, 결과 변환)을 시험한다."""

from pathlib import Path
from types import SimpleNamespace

import extract_keypoints as ek
import pytest


def point(x, y, z, visibility=None):
    return SimpleNamespace(x=x, y=y, z=z, visibility=visibility)


def test_flat_handles_missing_landmarks():
    assert ek.flat(None) == []
    assert ek.flat([]) == []


def test_flat_with_visibility():
    pts = [point(0.1, 0.2, 0.3, 0.9), point(0.4, 0.5, 0.6, None)]
    assert ek.flat(pts) == [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]
    assert ek.flat(pts, with_visibility=True) == [
        0.1,
        0.2,
        0.3,
        0.9,
        0.4,
        0.5,
        0.6,
        0.0,
    ]


def kept_indices(src_fps, target_fps, n_frames):
    return [i for i in range(n_frames) if ek.keep_frame(i, src_fps, target_fps)]


@pytest.mark.parametrize(
    ("src_fps", "expected_fps"),
    [
        (15, 15),
        (25, 25),
        (29.97, 29.97),
        (30, 30),
        (31, 30),
        (50, 30),
        (59.94, 30),
        (60, 30),
        (100, 30),
        (120, 30),
    ],
)
def test_kept_frames_match_recorded_fps(src_fps, expected_fps):
    """10초 영상에서 실제로 남는 프레임 수가 기록하는 fps와 맞는다 (#58 리뷰)."""
    seconds = 10
    kept = kept_indices(src_fps, 30, round(src_fps * seconds))
    assert ek.kept_fps(src_fps, 30) == expected_fps
    assert abs(len(kept) - expected_fps * seconds) <= 1


@pytest.mark.parametrize("src_fps", [30.0003, 31, 50, 59.94, 60, 100, 120])
def test_kept_frames_follow_target_time_grid(src_fps):
    """k번째로 남긴 프레임은 목표 시각 k/30초에 가장 가까운 원본 프레임이다(반 프레임 이내)."""
    kept = kept_indices(src_fps, 30, round(src_fps * 10))
    for k, i in enumerate(kept):
        assert abs(i / src_fps - k / 30) <= 0.5 / src_fps + 1e-9


def test_keep_frame_downsamples_120fps_to_every_4th():
    assert kept_indices(120, 30, 12) == [0, 4, 8]


def test_keep_frame_50fps_keeps_30_per_second():
    assert kept_indices(50, 30, 10) == [0, 2, 3, 5, 7, 8]


def test_keep_frame_keeps_every_frame_just_above_target():
    """30.0003fps처럼 30과 거의 같은 원본은 앞부분 프레임을 버리지 않는다."""
    assert kept_indices(30.0003, 30, 300) == list(range(300))


def test_keep_frame_keeps_every_frame_at_or_below_target():
    assert kept_indices(30, 30, 5) == [0, 1, 2, 3, 4]
    assert kept_indices(25, 30, 5) == [0, 1, 2, 3, 4]
    assert kept_indices(29.97, 30, 5) == [0, 1, 2, 3, 4]


def test_frame_values_marks_missing_parts():
    result = SimpleNamespace(
        pose_landmarks=[point(0.5, 0.5, 0.0, 1.0)],
        pose_world_landmarks=[point(0.0, 0.1, 0.2)],
        left_hand_landmarks=None,
        right_hand_landmarks=[point(0.1, 0.1, 0.1)],
        left_hand_world_landmarks=None,
        right_hand_world_landmarks=[point(0.0, 0.0, 0.0)],
        face_landmarks=None,
        face_blendshapes=None,
    )
    v = ek.frame_values(result)
    assert v["left_missing"] is True and v["left_hand"] == []
    assert v["right_missing"] is False and len(v["right_hand"]) == 3
    assert v["face_missing"] is True and v["face"] == [] and v["blendshapes"] == []
    assert v["pose"] == [0.5, 0.5, 0.0, 1.0]


def test_output_path_groups_by_gloss():
    row = {"gloss": "HAPPY", "dataset": "wlasl", "video_id": "26524"}
    assert ek.output_path(Path("out"), row) == Path("out/HAPPY/wlasl_26524.parquet")


@pytest.mark.parametrize(
    ("cpu", "expected"),
    [(16, "local[8,2]"), (8, "local[4,2]"), (3, "local[1,2]"), (1, "local[1,2]")],
)
def test_default_master_uses_half_the_cores_and_one_retry(cpu, expected):
    assert ek.default_master(cpu) == expected
