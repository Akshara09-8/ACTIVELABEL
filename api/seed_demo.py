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
import json
from pathlib import Path

from sqlalchemy import select

from al_core.data import make_synthetic_pool, split_pool
from api import service
from api.db import database_url, make_engine, make_sessionmaker, upgrade

SENTIMENT = ["negative", "neutral", "positive"]


def seed(
    url: str,
    features: str | None = None,
    batch_size: int = 5,
    admin_email: str = "admin@example.com",
    demo_users: bool = True,
    prelabel_rounds: int = 0,
    truth_out: str | None = None,
) -> dict:
    """prelabel_rounds: label that many batches with the dataset's true labels (a simulated
    expert) so the demo starts with a learning curve. Synthetic data only.
    truth_out: write the synthetic pool's true labels (clip key -> class) to this JSON file."""
    upgrade(url)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        admin = service.get_or_create_user(s, admin_email, role="admin")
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
                budget_pct=15.0 if prelabel_rounds else 5.0,
            )
        if demo_users:
            service.add_member(s, demo.id, "annotator@example.com", role="annotator")
            service.add_member(s, demo.id, "guest@example.com", role="guest")
        service.run_round(s, demo.id)
        if prelabel_rounds and features is None:
            truth = dict(zip(pool.clip_ids.tolist(), pool.y.tolist(), strict=True))
            expert = service.get_or_create_user(s, "simulated-expert@activelabel.local", "admin")
            for _ in range(prelabel_rounds):
                latest = s.scalar(
                    select(service.Round)
                    .where(service.Round.project_id == demo.id)
                    .order_by(service.Round.number.desc())
                    .limit(1)
                )
                items = s.scalars(
                    select(service.QueueItem).where(service.QueueItem.round_id == latest.id)
                ).all()
                for it in items:
                    clip = s.get(service.Clip, it.clip_id)
                    service.add_label(s, demo.id, clip.id, expert, int(truth[clip.clip_key]))
                service.run_round(s, demo.id)
            if truth_out:
                Path(truth_out).write_text(json.dumps(truth))
        elif truth_out and features is None:
            Path(truth_out).write_text(
                json.dumps(dict(zip(pool.clip_ids.tolist(), pool.y.tolist(), strict=True)))
            )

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
    p.add_argument("--admin", default="admin@example.com", help="admin account email")
    p.add_argument("--prelabel-rounds", type=int, default=0, help="simulated-expert batches")
    p.add_argument("--truth-out", default=None, help="write true labels (synthetic) as JSON")
    p.add_argument("--no-demo-users", action="store_true", help="skip annotator@/guest@example.com")
    args = p.parse_args(argv)
    url = database_url()
    if args.fresh:
        if not url.startswith("sqlite:///"):
            raise SystemExit("--fresh only deletes SQLite files; refusing for other databases")
        db = Path(url.removeprefix("sqlite:///"))
        for f in [db, db.with_name(db.name + "-wal"), db.with_name(db.name + "-shm")]:
            f.unlink(missing_ok=True)
    ids = seed(
        url,
        args.features,
        args.batch_size,
        args.admin,
        not args.no_demo_users,
        args.prelabel_rounds,
        args.truth_out,
    )
    print(f"seeded {url}: projects {ids}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
