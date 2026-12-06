"""裁掉截图中多余的底色空白，使报告插图更紧凑。"""
from __future__ import annotations

import pathlib

from PIL import Image, ImageChops

SHOT_DIR = pathlib.Path(__file__).resolve().parent.parent / "docs" / "screenshots"
BG = (244, 246, 251)  # 页面背景色 --bg
TOLERANCE = 6
PADDING = 24


def trim(path: pathlib.Path) -> None:
    img = Image.open(path).convert("RGB")
    bg = Image.new("RGB", img.size, BG)
    diff = ImageChops.difference(img, bg)
    # 阈值化，忽略抗锯齿噪点
    diff = diff.point(lambda x: 255 if x > TOLERANCE else 0)
    bbox = diff.getbbox()
    if not bbox:
        print(f"skip {path.name}（纯背景）")
        return

    left = max(bbox[0] - PADDING, 0)
    top = max(bbox[1] - PADDING, 0)
    right = min(bbox[2] + PADDING, img.width)
    bottom = min(bbox[3] + PADDING, img.height)
    cropped = img.crop((left, top, right, bottom))
    cropped.save(path)
    print(f"{path.name}: {img.size} -> {cropped.size}")


def main() -> None:
    for path in sorted(SHOT_DIR.glob("*.png")):
        trim(path)


if __name__ == "__main__":
    main()
