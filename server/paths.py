"""서버가 읽는 책·동요 데이터와 수어 영상의 위치."""

from os import getenv
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
DATA_DIR = SERVER_DIR / "data"


def media_dir() -> Path:
    """수어 영상 폴더. SIGNBRIDGE_MEDIA_DIR이 비어 있으면 server/media를 쓴다."""
    return Path(getenv("SIGNBRIDGE_MEDIA_DIR") or SERVER_DIR / "media")


def sign_video_dir() -> Path:
    """렌더러가 올린 영상 폴더. SIGNBRIDGE_SIGN_VIDEO_DIR이 비어 있으면 <영상 폴더>/sign-videos를 쓴다."""
    return Path(getenv("SIGNBRIDGE_SIGN_VIDEO_DIR") or media_dir() / "sign-videos")
