"""렌더러가 완성한 수어 영상(MP4)을 받아 저장하고 앱에 내보낸다."""

import os
from pathlib import Path
from tempfile import mkstemp
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from server.paths import sign_video_dir

router = APIRouter(tags=["sign videos"])

# 문장 하나의 영상은 1MB도 안 된다. 잘못 올린 큰 파일로 디스크가 차는 것을 막는다.
MAX_VIDEO_BYTES = 50 * 1024 * 1024
# 파일 이름은 255바이트까지다. 확장자와 임시 파일 이름이 들어갈 자리를 남긴다.
MAX_NAME_LENGTH = 200


class SignVideo(BaseModel):
    traceId: str
    videoUrl: str


def sign_video_path(trace_id: str) -> Path:
    """trace_id는 아무 문자열이나 될 수 있으므로 폴더를 벗어나지 못하게 바꾼다(렌더러와 같은 규칙)."""
    name = quote(trace_id, safe="")
    if len(name) > MAX_NAME_LENGTH:
        raise HTTPException(status_code=422, detail="trace_id is too long")
    return sign_video_dir() / f"{name}.mp4"


@router.put(
    "/sign-videos/{trace_id:path}",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"video/mp4": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def put_sign_video(trace_id: str, request: Request) -> SignVideo:
    """같은 trace_id로 다시 올리면 새 영상으로 바꾼다. 렌더러가 재시도해도 결과가 같다."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "video/mp4":
        raise HTTPException(status_code=415, detail="Content-Type must be video/mp4")
    video = sign_video_path(trace_id)
    video.parent.mkdir(parents=True, exist_ok=True)

    # 다 받은 뒤에 이름을 바꾼다. 받는 중이거나 끊긴 영상이 앱에 나가지 않는다.
    fd, part = mkstemp(dir=video.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as file:
            size, head = 0, b""
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(status_code=413, detail="Video is too large")
                if len(head) < 8:
                    head += chunk[:8]
                file.write(chunk)
        if head[4:8] != b"ftyp":  # MP4 파일은 5번째 바이트부터 ftyp으로 시작한다
            raise HTTPException(status_code=422, detail="Body is not an MP4 file")
        os.replace(part, video)
    except BaseException:
        os.unlink(part)
        raise
    url = request.url_for("sign_video", trace_id=quote(trace_id, safe=""))
    return SignVideo(traceId=trace_id, videoUrl=str(url))


@router.get("/sign-videos/{trace_id:path}", name="sign_video")
def get_sign_video(trace_id: str) -> FileResponse:
    video = sign_video_path(trace_id)
    if not video.is_file():
        raise HTTPException(status_code=404, detail="Sign video not found")
    return FileResponse(video, media_type="video/mp4")
