import argparse
from importlib.metadata import version
from pathlib import Path
from statistics import mean
from time import perf_counter


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark YOLO inference on one image.")
    parser.add_argument("image", type=Path)
    parser.add_argument(
        "--model",
        default="yolov8n.pt",
        help="PyTorch .pt, ONNX .onnx, or NCNN model directory",
    )
    parser.add_argument("--imgsz", type=int, choices=(320, 640), default=320)
    args = parser.parse_args()

    model_path = Path(args.model)
    if model_path.suffix == ".pt":
        backend = "PyTorch"
    elif model_path.name.endswith("_ncnn_model") and model_path.is_dir():
        backend = "NCNN"
    elif model_path.suffix == ".onnx" and model_path.is_file():
        backend = "ONNX Runtime"
    else:
        parser.error(
            "--model must be a .pt file, an existing .onnx file, "
            "or an existing *_ncnn_model directory"
        )
    if not args.image.is_file():
        parser.error(f"image not found: {args.image}")

    import cv2
    import torch
    import ultralytics

    image = cv2.imread(str(args.image))
    if image is None:
        parser.error(f"could not read image: {args.image}")

    model = ultralytics.YOLO(args.model, task="detect")
    options = {
        "source": image,
        "imgsz": args.imgsz,
        "rect": False,
        "device": "cpu",
        "save": False,
        "verbose": False,
    }

    warmup, runs = 5, 20
    print(
        f"Model: {args.model} | Backend: {backend} | Device: CPU | "
        f"Input: {args.imgsz}x{args.imgsz}",
        flush=True,
    )
    print(f"Image: {args.image} | Warm-up: {warmup} | Measured runs: {runs}", flush=True)
    for _ in range(warmup):
        model.predict(**options)

    inference_times = []
    predict_times = []
    for _ in range(runs):
        started = perf_counter()
        result = model.predict(**options)[0]
        predict_times.append((perf_counter() - started) * 1000)
        inference_times.append(result.speed["inference"])

    predict_ms = mean(predict_times)
    if backend == "NCNN":
        print(f"NCNN: {version('ncnn')}")
    elif backend == "ONNX Runtime":
        print(f"ONNX Runtime: {version('onnxruntime')}")
    print(f"PyTorch: {torch.__version__} | Ultralytics: {ultralytics.__version__}")
    print(f"Inference only: {mean(inference_times):.2f} ms/image")
    print(f"Full prediction: {predict_ms:.2f} ms/image | {1000 / predict_ms:.2f} FPS")


if __name__ == "__main__":
    main()
