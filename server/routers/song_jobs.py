"""Local song-job mock for exercising the app's server flow."""

from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl

from server.paths import DATA_DIR, media_dir

router = APIRouter(tags=["song jobs"])

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
DEMO_DELAY_SECONDS = 3
# 앱(app/src/api/client.ts)의 동요 처리 단계 수: 소리 받기, 가사 듣기, 글로스, 영상 만들기.
SONG_STEP_COUNT = 4


class SongRequest(BaseModel):
    title: str = "YouTube 동요"
    url: HttpUrl


class ReadyClip(BaseModel):
    index: int
    text: str
    gloss: list[str]
    videoUrl: str


class SongJob(BaseModel):
    kind: Literal["song"] = "song"
    status: Literal["processing", "done", "failed"] = "processing"
    title: str
    startsIn: int | None = None
    error: str | None = None
    songId: str | None = None
    ready: list[ReadyClip] = Field(default_factory=list)
    total: int | None = None
    step: int = 0


class SongLine(BaseModel):
    t: int
    text: str
    gloss: list[str]
    videoUrl: str | None = None


class Song(BaseModel):
    id: str
    title: str
    titleKo: str
    duration: int
    color: str
    lines: list[SongLine]


_song = Song.model_validate_json((DATA_DIR / "twinkle.json").read_bytes())

jobs: dict[str, tuple[str, float]] = {}


def line_video_path(song_id: str, line_no: int) -> Path:
    """가사 줄별 수어 영상 위치: <영상 폴더>/songs/<곡 ID>/<줄 번호>.mp4"""
    return media_dir() / "songs" / song_id / f"{line_no}.mp4"


def current_step(elapsed: float) -> int:
    """경과 시간에 따라 0부터 마지막 단계 번호까지 올라가는 목업 진행 단계."""
    seconds_per_step = DEMO_DELAY_SECONDS / (SONG_STEP_COUNT - 1)
    return min(SONG_STEP_COUNT - 1, int(elapsed / seconds_per_step))


def song_with_videos(request: Request) -> Song:
    """영상 파일이 있는 줄에만 재생 주소를 넣는다. 줄 번호는 1부터 센다."""
    lines = []
    for line_no, line in enumerate(_song.lines, start=1):
        video_url = None
        if line_video_path(_song.id, line_no).is_file():
            video_url = str(
                request.url_for("line_video", song_id=_song.id, line_no=line_no)
            )
        lines.append(line.model_copy(update={"videoUrl": video_url}))
    return _song.model_copy(update={"lines": lines})


@router.post("/songs", status_code=202)
def create_song_job(request: SongRequest) -> dict[str, str]:
    if request.url.host not in YOUTUBE_HOSTS:
        raise HTTPException(status_code=422, detail="YouTube URL required")

    job_id = str(uuid4())
    trace_id = str(uuid4())
    jobs[job_id] = (request.title, monotonic())
    return {"jobId": job_id, "traceId": trace_id}


@router.get("/jobs/{job_id}")
def get_song_job(job_id: str, request: Request) -> SongJob:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    title, created_at = job
    elapsed = monotonic() - created_at
    total = len(_song.lines)
    step = current_step(elapsed)
    if elapsed < DEMO_DELAY_SECONDS:
        return SongJob(title=title, total=total, step=step)

    # 앱은 영상이 없는 줄에서 다음 줄로 넘어가지 못하므로 모든 줄의 영상이 있어야 완료로 본다.
    song = song_with_videos(request)
    missing = [str(no) for no, line in enumerate(song.lines, 1) if not line.videoUrl]
    if missing:
        return SongJob(
            title=title,
            status="failed",
            error=f"수어 영상이 없는 줄이 있어요: {', '.join(missing)}번째 줄",
            total=total,
            step=step,
        )

    return SongJob(
        title=title,
        status="done",
        startsIn=0,
        songId=song.id,
        ready=[
            ReadyClip(index=index, **line.model_dump(exclude={"t"}))
            for index, line in enumerate(song.lines)
        ],
        total=total,
        step=step,
    )


@router.get("/songs")
def list_songs(request: Request) -> list[Song]:
    return [song_with_videos(request)]


@router.get("/songs/{song_id}")
def get_song(song_id: str, request: Request) -> Song:
    if song_id != _song.id:
        raise HTTPException(status_code=404, detail="Song not found")
    return song_with_videos(request)


@router.get("/media/songs/{song_id}/{line_no}.mp4", name="line_video")
def get_line_video(song_id: str, line_no: int) -> FileResponse:
    # 등록된 곡의 영상만 내보낸다. 주소에 넣은 임의 경로로 다른 파일을 읽지 못하게 한다.
    if song_id != _song.id:
        raise HTTPException(status_code=404, detail="Song not found")
    video = line_video_path(song_id, line_no)
    if not video.is_file():
        raise HTTPException(status_code=404, detail="Line video not found")
    return FileResponse(video, media_type="video/mp4")
