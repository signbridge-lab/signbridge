"""화면 없이 인형을 그린다 (OpenGL). 그래픽 카드가 없으면 CPU로 그린다."""

from __future__ import annotations

import os
import sys

import moderngl
import numpy as np

from avatar.renderer import look
from avatar.renderer.doll import FINGERS, Doll
from avatar.renderer.geometry import unit

WIDTH, HEIGHT = 1080, 860
SHADOW_SIZE = 1536
# (카메라 자리, 보는 곳, 세로 화각)
# SKY·HIGH처럼 머리 위로 올린 손과 허리 높이의 손이 모두 화면에 들어온다.
CAMERA = ((0.62, 3.35, 1.52), (0, 0.05, 1.41), 17.5)
# 지문자를 쓸 때: 얼굴과 손만 담아 손가락이 보이게 다가간다
CLOSE_TARGET, CLOSE_FOV = (0.12, 0.05, 1.475), 8.8
KEY_LIGHT = unit(np.array([0.42, 0.72, 0.62]))


def look_at(eye, target) -> np.ndarray:
    eye = np.array(eye, float)
    forward = unit(np.array(target, float) - eye)
    side = unit(np.cross(forward, [0, 0, 1]))
    matrix = np.eye(4)
    matrix[:3, :3] = side, np.cross(side, forward), -forward
    matrix[:3, 3] = -matrix[:3, :3] @ eye
    return matrix


def perspective(fov: float, aspect: float, near=0.3, far=12.0) -> np.ndarray:
    t = 1 / np.tan(np.radians(fov) / 2)
    depth = (far + near) / (near - far), 2 * far * near / (near - far)
    return np.array(
        [[t / aspect, 0, 0, 0], [0, t, 0, 0], [0, 0, *depth], [0, 0, -1, 0]]
    )


def orthographic(half: float, near: float, far: float) -> np.ndarray:
    scale = [1 / half, 1 / half, -2 / (far - near), 1]
    matrix = np.diag(scale)
    matrix[2, 3] = -(far + near) / (far - near)
    return matrix


def open_context() -> moderngl.Context:
    """리눅스는 EGL(모니터 불필요), 맥·윈도우는 기본 방식. AVATAR_GL_BACKEND로 바꿀 수 있다."""
    default = "egl" if sys.platform.startswith("linux") else ""
    backend = os.environ.get("AVATAR_GL_BACKEND", default)
    options = {"backend": backend} if backend else {}
    return moderngl.create_context(standalone=True, require=330, **options)


class Stage:
    """OpenGL은 만든 스레드에서만 쓸 수 있다. 한 스레드에서 만들고 그 스레드에서만 그린다."""

    def __init__(self, doll: Doll):
        self.context = gl = open_context()
        self.device = gl.info["GL_RENDERER"]
        triangles, material = doll.triangles()
        order = np.argsort(material, kind="stable")
        triangles, material = triangles[order].astype("i4"), material[order]
        self.parts = [
            (int(m), int(np.searchsorted(material, m)), int((material == m).sum()))
            for m in np.unique(material)
        ]
        rest = doll.vertices.astype("f4").tobytes()
        self.position = gl.buffer(rest, dynamic=True)
        self.normal = gl.buffer(reserve=len(rest), dynamic=True)
        index = gl.buffer(triangles.tobytes())
        self.paint = gl.program(look.VERTEX, look.FRAGMENT)
        self.depth = gl.program(look.DEPTH_VERTEX, look.DEPTH_FRAGMENT)
        self.figure = gl.vertex_array(
            self.paint,
            [
                (self.position, "3f", "position"),
                (self.normal, "3f", "normal"),
                (gl.buffer(rest), "3f", "rest"),
            ],
            index,
        )
        self.silhouette = gl.vertex_array(
            self.depth, [(self.position, "3f", "position")], index
        )
        self.shadow_map = gl.depth_texture((SHADOW_SIZE, SHADOW_SIZE))
        self.shadow_map.compare_func = "<="
        self.shadow_map.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.shadow_target = gl.framebuffer(depth_attachment=self.shadow_map)
        size = (WIDTH, HEIGHT)
        self.target = gl.framebuffer(
            gl.renderbuffer(size, 4, samples=4), gl.depth_renderbuffer(size, samples=4)
        )
        self.result = gl.framebuffer(gl.renderbuffer(size, 4))

        center = np.array([0, 0.1, 1.35])
        light = orthographic(0.75, 0.5, 5) @ look_at(center + KEY_LIGHT * 2.5, center)
        _set_matrix(self.paint["light_camera"], light)
        _set_matrix(self.depth["camera"], light)
        self.paint["eye"].value = CAMERA[0]
        self.paint["key_light"].value = tuple(KEY_LIGHT)
        self.paint["shadow_map"].value = 0
        tips = np.array([doll.tail(f"{finger}3R") for finger in FINGERS])
        along = unit(tips - [doll.head(f"{finger}3R") for finger in FINGERS])
        self.paint["nail_at"].write(tips.astype("f4").tobytes())
        self.paint["nail_along"].write(along.astype("f4").tobytes())

    def draw(
        self, vertices: np.ndarray, normals: np.ndarray, closeness: float = 0.0
    ) -> bytes:
        """RGB 그림 한 장 (WIDTH x HEIGHT, 위에서 아래로). closeness 1이면 얼굴과 손만 담는다."""
        gl = self.context
        eye, far_target, far_fov = CAMERA
        target = np.array(far_target) * (1 - closeness)
        target += np.array(CLOSE_TARGET) * closeness
        fov = far_fov + (CLOSE_FOV - far_fov) * closeness
        view = perspective(fov, WIDTH / HEIGHT) @ look_at(eye, target)
        _set_matrix(self.paint["camera"], view)
        self.position.write(vertices.astype("f4").tobytes())
        self.normal.write(normals.astype("f4").tobytes())
        gl.enable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        self.shadow_target.use()
        self.shadow_target.clear(depth=1.0)
        self.silhouette.render()
        self.target.use()
        self.target.clear(*look.BACKGROUND, 1)
        self.shadow_map.use(0)
        for material, first, count in self.parts:
            color, gloss = look.MATERIALS[material]
            self.paint["base"].value = color
            self.paint["gloss"].value = gloss
            self.paint["body"].value = material == 0
            self.figure.render(vertices=count * 3, first=first * 3)
        gl.copy_framebuffer(self.result, self.target)
        raw = self.result.read(components=3, alignment=1)
        picture = np.frombuffer(raw, "u1").reshape(HEIGHT, WIDTH, 3)
        return picture[::-1].tobytes()

    def close(self) -> None:
        self.context.release()


def _set_matrix(uniform, matrix: np.ndarray) -> None:
    uniform.write(np.asarray(matrix, "f4").T.tobytes())
