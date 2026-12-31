"""글로스 이름으로 단어 동작(클립)을 읽는다.

워커는 `ClipStore.get(gloss)`만 부른다. 지금은 `build_pack.py`가 만든 클립 폴더를 읽고,
모션 DB(PostgreSQL)가 생기면 같은 모양의 다른 구현으로 바꾼다.

클립 폴더 (레포 밖, ASL Citizen에서 나온 값이라 레포·공개 링크에 올리지 않는다)
- `index.json`: {"fps": 30, "coords": "mediapipe-raw", "clips": {"HAPPY": {"file": "HAPPY.npz", "frames": 37, ...}}}
  `coords`는 클립의 값이 어느 좌표인지다(`transform.py`). 없으면 `mediapipe-raw`로 본다(전에 만든 폴더).
- `<GLOSS>.npz`: FIELDS의 이름마다 (프레임 수, 값 개수) 배열. 못 잡은 프레임은 그 줄이 NaN.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np

from motion.worker.transform import RAW, check_coords

# 프레임 하나에 담는 값. 얼굴 점 478개는 크기 때문에 넣지 않고 표정 수치 52개만 넣는다.
FIELDS = {
    "pose": 132,  # 몸 33점 x (x, y, z, 보임 정도)
    "pose_world": 99,  # 몸 33점 x 3D(미터)
    "left_hand": 63,  # 손 21점 x (x, y, z)
    "right_hand": 63,
    "left_hand_world": 63,
    "right_hand_world": 63,
    "blendshapes": 52,  # 표정 수치
}
INDEX_NAME = "index.json"
DECIMALS = 5

Frame = dict[str, list[float] | None]


@dataclass(frozen=True)
class Clip:
    gloss: str
    fps: float
    frames: list[Frame]


class ClipNotFound(KeyError):
    """이 글로스의 동작이 없다."""


class ClipStore(Protocol):
    fps: float
    coords: str  # 클립의 값이 어느 좌표인지 (transform.py의 이름)

    def glosses(self) -> set[str]: ...

    def get(self, gloss: str) -> Clip: ...


def to_frames(arrays: dict[str, np.ndarray]) -> list[Frame]:
    """필드별 배열을 프레임별 dict 목록으로 바꾼다. NaN이 있는 줄은 None(못 잡은 프레임)."""
    count = len(next(iter(arrays.values())))
    frames: list[Frame] = [{} for _ in range(count)]
    for name in FIELDS:
        rows = np.asarray(arrays[name], dtype=float)
        missing = np.isnan(rows).any(axis=1)
        values = np.round(rows, DECIMALS).tolist()
        for frame, row, gone in zip(frames, values, missing, strict=True):
            frame[name] = None if gone else row
    return frames


class PackClipStore:
    """`build_pack.py`가 만든 클립 폴더를 읽는다. 한 번 읽은 클립은 기억해 둔다."""

    def __init__(self, pack_dir: str | Path):
        self.dir = Path(pack_dir)
        index = json.loads((self.dir / INDEX_NAME).read_text(encoding="utf-8"))
        self.fps: float = index["fps"]
        self.coords: str = check_coords(index.get("coords", RAW))
        self._files: dict[str, str] = {g: c["file"] for g, c in index["clips"].items()}
        self._cache: dict[str, Clip] = {}

    def glosses(self) -> set[str]:
        return set(self._files)

    def get(self, gloss: str) -> Clip:
        if gloss not in self._files:
            raise ClipNotFound(gloss)
        if gloss not in self._cache:
            with np.load(self.dir / self._files[gloss]) as data:
                frames = to_frames({name: data[name] for name in FIELDS})
            self._cache[gloss] = Clip(gloss, self.fps, frames)
        return self._cache[gloss]
