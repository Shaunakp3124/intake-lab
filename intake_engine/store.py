"""Local content-addressed storage for sources and their page representations.

Layout under ``root``::

    blobs/sha256/<2 hex>/<64 hex>   original source bytes and representation bytes
    sources/<sha256 of source_id>.json   one SourceDocument per source ID

Blobs are keyed by the SHA-256 of their content and verified on every read.
A stored SourceDocument is immutable: saving the same document again is a
no-op, saving a different one under the same source ID is an error.

Source IDs are hashed into file names so that IDs differing only in case stay
distinct on a case-insensitive filesystem and no ID can name a path.
"""

import hashlib
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from intake_engine.schema import SourceDocument

StoreErrorCode = Literal["not_found", "corrupt", "conflict", "missing_blob"]

_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_REF_PREFIX = "sha256:"


class StoreError(Exception):
    def __init__(self, code: StoreErrorCode, message: str):
        super().__init__(message)
        self.code = code


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def blob_ref(sha256: str) -> str:
    """The opaque handle used as ``SourceDocument.original_ref``."""
    return f"{_REF_PREFIX}{sha256}"


class LocalStore:
    """Implements ``intake_engine.extract.RepresentationStore``."""

    def __init__(self, root: Path):
        self.root = Path(root)

    # ----------------------------------------------------------------- blobs

    def put_bytes(self, data: bytes) -> str:
        """Store bytes and return their SHA-256. Repairs a damaged copy."""
        digest = sha256_hex(data)
        path = self._blob_path(digest)
        try:
            if sha256_hex(path.read_bytes()) == digest:
                return digest
        except FileNotFoundError:
            pass
        temp = self._write_temp(path.parent, data)
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return digest

    def get_bytes(self, sha256: str) -> bytes:
        digest = sha256.removeprefix(_REF_PREFIX)
        if not _SHA256_RE.fullmatch(digest):
            raise StoreError("not_found", "not a SHA-256 content reference")
        try:
            data = self._blob_path(digest).read_bytes()
        except FileNotFoundError:
            raise StoreError("missing_blob", f"no stored content for {digest}") from None
        if sha256_hex(data) != digest:
            raise StoreError("corrupt", f"stored content does not match its hash {digest}")
        return data

    # ----------------------------------------------------------------- sources

    def put_source(self, source: SourceDocument, blobs: Iterable[bytes] = ()) -> None:
        """Save ``blobs`` and then the document that refers to them.

        Every hash the document names must be stored by the time it is written.
        """
        for data in blobs:
            self.put_bytes(data)
        wanted = [source.content_sha256]
        for rep in source.representations:
            if rep.content_sha256 is None:
                raise StoreError("missing_blob", f"{rep.representation_id} has no content hash")
            wanted.append(rep.content_sha256)
        for digest in wanted:
            if not self._blob_path(digest).is_file():
                raise StoreError("missing_blob", f"document refers to unstored content {digest}")

        path = self._source_path(source.source_id)
        payload = (source.model_dump_json(indent=2) + "\n").encode("utf-8")
        temp = self._write_temp(path.parent, payload)
        try:
            try:
                # A hard link fails if the target exists, so two writers cannot overwrite.
                os.link(temp, path)
            except FileExistsError:
                if self.get_source(source.source_id) != source:
                    raise StoreError(
                        "conflict",
                        f"source_id {source.source_id} already holds a different document",
                    ) from None
        finally:
            temp.unlink(missing_ok=True)

    def get_source(self, source_id: str) -> SourceDocument:
        try:
            payload = self._source_path(source_id).read_bytes()
        except FileNotFoundError:
            raise StoreError("not_found", f"unknown source_id {source_id}") from None
        try:
            source = SourceDocument.model_validate_json(payload)
        except ValidationError:
            raise StoreError("corrupt", f"stored document for {source_id} is invalid") from None
        if source.source_id != source_id:
            raise StoreError("corrupt", f"stored document for {source_id} names another source")
        return source

    def read(self, source_id: str, representation_id: str) -> bytes:
        source = self.get_source(source_id)
        for rep in source.representations:
            if rep.representation_id == representation_id:
                if rep.content_sha256 is None:
                    raise StoreError("missing_blob", f"{representation_id} has no content hash")
                return self.get_bytes(rep.content_sha256)
        raise StoreError("not_found", f"{source_id} has no representation {representation_id}")

    # ----------------------------------------------------------------- paths

    def _blob_path(self, digest: str) -> Path:
        return self.root / "blobs" / "sha256" / digest[:2] / digest

    def _source_path(self, source_id: str) -> Path:
        return self.root / "sources" / f"{sha256_hex(source_id.encode('utf-8'))}.json"

    def _write_temp(self, directory: Path, data: bytes) -> Path:
        """Write ``data`` to a new owner-only file in ``directory``."""
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle, name = tempfile.mkstemp(dir=directory, prefix=".tmp-")
        temp = Path(name)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
        return temp
