import hashlib
import io
from pathlib import Path

import pytest

from app.services.storage import InvalidUpload, store_pdf


def test_stores_by_content_hash(tmp_path: Path) -> None:
    data = b"%PDF-1.7\n" + b"x" * 5000
    sha, path = store_pdf(io.BytesIO(data), tmp_path, max_bytes=10_000)

    assert sha == hashlib.sha256(data).hexdigest()
    assert path == tmp_path / f"{sha}.pdf"
    assert path.read_bytes() == data


@pytest.mark.parametrize(
    ("data", "message"),
    [(b"hello", "not a PDF"), (b"%PDF-" + b"x" * 20_000, "larger than")],
)
def test_rejects_bad_uploads_without_leaving_files(
    tmp_path: Path, data: bytes, message: str
) -> None:
    with pytest.raises(InvalidUpload, match=message):
        store_pdf(io.BytesIO(data), tmp_path, max_bytes=10_000)
    assert list(tmp_path.iterdir()) == []
