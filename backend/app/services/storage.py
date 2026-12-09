"""Content-addressed storage for uploaded PDFs: the file name is its SHA-256."""

import hashlib
import os
import tempfile
from pathlib import Path
from typing import BinaryIO

PDF_MAGIC = b"%PDF-"
CHUNK_SIZE = 1024 * 1024


class InvalidUpload(ValueError):
    """An upload that is not a PDF or is too large."""

    pass


def store_pdf(source: BinaryIO, storage_dir: Path, max_bytes: int) -> tuple[str, Path]:
    """Copy an upload to storage, checking it is a PDF under the size limit.

    Returns (sha256, path). Writing goes through a temporary file renamed into place,
    so a failed or oversized upload never leaves a partial file behind.
    """
    storage_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    size = 0
    fd, tmp_name = tempfile.mkstemp(dir=storage_dir, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as tmp:
            first = source.read(CHUNK_SIZE)
            if not first.startswith(PDF_MAGIC):
                raise InvalidUpload("The file is not a PDF.")
            chunk = first
            while chunk:
                size += len(chunk)
                if size > max_bytes:
                    raise InvalidUpload(f"The file is larger than {max_bytes // 1_000_000} MB.")
                digest.update(chunk)
                tmp.write(chunk)
                chunk = source.read(CHUNK_SIZE)
        sha = digest.hexdigest()
        target = storage_dir / f"{sha}.pdf"
        os.replace(tmp_name, target)
        return sha, target
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
