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


def fetch(url: str, target: Path) -> str:
    """Saves the file and returns its sha256. Nothing half-loaded stays behind."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    tmp = target.with_suffix(".part")
    with urllib.request.urlopen(request, timeout=120) as resp:
        tmp.write_bytes(resp.read())
    tmp.rename(target)
    return sha256_of(target)


def download_sources(manifest: Path, raw_dir: Path) -> list[Path]:
    raw_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in json.loads(manifest.read_text())["documents"]:
        target = raw_dir / doc["filename"]
        if target.exists() and sha256_of(target) == doc["sha256"]:
            print(f"ok      {target.name}")
        else:
            actual = fetch(doc["url"], target)
            if actual != doc["sha256"]:
                target.unlink()
                raise RuntimeError(
                    f"{doc['filename']}: sha256 mismatch (got {actual}). "
                    "The FIA may have replaced the file; update data/sources.json."
                )
            print(f"fetched {target.name}")
        paths.append(target)
    return paths
