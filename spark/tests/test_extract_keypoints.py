"""extract_keypoints의 영상 없이 확인할 수 있는 부분(점 펴기, 프레임 고르기, 결과 변환)을 시험한다."""

from pathlib import Path
from types import SimpleNamespace

import extract_keypoints as ek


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
    kept, last = [], None
    for i in range(n_frames):
        if ek.keep_frame(i, src_fps, target_fps, last):
            kept.append(i)
            last = i / src_fps
    return kept


def test_keep_frame_downsamples_120fps_to_30fps():
    assert kept_indices(120, 30, 12) == [0, 4, 8]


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
