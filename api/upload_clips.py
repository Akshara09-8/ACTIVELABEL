"""Upload demo clips into storage and attach them to a project's clips.

Each file's name (without extension) must equal a clip key, e.g. `15Wu4U2VPLw[1].mp4`.

Usage:
    python -m api.upload_clips --project 1 --dir path/to/clips
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from sqlalchemy import select

from api.db import make_engine, make_sessionmaker
from api.models import Clip
from api.storage import Storage, make_storage

MEDIA = {".mp4", ".webm", ".mov", ".jpg", ".jpeg", ".png", ".webp", ".gif"}


def storage_key(project_id: int, clip_key: str, suffix: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._\-\[\]]", "_", clip_key)
    return f"projects/{project_id}/{safe}{suffix.lower()}"


def upload(Sessions, storage: Storage, project_id: int, folder: Path) -> dict:
    files = {p.stem: p for p in sorted(folder.iterdir()) if p.suffix.lower() in MEDIA}
    done, unmatched = 0, []
    with Sessions() as s:
        clips = {
            c.clip_key: c
            for c in s.scalars(
                select(Clip).where(Clip.project_id == project_id, Clip.clip_key.in_(list(files)))
            )
        }
        for stem, path in files.items():
            clip = clips.get(stem)
            if clip is None:
                unmatched.append(path.name)
                continue
            key = storage_key(project_id, stem, path.suffix)
            storage.put(key, path)
            clip.storage_key = key
            done += 1
        s.commit()
    return {"uploaded": done, "unmatched": unmatched}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--project", type=int, required=True)
    p.add_argument("--dir", type=Path, required=True)
    args = p.parse_args(argv)
    res = upload(make_sessionmaker(make_engine()), make_storage(), args.project, args.dir)
    print(f"uploaded {res['uploaded']} clips")
    if res["unmatched"]:
        print(f"no matching clip for {len(res['unmatched'])} files, e.g. {res['unmatched'][:3]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
