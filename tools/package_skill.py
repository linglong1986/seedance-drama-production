"""Export the six-file Skill or the optional idea bank from the tracked sources."""
import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
NAME = "seedance-drama-production"
CORE = (
    "SKILL.md",
    "references/short_drama.md",
    "references/ksr_principles.md",
    "references/acting_craft.md",
    "references/continuity.md",
    "references/prompt_writer.md",
)


def export_skill(output):
    files = {name: (ROOT / name).read_bytes() for name in CORE}
    with ZipFile(output, "x") as archive:
        for name, body in files.items():
            entry = ZipInfo(f"{NAME}/{name}")
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, body, compress_type=ZIP_DEFLATED)


def export_ideas(output):
    source = ROOT / "references/编剧+分镜- Short Drama Screenwriter.md"
    body = source.read_bytes()
    start = body.index(b"## Idea bank: 100 short-drama premises")
    with output.open("xb") as handle:
        handle.write(body[start:])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output file, never overwritten")
    parser.add_argument("--ideas", action="store_true", help="Export only the original premises as Markdown")
    args = parser.parse_args()
    if args.ideas:
        export_ideas(args.output)
    else:
        export_skill(args.output)


if __name__ == "__main__":
    main()
