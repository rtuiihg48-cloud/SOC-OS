import re
from pathlib import Path


MANIFEST = Path(__file__).resolve().parents[1] / "runtime_import" / "PKE_RUNTIME_SHA256SUMS.txt"


def test_runtime_manifest_has_72_unique_safe_sha256_entries():
    records = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        digest, relative = line.split("  ", 1)
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        path = Path(relative)
        assert not path.is_absolute()
        assert ".." not in path.parts
        records.append(relative)
    assert len(records) == 72
    assert len(set(records)) == 72
    step7_line = next(
        line for line in MANIFEST.read_text(encoding="utf-8").splitlines()
        if line.endswith("./baseline_source/PKE_STEP7_SOURCE.zip")
    )
    assert step7_line.startswith(
        "20b5926144a8fb24bac363a9cfb3643ae990ac680cac7f093d11baebb2e6af42  "
    )
