"""Recreate the original, byte-exact 1,251-row source audit from the five preserved texts."""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def source_map():
    index = json.loads((ROOT / "references/SOURCE_MANIFEST.json").read_bytes())
    output = io.StringIO(newline="")
    rows = csv.writer(output)
    rows.writerow(["Rule ID", "原始文件", "原始章节", "原始行号", "原始规则内容", "目标 Skill",
                   "目标文件", "目标位置", "迁移类型", "是否完整保留", "SHA256", "审核状态"])
    for item in index["mapped_sources"]:
        path = item["path"]
        raw = (ROOT / path).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != item["sha256"]:
            raise ValueError("source_hash_mismatch: " + path)
        section = "preamble"
        for number, line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
            if line.startswith("#"):
                section = line
            rows.writerow([f"{item['id']}-L{number}", item["original"], section, number, line,
                           path.split("/")[0], path, number, "EXACT_COPY", "YES", digest, "BYTE_VERIFIED"])
    data = output.getvalue().encode("utf-8-sig")
    if hashlib.sha256(data).hexdigest() != index["source_map_sha256"]:
        raise ValueError("source_map_hash_mismatch")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New CSV file, e.g. work/SOURCE_RULE_MAP.csv")
    path = parser.parse_args().output
    result = source_map()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as target:
        target.write(result)
