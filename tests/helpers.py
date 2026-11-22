"""Shared test setup: signed tokens, an app wired to temp storage, a seeded project."""

from pathlib import Path

from al_core.data import make_synthetic_pool, split_pool
from api import service
from api.auth import AuthSettings, mint_dev_token
from api.db import make_engine, make_sessionmaker, upgrade
from api.main import create_app
from api.storage import LocalStorage

SECRET = "test-secret-not-for-production-0123456789"  # pragma: allowlist secret
ADMIN = "admin@example.com"
NAMES = ["very low", "low", "high", "very high"]


def bearer(email: str, **kw) -> dict:
    return {"Authorization": f"Bearer {mint_dev_token(email, SECRET, **kw)}"}


A = bearer(ADMIN)  # admin
B = bearer("annotator.b@example.com")  # annotator, member of the seeded project


def make_app(url: str, media_root: Path | None = None, clock=None):
    if media_root is None:
        if url.startswith("sqlite"):
            media_root = Path(url.split("///", 1)[1]).parent / "clips"
        else:
            import tempfile

            media_root = Path(tempfile.mkdtemp()) / "clips"
    storage = LocalStorage(media_root, SECRET)
    if clock is not None:
        storage.clock = clock
    auth = AuthSettings(jwt_secret=SECRET, admin_emails={ADMIN})
    return create_app(url, auth=auth, storage=storage)


def seed_project(url, n=600, batch_size=10, strategy="least_confidence", name="demo"):
    """Import a small synthetic project; B joins as annotator. Returns (id, clip_key -> label)."""
    upgrade(url)
    pool, test = split_pool(make_synthetic_pool(n=n, seed=1), 0.25, seed=0)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        p = service.import_pool(
            s, name, "synthetic", pool, test, NAMES, strategy=strategy, batch_size=batch_size
        )
        service.add_member(s, p.id, "annotator.b@example.com", role="annotator")
        s.commit()
        return p.id, dict(zip(pool.clip_ids.tolist(), pool.y.tolist(), strict=True))
