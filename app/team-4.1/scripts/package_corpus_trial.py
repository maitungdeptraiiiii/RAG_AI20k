"""Create a reproducible local handoff ZIP from verified corpus and eval files."""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from src.ingestion.ocr.trial_store import load_bundle
from src.retrieval.runfile import load_snapshot


def package(bundle: Path, snapshot: Path, output: Path):
    if output.exists():
        raise ValueError("Refusing to overwrite a handoff archive")
    loaded = load_bundle(bundle)
    evaluation = load_snapshot(snapshot)
    if {c.chunk_id: c for c in evaluation.chunks} != {c.chunk_id: c for c in loaded.chunks}:
        raise ValueError("Eval snapshot and corpus differ")
    files = {}
    for prefix, directory, names in [
        (
            "bundle",
            bundle,
            ["manifest.json", "documents.jsonl", "pages.jsonl", "chunks.jsonl", "provenance.jsonl"],
        ),
        ("retrieval", snapshot, ["snapshot.json", "chunks.jsonl"]),
    ]:
        for name in names:
            path = directory / name
            if path.is_symlink() or not path.is_file():
                raise ValueError("Handoff files must be regular local files")
            files[f"{prefix}/{name}"] = path.read_bytes()
    descriptor = {
        "schema_version": 1,
        "corpus_snapshot_id": loaded.manifest["snapshot_id"],
        "retrieval_snapshot_id": evaluation.snapshot_id,
        "documents": len(loaded.documents),
        "chunks": len(loaded.chunks),
        "production_ready": False,
        "facts_eligible": False,
        "artifacts_sha256": {
            name: hashlib.sha256(data).hexdigest() for name, data in files.items()
        },
    }
    files["handoff.json"] = (json.dumps(descriptor, ensure_ascii=False, indent=2) + "\n").encode()
    files["README.txt"] = (
        b"Corpus staging chua duyet production. Giai nen vao thu muc moi.\n"
        b"bundle/: dung scripts.ingest_ocr_trial --bundle ... --schema ocr_trial_<new>.\n"
        b"retrieval/: dung src.retrieval.runfile.load_snapshot de chay eval/ablation.\n"
        b"Doc provenance.jsonl theo chunk_id; facts_eligible=false, cho nguoi duyet.\n"
        b"Khong kem .env, credentials, PDF nguon, raw OCR hoac anh.\n"
        b"Can ban code da commit cua project de su dung cac lenh tren.\n"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as tmp:
            temporary = Path(tmp.name)
        with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
            for name, data in sorted(files.items()):
                info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, data)
        with ZipFile(temporary) as archive:
            if set(archive.namelist()) != set(files) or any(
                archive.read(n) != data for n, data in files.items()
            ):
                raise ValueError("Archive readback differs from pinned files")
        temporary.replace(output)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
    return descriptor | {
        "archive_sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "archive_bytes": output.stat().st_size,
        "archive_readback_verified": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(
        json.dumps(package(args.bundle, args.snapshot, args.output), ensure_ascii=False, indent=2)
    )


if __name__ == "__main__":
    main()
