"""Mask faces on a single blocking reference. Coordinates are original image pixels."""
from argparse import ArgumentParser
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--face", action="append", required=True, nargs=3, type=int,
                        metavar=("X", "Y", "RADIUS"), help="Repeat once per visible face")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a new .png file")
    with Image.open(args.source) as original:
        photo = ImageOps.exif_transpose(original).convert("RGB")
    for x, y, radius in args.face:
        if radius <= 0 or not (0 <= x < photo.width and 0 <= y < photo.height):
            parser.error(f"Check face coordinates: {(x, y, radius)}")
    mask = Image.new("L", photo.size, 0)
    pen = ImageDraw.Draw(mask)
    for x, y, radius in args.face:
        pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    photo.paste((128, 128, 128), mask=mask)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as dest:
        photo.save(dest, format="PNG")
    print(f"{photo.width}x{photo.height}, masks: {len(args.face)}")


if __name__ == "__main__":
    main()
