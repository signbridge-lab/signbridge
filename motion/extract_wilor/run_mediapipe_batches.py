"""spark/extract_keypoints.py(--engine single)를 단어 묶음으로 나눠 돌린다. 중간에 멈춰도 이어서 한다.

영상이 수천 개일 때 쓴다. 터미널 여러 개에서 --part 0/4, 1/4, 2/4, 3/4처럼 나눠 돌리면 그만큼 빨라진다.

실행 (motion/requirements.txt 환경):
    python motion/extract_wilor/run_mediapipe_batches.py --manifest <목록.csv> `
        --model C:/signbridge-data/models/holistic_landmarker.task --out <결과 폴더> --part 0/4

- 단어 하나가 한 묶음이다. 묶음이 끝나면 <out>/<단어> 폴더로 옮기고 <out>/_done/<단어>.csv(요약)를 남긴다.
- 다시 실행하면 _done에 있는 단어는 건너뛴다. 하다 만 묶음은 처음부터 다시 한다.
- 레포 폴더에는 아무것도 쓰지 않는다. 결과 Parquet은 레포에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--model", type=Path, required=True, help="holistic_landmarker.task (레포 밖)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--part", default="0/1", help="k/n: 단어 순서로 n묶음 중 k번째만 (0부터)")
    args = ap.parse_args()

    out_dir, model = args.out.resolve(), args.model.resolve()
    rows = list(csv.DictReader(args.manifest.open(encoding="utf-8-sig")))
    fields = list(rows[0].keys())
    k, n_parts = (int(x) for x in args.part.split("/"))
    glosses = sorted({r["gloss"] for r in rows})
    mine = [g for i, g in enumerate(glosses) if i % n_parts == k]
    done_dir = out_dir / "_done"
    done_dir.mkdir(parents=True, exist_ok=True)
    tmp = out_dir / f"_tmp_w{k}"
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    for g in mine:
        if (done_dir / f"{g}.csv").exists():
            continue
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        batch = tmp / "_batch.csv"
        with batch.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(r for r in rows if r["gloss"] == g)
        t = time.perf_counter()
        r = subprocess.run(
            [sys.executable, "spark/extract_keypoints.py", "--manifest", str(batch), "--model", str(model),
             "--out", str(tmp), "--engine", "single"],
            cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        summary = tmp / "_summary_single.csv"
        if r.returncode != 0 or not summary.exists():
            print(f"{g}: 실패 (코드 {r.returncode}) {r.stderr[-400:]}", flush=True)
            continue
        final = out_dir / g
        if final.exists():
            shutil.rmtree(final)
        if (tmp / g).exists():
            shutil.move(str(tmp / g), str(final))
        names = tmp / "blendshape_names.txt"
        if names.exists() and not (out_dir / names.name).exists():
            shutil.copy(names, out_dir / names.name)
        shutil.move(str(summary), str(done_dir / f"{g}.csv"))
        first_line = r.stdout.strip().splitlines()[0] if r.stdout.strip() else ""
        print(f"{g}: {time.perf_counter() - t:.0f}초 | {first_line}", flush=True)
    if tmp.exists():
        shutil.rmtree(tmp)
    print(f"묶음 {args.part} 끝", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
