"""키포인트를 내보낼 좌표로 바꾸는 계산.

좌표는 두 가지다. 클립 폴더의 `index.json`과 Redis에 넣는 문서의 `coords`·`version`에 어느 쪽인지 적는다.
- `mediapipe-raw` (version 0): MediaPipe가 준 값 그대로.
- `shoulder-v1` (version 1): 양 어깨의 가운데가 0, 어깨 너비가 1.
  규칙과 이유는 `shared/schemas/proposals/0004-keypoint-coords.md`.

계산은 클립 폴더를 만들 때(`build_pack.py`, 기본이 `shoulder-v1`) 한 번 한다. 워커는 계산하지 않고
클립 폴더에 적힌 좌표 이름을 문서에 그대로 적는다.

`shoulder-v1`의 계산 (클립 하나 = 수어 구간만 자른 단어 하나 단위)
- 3D 묶음(`pose_world`, `*_hand_world`): 프레임마다 그 프레임의 어깨 가운데를 빼고,
  클립의 3D 어깨 너비(가운데값)로 나눈다. 손은 손 모양(손목에서 각 점까지)을 몸의 손목(15·16번)에
  다시 붙인 뒤 옮긴다.
- 화면 묶음(`pose`, `left_hand`, `right_hand`): x·y를 픽셀로 바꾼 뒤 클립의 어깨 가운데(가운데값)를 빼고
  클립의 화면 어깨 너비(가운데값)로 나눈다. z는 0점을 옮기지 않고 단위만 바꾼다.
- `pose`의 보임 정도와 `blendshapes`는 그대로 둔다. 못 잡은 프레임(NaN 줄)은 그대로 남는다.
  몸을 못 잡은 프레임은 손목 자리를 알 수 없어 3D 손도 못 잡은 것이 된다.
"""

from __future__ import annotations

import numpy as np

RAW = "mediapipe-raw"
SHOULDER = "shoulder-v1"
VERSIONS = {RAW: 0, SHOULDER: 1}  # 좌표 이름 → 문서의 version
LEFT_SHOULDER, RIGHT_SHOULDER = 11, 12
WRISTS = {"left": 15, "right": 16}  # 몸 점에서 그 손의 손목 번호


class CannotConvert(ValueError):
    """이 클립은 어깨 기준으로 바꿀 수 없다 (어깨를 잰 프레임이 없다)."""


def check_coords(coords) -> str:
    """아는 좌표 이름이면 그대로 돌려주고, 아니면 멈춘다."""
    if coords not in VERSIONS:
        raise ValueError(f"모르는 좌표 이름: {coords!r} ({list(VERSIONS)} 가운데 하나)")
    return coords


def _typical(values: np.ndarray, what: str) -> np.ndarray:
    """값을 잰 프레임들의 가운데값. 잰 프레임이 없으면 바꿀 수 없다."""
    seen = values[~np.isnan(values).reshape(len(values), -1).any(axis=1)]
    if not len(seen):
        raise CannotConvert(f"{what}를 잰 프레임이 없음")
    return np.median(seen, axis=0)


def _shoulder_width(points: np.ndarray, what: str) -> float:
    gaps = np.linalg.norm(points[:, LEFT_SHOULDER] - points[:, RIGHT_SHOULDER], axis=1)
    width = float(_typical(gaps, what))
    if width <= 0:
        raise CannotConvert(f"{what}가 0")
    return width


def to_shoulder(
    arrays: dict[str, np.ndarray], width: int, height: int
) -> dict[str, np.ndarray]:
    """클립 하나의 필드별 배열(mediapipe-raw)을 shoulder-v1로 바꾼 새 배열을 돌려준다.

    arrays: `clips.FIELDS`의 이름마다 (프레임 수, 값 개수) 배열. 못 잡은 프레임은 NaN 줄.
    width, height: 그 영상의 가로·세로 픽셀 수.
    """
    out = {"blendshapes": arrays["blendshapes"].copy()}

    # 3D 묶음: 프레임마다 어깨 가운데가 0
    world = arrays["pose_world"].reshape(-1, 33, 3)
    length = _shoulder_width(world, "3D 어깨 너비")
    center = (world[:, [LEFT_SHOULDER]] + world[:, [RIGHT_SHOULDER]]) / 2
    out["pose_world"] = ((world - center) / length).reshape(-1, 99)
    for side, wrist in WRISTS.items():
        name = f"{side}_hand_world"
        hand = arrays[name].reshape(-1, 21, 3)
        shape = hand - hand[:, [0]]  # 손목에서 각 점까지
        moved = (world[:, [wrist]] + shape - center) / length
        out[name] = moved.reshape(-1, 63)

    # 화면 묶음: 클립마다 0점 하나. 픽셀로 바꿔 x와 y의 단위를 맞춘다.
    size = np.array([width, height], dtype=float)
    pose = arrays["pose"].reshape(-1, 33, 4)
    pixels = pose[..., :2] * size
    span = _shoulder_width(pixels, "화면 어깨 너비")
    middle = _typical(
        (pixels[:, LEFT_SHOULDER] + pixels[:, RIGHT_SHOULDER]) / 2, "화면 어깨 가운데"
    )
    new_pose = pose.copy()
    new_pose[..., :2] = (pixels - middle) / span
    new_pose[..., 2] = pose[..., 2] * width / span
    out["pose"] = new_pose.reshape(-1, 132)
    for side in WRISTS:
        name = f"{side}_hand"
        hand = arrays[name].reshape(-1, 21, 3)
        new_hand = hand.copy()
        new_hand[..., :2] = (hand[..., :2] * size - middle) / span
        new_hand[..., 2] = hand[..., 2] * width / span
        out[name] = new_hand.reshape(-1, 63)
    return out
