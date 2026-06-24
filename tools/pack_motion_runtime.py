from __future__ import annotations

import argparse
import json
import pickle
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def list_images(directory: Path) -> list[Path]:
    def sort_key(path: Path):
        return int(path.stem) if path.stem.isdigit() else path.name

    return sorted(
        [path for path in directory.iterdir() if path.suffix.lower() in IMAGE_EXTS],
        key=sort_key,
    )


def read_image(path: Path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if image is None:
        raise RuntimeError(f"cannot read image: {path}")
    return image


def read_stack(paths: list[Path], label: str) -> np.ndarray:
    if not paths:
        raise RuntimeError(f"{label} image list is empty")
    frames = [read_image(path) for path in paths]
    shape = frames[0].shape
    dtype = frames[0].dtype
    for index, frame in enumerate(frames[1:], start=1):
        if frame.shape != shape:
            raise RuntimeError(f"{label} frame shape mismatch: 0={shape}, {index}={frame.shape}")
        if frame.dtype != dtype:
            raise RuntimeError(f"{label} frame dtype mismatch: 0={dtype}, {index}={frame.dtype}")
    return np.stack(frames, axis=0)


def pack_clip(root: str | Path, overwrite: bool = False) -> dict:
    root = Path(root)
    full_dir = root / "full_imgs"
    face_dir = root / "face_imgs"
    coords_path = root / "coords.pkl"
    if not full_dir.is_dir():
        raise RuntimeError(f"full_imgs not found: {full_dir}")
    if not face_dir.is_dir():
        raise RuntimeError(f"face_imgs not found: {face_dir}")
    if not coords_path.exists():
        raise RuntimeError(f"coords.pkl not found: {coords_path}")

    packed_dir = root / "packed"
    frames_path = packed_dir / "frames.npy"
    faces_path = packed_dir / "faces.npy"
    metadata_path = packed_dir / "metadata.json"
    if packed_dir.exists() and not overwrite and (frames_path.exists() or faces_path.exists()):
        raise RuntimeError(f"packed runtime exists, use --overwrite: {packed_dir}")
    packed_dir.mkdir(parents=True, exist_ok=True)

    frame_paths = list_images(full_dir)
    face_paths = list_images(face_dir)
    with coords_path.open("rb") as file:
        coords = pickle.load(file)

    frames = read_stack(frame_paths, "full_imgs")
    faces = read_stack(face_paths, "face_imgs")
    frame_count = min(int(frames.shape[0]), int(faces.shape[0]), len(coords))
    if frame_count <= 0:
        raise RuntimeError(f"empty runtime data: {root}")

    np.save(frames_path, frames)
    np.save(faces_path, faces)
    metadata = {
        "version": 1,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "root": str(root),
        "frame_count": frame_count,
        "frames_shape": list(frames.shape),
        "faces_shape": list(faces.shape),
        "frames_dtype": str(frames.dtype),
        "faces_dtype": str(faces.dtype),
    }
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Pack LiveTalking avatar/motion PNG runtime into .npy files.")
    parser.add_argument("paths", nargs="+", help="Avatar or motion clip directories.")
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    for path in args.paths:
        metadata = pack_clip(path, overwrite=args.overwrite)
        print(f"packed: {path}")
        print(json.dumps(metadata, ensure_ascii=False))


if __name__ == "__main__":
    main()
