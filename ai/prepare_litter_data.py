"""Phase 3 Dataset Preparation: download TACO (CC BY 4.0) + optional custom frames,
prevent near-duplicates across splits, and build a 70/20/10 YOLO dataset.

TACO citation & licence:
  Proenca, P. F., & Simoes, P. (2020). TACO: Trash Annotations in Context for
  Litter Detection (arXiv:2003.06975). Images/annotations: CC BY 4.0.
  Official repo toolkit: MIT License (https://github.com/pedropro/TACO).

Usage:
  python ai/prepare_litter_data.py
  python ai/prepare_litter_data.py --max-images 500
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import re
import shutil
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import requests
from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parents[1]
AI_DIR = Path(__file__).resolve().parent
DATASETS_DIR = AI_DIR / "datasets"
TACO_RAW_DIR = DATASETS_DIR / "taco_raw"
CUSTOM_LITTER_DIR = DATASETS_DIR / "custom_litter"
YOLO_OUT_DIR = DATASETS_DIR / "litter_yolo"

TACO_ANNOTATIONS_URL = "https://raw.githubusercontent.com/pedropro/TACO/master/data/annotations.json"
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (A.R.M.O.R academic project)"}


def compute_dhash(img: Image.Image, hash_size: int = 8) -> int:
    """Compute a 64-bit difference hash for near-duplicate detection."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = 0
    for val in diff.flatten():
        bits = (bits << 1) | int(bool(val))
    return bits


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def download_one_taco_image(img_meta: dict, out_dir: Path) -> tuple[int, Path | None, str | None]:
    img_id = int(img_meta["id"])
    dest = out_dir / f"taco_{img_id:05d}.jpg"
    if dest.is_file() and dest.stat().st_size > 1000:
        return img_id, dest, None

    url = img_meta.get("flickr_640_url") or img_meta.get("flickr_url")
    if not url:
        return img_id, None, "no_url"
    try:
        resp = requests.get(url, headers=HTTP_HEADERS, timeout=(5, 10))
        resp.raise_for_status()
        img = Image.open(io.BytesIO(resp.content))
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        ann_w, ann_h = float(img_meta["width"]), float(img_meta["height"])
        if ann_w <= 0 or ann_h <= 0 or w < 32 or h < 32:
            return img_id, None, "invalid_dims"
        ratio_actual = w / h
        ratio_ann = ann_w / ann_h
        if abs(ratio_actual - ratio_ann) / max(ratio_actual, ratio_ann) > 0.08:
            # Fallback to full flickr_url if 640px version has mismatched aspect ratio
            full_url = img_meta.get("flickr_url")
            if full_url and full_url != url:
                resp2 = requests.get(full_url, headers=HTTP_HEADERS, timeout=(5, 12))
                resp2.raise_for_status()
                img = ImageOps.exif_transpose(Image.open(io.BytesIO(resp2.content))).convert("RGB")
                w, h = img.size
                ratio_actual = w / h
            if abs(ratio_actual - ratio_ann) / max(ratio_actual, ratio_ann) > 0.08:
                return img_id, None, "aspect_mismatch"
        img.save(dest, format="JPEG", quality=92)
        return img_id, dest, None
    except Exception as exc:
        dest.unlink(missing_ok=True)
        return img_id, None, str(exc)[:80]


def clip_group_name(stem: str) -> str:
    """Group consecutive frames from the same video clip so they stay in one split."""
    cleaned = re.sub(r"(_frame_?\d+|_f\d+|\d+)$", "", stem, flags=re.IGNORECASE)
    return cleaned or stem


def cluster_items(items: list[dict], dhash_threshold: int = 6) -> list[list[dict]]:
    """Cluster items by clip-group name AND perceptual dHash similarity."""
    n = len(items)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    by_group: dict[str, list[int]] = defaultdict(list)
    for i, item in enumerate(items):
        if item.get("group"):
            by_group[item["group"]].append(i)
    for idxs in by_group.values():
        for k in range(1, len(idxs)):
            union(idxs[0], idxs[k])

    hashes = [it["dhash"] for it in items]
    for i in range(n):
        hi = hashes[i]
        for j in range(i + 1, n):
            if hamming_distance(hi, hashes[j]) <= dhash_threshold:
                union(i, j)

    clusters: dict[int, list[dict]] = defaultdict(list)
    for i, item in enumerate(items):
        clusters[find(i)].append(item)
    return list(clusters.values())


def main():
    parser = argparse.ArgumentParser(description="Prepare TACO + custom litter YOLO dataset (70/20/10 split).")
    parser.add_argument("--max-images", type=int, default=500, help="Max TACO images to include (0 = all 1500)")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for split")
    parser.add_argument("--dhash-thresh", type=int, default=6, help="Hamming distance <= this treated as near-duplicate")
    args = parser.parse_args()

    TACO_RAW_DIR.mkdir(parents=True, exist_ok=True)
    raw_images_dir = TACO_RAW_DIR / "images"
    raw_images_dir.mkdir(parents=True, exist_ok=True)
    ann_path = TACO_RAW_DIR / "annotations.json"

    if not ann_path.is_file():
        print("Downloading TACO annotations.json (CC BY 4.0)...", flush=True)
        resp = requests.get(TACO_ANNOTATIONS_URL, headers=HTTP_HEADERS, timeout=30)
        resp.raise_for_status()
        ann_path.write_bytes(resp.content)

    taco = json.loads(ann_path.read_text(encoding="utf-8"))
    anns_by_img: dict[int, list[dict]] = defaultdict(list)
    for ann in taco["annotations"]:
        anns_by_img[int(ann["image_id"])].append(ann)

    # Filter to images that actually have valid annotations
    candidates = [img for img in taco["images"] if anns_by_img[int(img["id"])]]
    rng = random.Random(args.seed)
    rng.shuffle(candidates)
    if args.max_images > 0:
        candidates = candidates[: args.max_images]

    print(f"Preparing {len(candidates)} TACO images (downloading any missing files)...", flush=True)
    downloaded: dict[int, Path] = {}
    errors = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(download_one_taco_image, meta, raw_images_dir) for meta in candidates]
        for idx, fut in enumerate(as_completed(futures), start=1):
            img_id, path, err = fut.result()
            if path is not None:
                downloaded[img_id] = path
            else:
                errors += 1
            if idx % 100 == 0 or idx == len(candidates):
                print(f"  {idx}/{len(candidates)} checked (ok={len(downloaded)}, skipped={errors})", flush=True)

    meta_by_id = {int(m["id"]): m for m in candidates}
    items: list[dict] = []
    for img_id, path in sorted(downloaded.items()):
        meta = meta_by_id[img_id]
        ann_w, ann_h = float(meta["width"]), float(meta["height"])
        yolo_lines: list[str] = []
        for ann in anns_by_img[img_id]:
            bx, by, bw, bh = [float(v) for v in ann["bbox"]]
            if bw <= 2 or bh <= 2:
                continue
            xc = max(0.0, min(1.0, (bx + bw / 2.0) / ann_w))
            yc = max(0.0, min(1.0, (by + bh / 2.0) / ann_h))
            nw = max(0.001, min(1.0, bw / ann_w))
            nh = max(0.001, min(1.0, bh / ann_h))
            yolo_lines.append(f"0 {xc:.6f} {yc:.6f} {nw:.6f} {nh:.6f}")
        if not yolo_lines:
            continue
        with Image.open(path) as im:
            dhash = compute_dhash(im)
        items.append({
            "id": f"taco_{img_id:05d}",
            "image_path": path,
            "label_text": "\n".join(yolo_lines) + "\n",
            "boxes": len(yolo_lines),
            "dhash": dhash,
            "group": None,
            "source": "taco",
        })

    # Include optional user-labelled custom frames from ai/datasets/custom_litter/
    custom_imgs_dir = CUSTOM_LITTER_DIR / "images"
    custom_lbls_dir = CUSTOM_LITTER_DIR / "labels"
    custom_count = 0
    if custom_imgs_dir.is_dir() and custom_lbls_dir.is_dir():
        for img_path in sorted(custom_imgs_dir.iterdir()):
            if img_path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            lbl_path = custom_lbls_dir / f"{img_path.stem}.txt"
            if not lbl_path.is_file():
                continue
            lines = [ln.strip() for ln in lbl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            normalized_lines = []
            for ln in lines:
                parts = ln.split()
                if len(parts) == 5:
                    normalized_lines.append("0 " + " ".join(parts[1:]))
            if not normalized_lines:
                continue
            with Image.open(img_path) as im:
                dhash = compute_dhash(im)
            items.append({
                "id": f"custom_{img_path.stem}",
                "image_path": img_path,
                "label_text": "\n".join(normalized_lines) + "\n",
                "boxes": len(normalized_lines),
                "dhash": dhash,
                "group": f"custom::{clip_group_name(img_path.stem)}",
                "source": "custom",
            })
            custom_count += 1

    if len(items) < 20:
        raise RuntimeError(f"Too few valid images prepared ({len(items)}).")

    clusters = cluster_items(items, dhash_threshold=args.dhash_thresh)
    rng.shuffle(clusters)

    total_imgs = len(items)
    target_train = int(round(0.70 * total_imgs))
    target_val = int(round(0.20 * total_imgs))

    splits: dict[str, list[dict]] = {"train": [], "val": [], "test": []}
    for cl in clusters:
        if len(splits["train"]) < target_train:
            splits["train"].extend(cl)
        elif len(splits["val"]) < target_val:
            splits["val"].extend(cl)
        else:
            splits["test"].extend(cl)

    # Verify zero near-duplicates across split boundaries
    split_names = ("train", "val", "test")
    cross_dups = 0
    for i_a in range(len(split_names)):
        for i_b in range(i_a + 1, len(split_names)):
            sa, sb = splits[split_names[i_a]], splits[split_names[i_b]]
            for ia in sa:
                for ib in sb:
                    if hamming_distance(ia["dhash"], ib["dhash"]) <= args.dhash_thresh:
                        cross_dups += 1

    if YOLO_OUT_DIR.exists():
        shutil.rmtree(YOLO_OUT_DIR)
    for sp in split_names:
        (YOLO_OUT_DIR / sp / "images").mkdir(parents=True, exist_ok=True)
        (YOLO_OUT_DIR / sp / "labels").mkdir(parents=True, exist_ok=True)
        for it in splits[sp]:
            ext = it["image_path"].suffix.lower() or ".jpg"
            dst_img = YOLO_OUT_DIR / sp / "images" / f"{it['id']}{ext}"
            dst_lbl = YOLO_OUT_DIR / sp / "labels" / f"{it['id']}.txt"
            shutil.copy2(it["image_path"], dst_img)
            dst_lbl.write_text(it["label_text"], encoding="utf-8")

    yaml_text = (
        f"path: {YOLO_OUT_DIR.resolve().as_posix()}\n"
        "train: train/images\n"
        "val: val/images\n"
        "test: test/images\n"
        "nc: 1\n"
        "names:\n"
        "  0: litter\n"
    )
    (YOLO_OUT_DIR / "data.yaml").write_text(yaml_text, encoding="utf-8")

    print("\n" + "=" * 60)
    print("LITTER DATASET READY (70/20/10 split)")
    print("=" * 60)
    print(f"TACO images: {len(items) - custom_count} | Custom frames: {custom_count} | Clusters: {len(clusters)}")
    for sp in split_names:
        n_im = len(splits[sp])
        n_bx = sum(x["boxes"] for x in splits[sp])
        pct = 100.0 * n_im / total_imgs
        print(f"  {sp:5s}: {n_im:4d} images ({pct:4.1f}%), {n_bx:4d} litter boxes")
    print(f"Cross-split near-duplicates (dHash <= {args.dhash_thresh}): {cross_dups}")
    print(f"YOLO config written to: {(YOLO_OUT_DIR / 'data.yaml').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
