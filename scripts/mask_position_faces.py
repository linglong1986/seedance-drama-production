"""Mask each supplied face on a blocking reference and export an upright PNG."""
from argparse import ArgumentParser
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--coords", choices=("raw", "display"), default="raw",
        help="Full-size source pixels before EXIF orientation (raw, default) "
             "or upright pixels after orientation (display)",
    )
    parser.add_argument("--face", action="append", required=True, nargs=3, type=int,
                        metavar=("X", "Y", "RADIUS"), help="Repeat once per visible face")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".png":
        parser.error("Choose a new .png file")
    if args.output.exists():
        parser.error("Output already exists. Choose a new .png file")

    with Image.open(args.source) as original:
        original.load()
        raw_size = original.size
        orientation = original.getexif().get(274, 1)
        photo = ImageOps.exif_transpose(original).convert("RGB")

    # Draw in the selected coordinate frame. Mirror/rotate the raw mask exactly
    # once, using the same operation as the photo, including EXIF 5 and 7.
    size = raw_size if args.coords == "raw" else photo.size
    mask = Image.new("L", size, 0)
    pen = ImageDraw.Draw(mask)
    for x, y, radius in args.face:
        if radius <= 0 or not (0 <= x < size[0] and 0 <= y < size[1]):
            parser.error(f"Invalid {args.coords} face {(x, y, radius)} for {size}")
        pen.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    if args.coords == "raw" and orientation != 1:
        mask.getexif()[274] = orientation
        mask = ImageOps.exif_transpose(mask)
    photo.paste((128, 128, 128), mask=mask)
    # Do not transfer a source thumbnail or EXIF rotation into the masked file.
    profile = photo.info.get("icc_profile")
    photo.info.clear()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as dest:
        photo.save(dest, format="PNG", icc_profile=profile)
    print(f"{photo.width}x{photo.height}, masks: {len(args.face)}, "
          f"coords: {args.coords}, EXIF: {orientation}")


if __name__ == "__main__":
    main()
