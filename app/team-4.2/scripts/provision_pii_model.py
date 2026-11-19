"""Explicit network step: download a pinned PII checkpoint, then seal local files.

Runtime only reads this directory; never point PII_MODEL_DIR at a Hub repo ID.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from rag.quality.pii_detection import sha256_file, verify_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("--revision", required=True, help="Full 40-character commit SHA")
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-f0-9]{40}", args.revision):
        parser.error("Use a pinned full commit SHA, not main/tag")
    if (args.out / "pii-manifest.json").exists():
        parser.error("Already sealed; use a new output directory for a different revision")
    from huggingface_hub import snapshot_download
    snapshot_download(args.repo, revision=args.revision, local_dir=args.out,
                      allow_patterns=["*.json", "*.safetensors", "README.md", "vocab.txt"],
                      max_workers=2)
    files = {p.relative_to(args.out).as_posix(): sha256_file(p) for p in args.out.rglob("*")
             if p.is_file() and ".cache" not in p.relative_to(args.out).parts}
    manifest = {"format": 1, "repo": args.repo, "revision": args.revision, "files": files}
    (args.out / "pii-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    verify_manifest(args.out)
    print(json.dumps({"repo": args.repo, "revision": args.revision,
                      "files": len(files), "directory": str(args.out.resolve())}))


if __name__ == "__main__":
    main()
