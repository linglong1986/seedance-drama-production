"""Run from the repository root with python -m unittest discover -s tests."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "mask_position_faces.py"
GRAY = (128, 128, 128)


class FaceMaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "source.jpg"
        self.output = Path(tmp.name) / "output.png"

    def fixture(self, orientation):
        size = (320, 180) if orientation <= 4 else (180, 320)
        image = Image.new("RGB", size, "white")
        ImageDraw.Draw(image).rectangle((36, 66, 44, 74), fill="red")
        exif = image.getexif()
        exif[274] = orientation
        image.save(self.source, exif=exif, quality=100)

    def execute(self, *args, success=True):
        before = self.source.read_bytes()
        result = subprocess.run([sys.executable, str(SCRIPT), str(self.source),
                                 str(self.output), *map(str, args)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        self.assertEqual(before, self.source.read_bytes())

    def test_orientation_and_coordinate_frames(self):
        # Independently calculated destinations of raw (40, 70), zero-based.
        centers = [(40, 70), (279, 70), (279, 109), (40, 109),
                   (70, 40), (249, 40), (249, 139), (70, 139)]
        for orientation, center in enumerate(centers, 1):
            self.fixture(orientation)
            for mode in ("default", "raw", "display"):
                with self.subTest(orientation=orientation, mode=mode):
                    point = center if mode == "display" else (40, 70)
                    extra = [] if mode == "default" else ["--coords", mode]
                    self.execute(*extra, "--face", *point, 12)
                    with Image.open(self.output) as masked:
                        self.assertEqual(masked.size, (320, 180))
                        self.assertEqual(masked.getexif().get(274, 1), 1)
                        self.assertEqual(masked.getpixel(center), GRAY)
                        self.assertEqual(masked.getpixel((center[0]+4, center[1]-4)), GRAY)
                        self.assertGreater(masked.getpixel((0, 0))[0], 240)
                        if orientation != 1:
                            self.assertNotEqual(masked.getpixel((40, 70)), GRAY)
                    self.output.unlink()

    def test_plain_png_near_edge(self):
        self.source = self.source.with_suffix(".png")
        Image.new("RGB", (320, 180), "white").save(self.source)
        self.execute("--face", 0, 0, 9)
        with Image.open(self.output) as masked:
            self.assertEqual(masked.getpixel((0, 0)), GRAY)
            self.assertEqual(masked.getpixel((10, 10)), (255, 255, 255))

    def test_multiple_faces_bounds_and_overwrite(self):
        self.fixture(6)
        self.execute("--face", 40, 70, 12, "--face", 100, 270, 9)
        with Image.open(self.output) as masked:
            for point in [(249, 40), (49, 100)]:
                self.assertEqual(masked.getpixel(point), GRAY)
        saved = self.output.read_bytes()
        self.execute("--face", 20, 20, 2, success=False)
        self.assertEqual(saved, self.output.read_bytes())

    def test_invalid_coordinates_rejected_before_save(self):
        self.fixture(6)
        for args in [(), ("--face", 40, 70, 0), ("--face", -1, 4, 2),
                     ("--face", 180, 20, 3),
                     ("--coords", "display", "--face", 40, 180, 8)]:
            self.execute(*args, success=False)
            self.assertFalse(self.output.exists())
