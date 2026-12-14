"""Select the published index for a repository, including pre-generation indexes."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from threading import RLock
from uuid import uuid4

from app.config import settings
from app.ingest.loader import repo_key

# The API runs one worker against its local Chroma volume.
publication_lock = RLock()


def _pointer(repository):
    digest = sha256(repository.encode()).hexdigest()
    return Path(settings.chroma_persist_dir) / ".index-pointers" / digest


def active_index(repository):
    try:
        return _pointer(repository).read_text(encoding="utf-8")
    except FileNotFoundError:
        return repository


@contextmanager
def repository_scope(url):
    with publication_lock:
        yield {"repository": active_index(repo_key(url))}


def publish_index(repository, index):
    pointer = _pointer(repository)
    pointer.parent.mkdir(parents=True, exist_ok=True)
    temporary = pointer.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temporary.write_text(index, encoding="utf-8")
        temporary.replace(pointer)
    finally:
        temporary.unlink(missing_ok=True)
