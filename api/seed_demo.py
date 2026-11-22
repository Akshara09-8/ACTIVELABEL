"""Seed a demo database: users, a ready project and an empty one.

Usage:
    python -m api.seed_demo --fresh                       # synthetic data, uses DATABASE_URL
    python -m api.seed_demo --fresh --features data/mosei_facial_text_features.parquet

Users (sign in with the dev sign-in when AUTH_DEV_LOGIN=1):
    admin@example.com      admin (also add it to ADMIN_EMAILS)
    annotator@example.com  annotator in the demo project
    guest@example.com      guest in the demo project
"""

from __future__ import annotations

import argparse
from pathlib import Path

from al_core.data import make_synthetic_pool, split_pool
from api import service
from api.db import database_url, make_engine, make_sessionmaker, upgrade

SENTIMENT = ["negative", "neutral", "positive"]


def seed(url: str, features: str | None = None, batch_size: int = 5) -> dict:
    upgrade(url)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        admin = service.get_or_create_user(s, "admin@example.com", role="admin")
        if features:
            demo = service.import_features_file(
                s,
                features,
                "MOSEI sentiment pilot",
                label_set=SENTIMENT,
                max_pool=3000,
                batch_size=batch_size,
                creator=admin,
            )
        else:
            pool, test = split_pool(
                make_synthetic_pool(n=900, weights=(0.3, 0.25, 0.45), separation=0.6, seed=3),
                0.25,
                seed=0,
            )
            demo = service.import_pool(
                s,
                "Sentiment demo",
                "synthetic",
                pool,
                test,
                SENTIMENT,
                batch_size=batch_size,
                creator=admin,
            )
        service.add_member(s, demo.id, "annotator@example.com", role="annotator")
        service.add_member(s, demo.id, "guest@example.com", role="guest")
        service.run_round(s, demo.id)

        pool, test = split_pool(make_synthetic_pool(n=300, weights=(0.4, 0.3, 0.3), seed=4), 0.25)
        fresh = service.import_pool(
            s,
            "Fresh project",
            "synthetic",
            pool,
            test,
            SENTIMENT,
            batch_size=batch_size,
            creator=admin,
        )
        s.commit()
        return {"demo": demo.id, "fresh": fresh.id}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Seed a demo database")
    p.add_argument("--fresh", action="store_true", help="delete the SQLite file first")
    p.add_argument("--features", default=None)
    p.add_argument("--batch-size", type=int, default=5)
    args = p.parse_args(argv)
    url = database_url()
    if args.fresh:
        if not url.startswith("sqlite:///"):
            raise SystemExit("--fresh only deletes SQLite files; refusing for other databases")
        db = Path(url.removeprefix("sqlite:///"))
        for f in [db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")]:
            f.unlink(missing_ok=True)
    ids = seed(url, args.features, args.batch_size)
    print(f"seeded {url}: projects {ids}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
