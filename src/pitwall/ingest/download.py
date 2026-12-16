"""Fetch the pinned regulation PDFs listed in data/sources.json and verify their hashes."""

import hashlib
import json
import urllib.request
from pathlib import Path

USER_AGENT = "pitwall-ingest/0.1 (+https://github.com/adityakad/pitwall)"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download_sources(manifest: Path, raw_dir: Path) -> list[Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in json.loads(manifest.read_text())["documents"]:
        target = raw_dir / doc["filename"]
        if target.exists() and sha256_of(target) == doc["sha256"]:
            print(f"ok      {target.name}")
        else:
            request = urllib.request.Request(doc["url"], headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=120) as resp:
                tmp = target.with_suffix(".part")
                tmp.write_bytes(resp.read())
            actual = sha256_of(tmp)
            if actual != doc["sha256"]:
                tmp.unlink()
                raise RuntimeError(
                    f"{doc['filename']}: sha256 mismatch (got {actual}). "
                    "The FIA may have replaced the file; update data/sources.json."
                )
            tmp.rename(target)
            print(f"fetched {target.name}")
        paths.append(target)
    return paths
