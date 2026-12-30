"""WiLoR로 영상 프레임마다 손 키포인트(손마다 21점)를 뽑아 영상 하나당 npz 하나로 저장한다.

실행 (WiLoR용 가상환경에서. 설치는 이 폴더의 README.md):
    python motion/extract_wilor/run_wilor.py --wilor-dir C:/signbridge-data/WiLoR `
        --manifest C:/signbridge-data/manifests/all100_clean.csv `
        --out C:/signbridge-data/keypoints/wilor_raw

- 손 검출(YOLO) 뒤 손마다 WiLoR을 돌린다. 프레임마다 왼손, 오른손을 점수가 가장 높은 것 하나씩만 남긴다.
- 키포인트 순서는 MediaPipe 손 21점과 같다(손목, 엄지 4, 검지 4, 중지 4, 약지 4, 새끼 4).
- 남기는 프레임은 spark/extract_keypoints.py와 같은 규칙(keep_frame)이라, 두 결과의 프레임 번호가 같다.
- WiLoR 코드, 모델 파일, MANO 파일, 결과 npz는 레포에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "spark"))

from extract_keypoints import keep_frame


def output_path(out_dir: Path, row: dict) -> Path:
    return out_dir / f"{row['gloss']}__{row['dataset']}_{row['video_id']}.npz"


def pick_part(rows: list[dict], part: str) -> list[dict]:
    """part가 'k/n'이면 단어를 이름순으로 n묶음으로 나눈 것 중 k번째(0부터) 묶음의 영상만 남긴다."""
    if not part:
        return rows
    k, n_parts = (int(x) for x in part.split("/"))
    order = {g: i for i, g in enumerate(sorted({r["gloss"] for r in rows}))}
    return [r for r in rows if order[r["gloss"]] % n_parts == k]


def cam_crop_to_full(cam_bbox, box_center, box_size, img_size, focal_length):
    """손 상자 기준 카메라 값을 영상 전체 기준 위치(tx, ty, tz)로 바꾼다(WiLoR demo.py와 같은 계산)."""
    import torch

    img_w, img_h = img_size[:, 0], img_size[:, 1]
    cx, cy, b = box_center[:, 0], box_center[:, 1], box_size
    bs = b * cam_bbox[:, 0] + 1e-9
    tz = 2 * focal_length / bs
    tx = (2 * (cx - img_w / 2.0) / bs) + cam_bbox[:, 1]
    ty = (2 * (cy - img_h / 2.0) / bs) + cam_bbox[:, 2]
    return torch.stack([tx, ty, tz], dim=-1)


def project(points: np.ndarray, cam_t: np.ndarray, focal: float, img_w: int, img_h: int) -> np.ndarray:
    """3D 관절(미터)을 영상 픽셀 좌표로 비춘다."""
    p = points + cam_t
    x = focal * p[:, 0] / p[:, 2] + img_w / 2.0
    y = focal * p[:, 1] / p[:, 2] + img_h / 2.0
    return np.stack([x, y], axis=1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wilor-dir", type=Path, required=True, help="레포 밖에 받아 둔 WiLoR 폴더")
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--target-fps", type=float, default=30.0)
    ap.add_argument("--conf", type=float, default=0.3, help="손 검출 점수 기준")
    ap.add_argument("--rescale", type=float, default=2.0, help="손 상자를 넓히는 배율(WiLoR 기본값)")
    ap.add_argument("--only", nargs="*", default=None, help="이 단어들만")
    ap.add_argument("--skip-existing", action="store_true", help="이미 npz가 있는 영상은 건너뛴다(이어서 하기)")
    ap.add_argument("--part", default="", help="k/n: 단어 순서로 n묶음 중 k번째만 (0부터)")
    args = ap.parse_args()

    manifest, out_dir = args.manifest.resolve(), args.out.resolve()
    wilor_dir = args.wilor_dir.resolve()
    # WiLoR은 모델과 MANO 파일을 실행 폴더 기준 상대 경로로 읽는다.
    os.chdir(wilor_dir)
    sys.path.insert(0, str(wilor_dir))
    if os.name == "nt":
        # WiLoR 코드는 EGL(리눅스)을 기본으로 고른다. Windows에는 없어서 미리 바꿔 둔다(그리기는 쓰지 않는다).
        os.environ.setdefault("PYOPENGL_PLATFORM", "win32")

    import cv2
    import torch
    import wilor.models.wilor as wilor_module
    from ultralytics import YOLO
    from wilor.datasets.vitdet_dataset import ViTDetDataset
    from wilor.models import load_wilor
    from wilor.utils import recursive_to

    # 모델이 만들어질 때 화면 밖 렌더러를 띄우려 한다(EGL 필요). 키포인트만 쓰므로 끈다.
    wilor_module.MeshRenderer = lambda *a, **k: None

    rows = pick_part(list(csv.DictReader(manifest.open(encoding="utf-8-sig"))), args.part)
    out_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    model, cfg = load_wilor(
        checkpoint_path="./pretrained_models/wilor_final.ckpt",
        cfg_path="./pretrained_models/model_config.yaml",
    )
    detector = YOLO("./pretrained_models/detector.pt")
    use_gpu = torch.cuda.is_available()
    device = torch.device("cuda" if use_gpu else "cpu")
    model = model.to(device).eval()
    detector = detector.to(device)
    print(f"모델 읽기 {time.perf_counter() - t0:.1f}초, 장치 {device}", flush=True)

    def wait_gpu() -> None:
        if use_gpu:
            torch.cuda.synchronize()

    for row in rows:
        if args.only and row["gloss"] not in args.only:
            continue
        target = output_path(out_dir, row)
        if args.skip_existing and target.exists():
            continue
        cap = cv2.VideoCapture(row["path"])
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frames, seconds, n_det = [], [], []
        # [왼손, 오른손] 순서. 없으면 NaN
        kp2d, kp3d, conf, bbox = [], [], [], []
        camt, focals, dup = [], [], []
        width = height = 0
        index = 0
        while cap.grab():
            if keep_frame(index, src_fps, args.target_fps):
                ok, img = cap.retrieve()
                if not ok:
                    break
                h, w = img.shape[:2]
                width, height = w, h
                fcam = np.full((2, 3), np.nan, np.float32)
                ffocal = np.nan
                f2d = np.full((2, 21, 2), np.nan, np.float32)
                f3d = np.full((2, 21, 3), np.nan, np.float32)
                fconf = np.zeros(2, np.float32)
                fbox = np.full((2, 4), np.nan, np.float32)
                wait_gpu()
                t = time.perf_counter()
                det = detector(img, conf=args.conf, verbose=False)[0]
                data = det.boxes.data.detach().cpu().numpy().reshape(-1, 6)
                n_det.append(len(data))
                sides_seen = [int(c) for c in data[:, 5]]
                # 같은 쪽 손으로 두 번 잡힘(왼/오른 헷갈림 의심)
                dup.append(len(sides_seen) >= 2 and len(set(sides_seen)) == 1)
                # 손마다(왼, 오른) 점수가 가장 높은 상자 하나
                picked = {}
                for x1, y1, x2, y2, c, cls in data:
                    side = int(cls)  # 검출 모델의 클래스 번호: 0 왼손, 1 오른손
                    if side not in picked or c > picked[side][4]:
                        picked[side] = (x1, y1, x2, y2, c)
                if picked:
                    sides = sorted(picked)
                    boxes = np.array([picked[s][:4] for s in sides], np.float32)
                    right = np.array(sides, np.float32)
                    ds = ViTDetDataset(cfg, img, boxes, right, rescale_factor=args.rescale)
                    batch = torch.utils.data.default_collate([ds[i] for i in range(len(ds))])
                    batch = recursive_to(batch, device)
                    with torch.no_grad():
                        out = model(batch)
                    mult = 2 * batch["right"] - 1
                    pred_cam = out["pred_cam"]
                    pred_cam[:, 1] = mult * pred_cam[:, 1]
                    img_size = batch["img_size"].float()
                    focal = cfg.EXTRA.FOCAL_LENGTH / cfg.MODEL.IMAGE_SIZE * img_size.max()
                    cam_t = (
                        cam_crop_to_full(
                            pred_cam, batch["box_center"].float(), batch["box_size"].float(),
                            img_size, focal,
                        )
                        .detach().cpu().numpy()
                    )
                    joints = out["pred_keypoints_3d"].detach().cpu().numpy()
                    for i, s in enumerate(sides):
                        j = joints[i].copy()
                        # WiLoR은 왼손을 좌우로 뒤집어 오른손처럼 계산한다. 결과를 다시 뒤집는다.
                        j[:, 0] = (2 * s - 1) * j[:, 0]
                        f3d[s] = j
                        f2d[s] = project(j, cam_t[i], float(focal), w, h)
                        fconf[s] = picked[s][4]
                        fcam[s] = cam_t[i]
                        fbox[s] = boxes[i]
                    ffocal = float(focal)
                wait_gpu()
                seconds.append(time.perf_counter() - t)
                frames.append(index)
                kp2d.append(f2d)
                kp3d.append(f3d)
                conf.append(fconf)
                bbox.append(fbox)
                camt.append(fcam)
                focals.append(ffocal)
            index += 1
        cap.release()
        n = len(frames)
        if n == 0:
            print(f"{row['gloss']} {row['video_id']}: 프레임을 읽지 못함", flush=True)
            continue
        conf_a = np.asarray(conf)
        sec = np.asarray(seconds)
        # 중간에 꺼져도 반쯤 쓴 파일이 남지 않게 임시 이름으로 쓰고 바꾼다
        tmp = target.with_name(target.stem + ".part.npz")
        np.savez(
            tmp,
            frame=np.asarray(frames), kp2d=np.asarray(kp2d), kp3d=np.asarray(kp3d),
            conf=conf_a, bbox=np.asarray(bbox), seconds=sec, n_det=np.asarray(n_det),
            src_fps=src_fps, video_id=row["video_id"],
            cam_t=np.asarray(camt), focal=np.asarray(focals), dup_side=np.asarray(dup),
            width=width, height=height,
        )
        os.replace(tmp, target)
        print(
            f"{row['gloss']} {row['video_id']}: {n}프레임, 한 장 {sec[1:].mean() if n > 1 else sec.mean():.3f}초, "
            f"손 검출 왼 {(conf_a[:, 0] > 0).mean():.0%} 오른 {(conf_a[:, 1] > 0).mean():.0%}",
            flush=True,
        )
    if use_gpu:
        print(f"GPU 최대 사용 {torch.cuda.max_memory_allocated() / 2**30:.2f}GB (torch 기준)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
