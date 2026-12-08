"""Phase 3 Training Script: fine-tune YOLO11n on the litter dataset and evaluate on TEST only.

Saves final weights to ai/models/litter_yolo11n.pt (git-ignored) and metrics to
ai/models/litter_eval_metrics.json.

Usage:
  python ai/train_litter.py
  python ai/train_litter.py --epochs 15 --imgsz 416
"""
from __future__ import annotations

import argparse
import json
import shutil
import time
from pathlib import Path

import torch
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = Path(__file__).resolve().parent
BACKEND_DIR = ROOT / "backend"
DATA_YAML = AI_DIR / "datasets" / "litter_yolo" / "data.yaml"
MODEL_OUT = AI_DIR / "models" / "litter_yolo11n.pt"
METRICS_OUT = AI_DIR / "models" / "litter_eval_metrics.json"
RUNS_DIR = AI_DIR / "runs" / "litter"


def find_base_weights(name: str) -> Path:
    for p in (Path(name), ROOT / name, BACKEND_DIR / name, AI_DIR / "models" / name):
        if p.is_file():
            return p.resolve()
    return Path(name)


def main():
    parser = argparse.ArgumentParser(description="Fine-tune YOLO11n for litter detection and evaluate on test set.")
    parser.add_argument("--data", default=str(DATA_YAML), help="Path to YOLO data.yaml")
    parser.add_argument("--base-model", default="yolo11n.pt", help="Base YOLO weights")
    parser.add_argument("--epochs", type=int, default=15, help="Training epochs")
    parser.add_argument("--imgsz", type=int, default=416, help="Image size for training and test eval")
    parser.add_argument("--batch", type=int, default=16, help="Batch size")
    args = parser.parse_args()

    data_yaml = Path(args.data).resolve()
    if not data_yaml.is_file():
        raise FileNotFoundError(f"Dataset YAML not found: {data_yaml}. Run 'python ai/prepare_litter_data.py' first.")

    use_gpu = torch.cuda.is_available()
    device = 0 if use_gpu else "cpu"
    print("=" * 60)
    print("LITTER MODEL TRAINING")
    print("=" * 60)
    print(f"Device:        {'CUDA GPU' if use_gpu else 'CPU (torch CPU build)'}")
    print(f"Base weights:  {find_base_weights(args.base_model)}")
    print(f"Dataset YAML:  {data_yaml}")
    print(f"Config:        epochs={args.epochs}, imgsz={args.imgsz}, batch={args.batch}")
    if not use_gpu:
        print("Note: Training on CPU may take roughly 15-35 minutes depending on dataset size.", flush=True)

    base_weights = find_base_weights(args.base_model)
    model = YOLO(str(base_weights))

    t0 = time.time()
    train_results = model.train(
        data=str(data_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=device,
        workers=0 if not use_gpu else 4,
        patience=8,
        project=str(RUNS_DIR),
        name="yolo11n_litter",
        exist_ok=True,
        verbose=True,
    )
    elapsed_min = (time.time() - t0) / 60.0

    best_pt = Path(train_results.save_dir) / "weights" / "best.pt"
    if not best_pt.is_file():
        best_pt = Path(train_results.save_dir) / "weights" / "last.pt"

    MODEL_OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best_pt, MODEL_OUT)
    print(f"\nSaved trained litter weights to: {MODEL_OUT.relative_to(ROOT)} (train time: {elapsed_min:.1f} min)")

    # Evaluate ONLY on held-out TEST split
    print("\n" + "=" * 60)
    print("TEST-SET EVALUATION (held-out split='test' ONLY)")
    print("=" * 60)
    best_model = YOLO(str(MODEL_OUT))
    test_metrics = best_model.val(
        data=str(data_yaml),
        split="test",
        imgsz=args.imgsz,
        device=device,
        workers=0 if not use_gpu else 4,
        project=str(RUNS_DIR),
        name="yolo11n_litter_test",
        exist_ok=True,
        verbose=True,
    )

    precision = float(test_metrics.box.mp)
    recall = float(test_metrics.box.mr)
    map50 = float(test_metrics.box.map50)
    map50_95 = float(test_metrics.box.map)
    cm = test_metrics.confusion_matrix.matrix.tolist() if getattr(test_metrics, "confusion_matrix", None) else []

    summary = {
        "base_model": str(base_weights.name),
        "epochs": args.epochs,
        "imgsz": args.imgsz,
        "device": "cuda" if use_gpu else "cpu",
        "train_minutes": round(elapsed_min, 2),
        "test_split_only": True,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "mAP50": round(map50, 4),
        "mAP50_95": round(map50_95, 4),
        "confusion_matrix_labels": ["litter", "background"],
        "confusion_matrix": cm,
    }
    METRICS_OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"Precision:  {precision:.4f}")
    print(f"Recall:     {recall:.4f}")
    print(f"mAP@0.50:   {map50:.4f}")
    print(f"mAP@0.50:95:{map50_95:.4f}")
    if cm:
        print("Confusion Matrix (rows=predicted [litter, background], cols=actual [litter, background]):")
        for row in cm:
            print("  ", [int(round(v)) for v in row])
    print(f"Saved metrics JSON to: {METRICS_OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
