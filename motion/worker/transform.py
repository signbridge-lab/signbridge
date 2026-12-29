"""좌표 변환 자리.

지금은 MediaPipe가 준 값을 그대로 넘긴다. 어깨 기준 좌표·크기 규칙이 김형준과 확정되면
여기에 변환을 넣고 COORDS 이름을 바꾼다. Redis에 넣는 문서의 `coords`에 이 이름이 들어가므로
읽는 쪽이 어떤 좌표인지 구분할 수 있다.
"""

from __future__ import annotations

from motion.worker.clips import Frame

COORDS = "mediapipe-raw"


def to_output_coords(frames: list[Frame]) -> list[Frame]:
    """클립의 프레임을 내보낼 좌표로 바꾼다. 지금은 바꾸지 않는다."""
    return frames
