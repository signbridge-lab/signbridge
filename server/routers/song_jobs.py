"""Local song-job mock for exercising the app's server flow."""

from os import getenv
from pathlib import Path
from time import monotonic
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, HttpUrl

router = APIRouter(tags=["song jobs"])

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
DEMO_SONG_ID = "twinkle"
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
    videoUrl: str


class DemoSong(BaseModel):
    id: str = DEMO_SONG_ID
    title: str = "Twinkle, Twinkle, Little Star (mock)"
    titleKo: str = "반짝반짝 작은 별 (목업)"
    duration: int = 0
    color: str = "#22304A"
    lines: list[SongLine]


jobs: dict[str, tuple[str, float]] = {}


def demo_video_path() -> Path | None:
    configured = getenv("SIGNBRIDGE_SONG_MOCK_VIDEO")
    return Path(configured) if configured else None


def current_step(elapsed: float) -> int:
    """경과 시간에 따라 0부터 마지막 단계 번호까지 올라가는 목업 진행 단계."""
    seconds_per_step = DEMO_DELAY_SECONDS / (SONG_STEP_COUNT - 1)
    return min(SONG_STEP_COUNT - 1, int(elapsed / seconds_per_step))


def demo_song(request: Request) -> DemoSong:
    return DemoSong(
        lines=[
            SongLine(
                t=0,
                text="Twinkle, twinkle, little star",
                gloss=["STAR", "TWINKLE", "SMALL"],
                videoUrl=str(request.url_for("song_mock_video")),
            )
        ]
    )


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
    song = demo_song(request)
    total = len(song.lines)
    step = current_step(elapsed)
    video = demo_video_path()
    if video is None or elapsed < DEMO_DELAY_SECONDS:
        return SongJob(title=title, total=total, step=step)
    if not video.is_file():
        return SongJob(
            title=title,
            status="failed",
            error="목업 영상 파일을 찾을 수 없어요.",
            total=total,
            step=step,
        )

    first_line = song.lines[0]
    return SongJob(
        title=title,
        status="done",
        startsIn=0,
        songId=song.id,
        ready=[
            ReadyClip(
                index=0,
                text=first_line.text,
                gloss=first_line.gloss,
                videoUrl=first_line.videoUrl,
            )
        ],
        total=total,
        step=step,
    )


@router.get("/songs")
def list_songs(request: Request) -> list[DemoSong]:
    video = demo_video_path()
    return [demo_song(request)] if video is not None and video.is_file() else []


@router.get("/songs/{song_id}")
def get_song(song_id: str, request: Request) -> DemoSong:
    video = demo_video_path()
    if song_id != DEMO_SONG_ID or video is None or not video.is_file():
        raise HTTPException(status_code=404, detail="Song not found")
    return demo_song(request)


@router.get("/media/song-mock.mp4", name="song_mock_video")
def get_demo_video() -> FileResponse:
    video = demo_video_path()
    if video is None or not video.is_file():
        raise HTTPException(status_code=404, detail="Mock video not found")
    return FileResponse(video, media_type="video/mp4")
