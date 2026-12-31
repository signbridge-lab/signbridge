"""책 쪽 이미지를 독서대에서 찍은 것처럼 바꿔 YOLO 학습 이미지를 늘린다.

입력은 YOLO 형식 폴더(images/<묶음>, labels/<묶음>)다. 기울기, 원근, 휨, 그림자, 밝기,
흐림을 넣고 박스도 같은 변환으로 옮긴다. test 묶음은 실제로 촬영해 쓰므로 만들지 않는다.
"""

import argparse
import random
import zlib
from pathlib import Path

import cv2
import numpy as np

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
# (확률, 최소 각도, 최대 각도). 독서대에서는 책이 조금만 기울므로 작은 각도를 많이 만든다.
TILT_RANGES = ((0.50, 0.0, 3.0), (0.35, 3.0, 8.0), (0.15, 8.0, 15.0))
SPREAD_RATIO = 1.6  # 가로가 세로의 1.6배를 넘으면 두 쪽이 붙은 펼침면으로 본다.


def read_boxes(path: Path) -> np.ndarray:
    """YOLO 라벨을 0~1 비율의 (x1, y1, x2, y2)로 읽는다."""
    rows = [line.split() for line in path.read_text().splitlines() if line.strip()]
    if not rows:
        return np.zeros((0, 4))
    _, cx, cy, w, h = np.array(rows, dtype=float).T
    return np.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], axis=1)


def write_boxes(path: Path, boxes: np.ndarray) -> None:
    lines = [
        f"0 {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}\n"
        for x1, y1, x2, y2 in boxes
    ]
    path.write_text("".join(lines))


def split_spread(image: np.ndarray, boxes: np.ndarray) -> list[tuple[str, np.ndarray, np.ndarray]]:
    """펼침면을 왼쪽·오른쪽 쪽으로 나눈다. 가운데에 걸친 글이 있으면 나누지 않는다."""
    height, width = image.shape[:2]
    crosses = ((boxes[:, 0] < 0.5) & (boxes[:, 2] > 0.5)).any()
    if width / height < SPREAD_RATIO or crosses:
        return [("", image, boxes)]
    half = width // 2
    parts = []
    for name, part, offset in (("_L", image[:, :half], 0.0), ("_R", image[:, half:], 0.5)):
        inside = boxes[(boxes[:, 0] >= offset) & (boxes[:, 2] <= offset + 0.5)].copy()
        inside[:, [0, 2]] = (inside[:, [0, 2]] - offset) * 2
        parts.append((name, part, inside))
    return parts


def pick_tilt(rng: random.Random) -> float:
    chances = [chance for chance, _, _ in TILT_RANGES]
    _, low, high = rng.choices(TILT_RANGES, weights=chances)[0]
    return rng.uniform(low, high) * rng.choice((-1, 1))


class PageCurl:
    """펼친 책의 종이가 책등에서 볼록하게 솟았다가 바깥으로 눕는 모양.

    위에서 비스듬히 내려다본 카메라에 비추므로, 솟은 곳은 크게 보이고 책등 쪽 글자는
    좁아지며 줄이 굽는다. 위치는 모두 픽셀이다.
    """

    def __init__(self, width: int, height: int, rng: random.Random):
        self.center_x, self.center_y = width / 2, height / 2
        self.spine_right = rng.random() < 0.5
        self.light = rng.uniform(0.3, 0.8)
        rise = rng.uniform(0.12, 0.35)  # 책등에서 이만큼(폭 대비) 가는 동안 솟는다
        bump = min(rng.uniform(0.05, 0.22), 0.8 * rise) if rng.random() < 0.7 else 0.0
        fall = rng.uniform(0.2, 0.8)
        self.lean = rng.uniform(-0.8, 0.8)  # 카메라가 위·아래로 치우친 정도
        self.distance = rng.uniform(1.4, 2.4) * max(width, height)

        # 종이를 따라 잰 거리(paper)마다 높이와 위에서 본 가로 위치를 구해 둔다.
        paper = np.linspace(0, 1, 2001)
        level = bump * (1 - np.exp(-paper / rise)) * (1 - fall * paper)
        slope = np.gradient(level, paper)
        across = np.concatenate([[0], np.cumsum(np.sqrt(1 - slope[1:] ** 2) * np.diff(paper))])
        if self.spine_right:
            level, slope, across = level[::-1], -slope[::-1], across[-1] - across[::-1]
        self.paper = paper * width
        self.level = level * width
        self.slope = slope
        zoom = self.distance / (self.distance - self.level)
        self.seen_x = (across * width - self.center_x) * zoom + self.center_x

    def _seen_y(self, paper_x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        level = np.interp(paper_x, self.paper, self.level)
        return self.distance / (self.distance - level), self.lean * level

    def forward(self, points: np.ndarray) -> np.ndarray:
        zoom, shift = self._seen_y(points[:, 0])
        seen_x = np.interp(points[:, 0], self.paper, self.seen_x)
        return np.stack([seen_x, (points[:, 1] - self.center_y) * zoom + self.center_y - shift], 1)

    def inverse(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        # 종이 바깥은 -1로 두어 책상으로 처리한다.
        paper_x = np.interp(x, self.seen_x, self.paper, left=-1, right=-1)
        zoom, shift = self._seen_y(paper_x)
        return paper_x, (y + shift - self.center_y) / zoom + self.center_y

    def shade(self, paper_x: np.ndarray) -> np.ndarray:
        """책등으로 꺾여 들어가는 면일수록 어둡다."""
        return 1 - self.light * np.abs(np.interp(paper_x, self.paper, self.slope))


class PageWarp:
    """책장 휨 → 원근·기울기 순서로 옮기는 변환. 이미지와 박스에 같은 식을 쓴다."""

    def __init__(self, size: tuple[int, int], rng: random.Random):
        self.width, self.height = size
        w, h = self.width, self.height
        self.curl = PageCurl(w, h, rng)
        self.tilt = pick_tilt(rng)

        corners = np.array([[0, 0], [w, 0], [w, h], [0, h]], dtype=np.float32)
        # 원근 보정 뒤에도 조금 남는 비뚤어짐
        jitter = np.array([[rng.uniform(-0.03, 0.03) * s for s in (w, h)] for _ in range(4)])
        angle = np.deg2rad(self.tilt)
        rotate = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        center = np.array([w / 2, h / 2])
        target = ((corners + jitter - center) @ rotate.T + center).astype(np.float32)
        self.matrix = cv2.getPerspectiveTransform(corners, target).astype(np.float64)

        # 휜 책 전체가 들어가도록 화면 크기를 정하고 바깥에 책상이 조금 보이게 한다.
        outline = self._forward(self._outline(0, 0, w, h))
        low, high = outline.min(axis=0), outline.max(axis=0)
        margin = rng.uniform(0.0, 0.07) * max(w, h)
        shift = np.array([[1, 0, margin - low[0]], [0, 1, margin - low[1]], [0, 0, 1.0]])
        self.matrix = shift @ self.matrix
        self.out_size = tuple(int(np.ceil(v)) for v in high - low + 2 * margin)

    @staticmethod
    def _outline(x1: float, y1: float, x2: float, y2: float, count: int = 200) -> np.ndarray:
        xs, ys = np.linspace(x1, x2, count), np.linspace(y1, y2, count)
        top, bottom = np.full(count, y1), np.full(count, y2)
        left, right = np.full(count, x1), np.full(count, x2)
        return np.concatenate(
            [np.stack(p, axis=1) for p in ((xs, top), (xs, bottom), (left, ys), (right, ys))]
        )

    def _forward(self, points: np.ndarray) -> np.ndarray:
        curled = self.curl.forward(points)
        moved = np.column_stack([curled, np.ones(len(curled))]) @ self.matrix.T
        return moved[:, :2] / moved[:, 2:]

    def boxes(self, boxes: np.ndarray) -> np.ndarray:
        out_w, out_h = self.out_size
        size = np.array([self.width, self.height] * 2)
        moved = []
        for box in boxes * size:
            points = self._forward(self._outline(*box)) / (out_w, out_h)
            moved.append([*points.min(axis=0), *points.max(axis=0)])
        return np.clip(np.array(moved).reshape(-1, 4), 0, 1)

    def image(self, image: np.ndarray, background: np.ndarray) -> np.ndarray:
        out_w, out_h = self.out_size
        xs, ys = np.meshgrid(np.arange(out_w, dtype=np.float64), np.arange(out_h, dtype=np.float64))
        inv = np.linalg.inv(self.matrix)
        scale = inv[2, 0] * xs + inv[2, 1] * ys + inv[2, 2]
        page_x, page_y = self.curl.inverse(
            (inv[0, 0] * xs + inv[0, 1] * ys + inv[0, 2]) / scale,
            (inv[1, 0] * xs + inv[1, 1] * ys + inv[1, 2]) / scale,
        )
        inside = (page_x >= 0) & (page_x < self.width) & (page_y >= 0) & (page_y < self.height)
        page = cv2.remap(
            image,
            page_x.astype(np.float32),
            page_y.astype(np.float32),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_REPLICATE,
        )
        page = page * self.curl.shade(page_x)[..., None]
        return np.where(inside[..., None], page, background).astype(np.float32)


def desk_background(size: tuple[int, int], np_rng: np.random.Generator) -> np.ndarray:
    """책 바깥에 보이는 책상. 한 가지 색에 약한 얼룩만 넣는다."""
    width, height = size
    base = np_rng.uniform(25, 215) + np_rng.uniform(-18, 18, 3)
    rough = np_rng.normal(0, 8, (max(2, height // 40), max(2, width // 40), 1)).astype(np.float32)
    grain = cv2.resize(rough, (width, height), interpolation=cv2.INTER_CUBIC)
    return np.clip(base + grain[..., None], 0, 255).astype(np.uint8)


def add_shadow(image: np.ndarray, rng: random.Random) -> np.ndarray:
    """손이나 책등이 만드는 부드러운 그림자를 한쪽에 넣는다."""
    height, width = image.shape[:2]
    angle = rng.uniform(0, 2 * np.pi)
    xs, ys = np.meshgrid(np.linspace(-1, 1, width), np.linspace(-1, 1, height))
    distance = xs * np.cos(angle) + ys * np.sin(angle) - rng.uniform(-0.3, 0.6)
    softness = rng.uniform(0.05, 0.5)
    shade = 1 / (1 + np.exp(-np.clip(distance / softness * 4, -50, 50)))
    return image * (1 - rng.uniform(0.15, 0.5) * shade)[..., None]


def photo_look(image: np.ndarray, rng: random.Random, np_rng: np.random.Generator) -> np.ndarray:
    """그림자, 밝기·색, 흐림, 잡음을 넣는다. 글자 위치는 바뀌지 않는다."""
    result = image.astype(np.float32)
    if rng.random() < 0.6:
        result = add_shadow(result, rng)
    contrast, brightness = rng.uniform(0.75, 1.15), rng.uniform(-30, 25)
    result = (result - 128) * contrast + 128 + brightness
    result *= np_rng.uniform(0.93, 1.07, 3)  # 전등 색 차이

    long_side = max(image.shape[:2])
    kind = rng.random()
    if kind < 0.35:
        result = cv2.GaussianBlur(result, (0, 0), rng.uniform(0.3, 1.3) * long_side / 1280)
    elif kind < 0.5:
        length = max(3, round(rng.uniform(3, 6) * long_side / 1280))
        kernel = np.zeros((length, length), np.float32)
        kernel[length // 2] = 1 / length
        if rng.random() < 0.5:
            kernel = kernel.T
        result = cv2.filter2D(result, -1, kernel)
    result = result + np_rng.normal(0, rng.uniform(0, 6), image.shape)
    return np.clip(result, 0, 255).astype(np.uint8)


def augment(
    image: np.ndarray, boxes: np.ndarray, seed: int, long_side: int = 1280
) -> tuple[np.ndarray, np.ndarray]:
    """이미지 한 장과 박스(0~1 비율)를 변형한다. 같은 seed면 같은 결과가 나온다."""
    rng, np_rng = random.Random(seed), np.random.default_rng(seed)
    scale = min(1.0, long_side / max(image.shape[:2]))
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    warp = PageWarp((image.shape[1], image.shape[0]), rng)
    moved = warp.image(image, desk_background(warp.out_size, np_rng))
    return photo_look(moved, rng, np_rng), warp.boxes(boxes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("source", type=Path, help="images/와 labels/가 있는 YOLO 형식 폴더")
    parser.add_argument("output", type=Path, help="결과를 저장할 새 폴더")
    parser.add_argument("--train-copies", type=int, default=8, help="학습 한 쪽당 변형 장수")
    parser.add_argument("--val-copies", type=int, default=2, help="검증 한 쪽당 변형 장수")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    if args.train_copies < 1 or args.val_copies < 1:
        parser.error("변형 장수는 1 이상이어야 합니다")
    if args.output.exists() and any(args.output.iterdir()):
        parser.error(f"결과 폴더가 비어 있지 않습니다: {args.output}")

    for split, copies in (("train", args.train_copies), ("val", args.val_copies)):
        image_paths = sorted(
            path
            for path in (args.source / "images" / split).glob("*")
            if path.suffix.lower() in IMAGE_SUFFIXES
        )
        if not image_paths:
            parser.error(f"이미지가 없습니다: {args.source / 'images' / split}")
        for kind in ("images", "labels"):
            (args.output / kind / split).mkdir(parents=True, exist_ok=True)

        saved = without_text = 0
        for image_path in image_paths:
            label_path = args.source / "labels" / split / f"{image_path.stem}.txt"
            if not label_path.is_file():
                parser.error(f"라벨이 없습니다: {label_path}")
            image = cv2.imread(str(image_path))
            if image is None:
                parser.error(f"이미지를 읽을 수 없습니다: {image_path}")
            for side, page, boxes in split_spread(image, read_boxes(label_path)):
                # 글이 없는 쪽은 "글자 없음"을 배우는 데 쓰되 한 장만 넣는다.
                for number in range(copies if len(boxes) else 1):
                    name = f"{image_path.stem}{side}_v{number:02d}"
                    result, moved = augment(page, boxes, zlib.crc32(f"{args.seed}:{name}".encode()))
                    target = args.output / "images" / split / f"{name}.jpg"
                    if not cv2.imwrite(str(target), result, [cv2.IMWRITE_JPEG_QUALITY, 88]):
                        parser.error(f"저장하지 못했습니다: {target}")
                    write_boxes(args.output / "labels" / split / f"{name}.txt", moved)
                    saved += 1
                    without_text += not len(boxes)
        print(f"{split}: 원본 {len(image_paths)}장 -> {saved}장 (글자 없는 쪽 {without_text}장)")

    (args.output / "data.yaml").write_text(
        "train: images/train\nval: images/val\nnames:\n  0: text\n"
    )


if __name__ == "__main__":
    main()
