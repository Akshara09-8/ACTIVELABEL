"""Seed a fresh demo database and serve the API, in one process.

Used by the browser tests. One process (rather than "seed && uvicorn" through a shell) lets the
test runner stop the server cleanly on every OS; on Windows the shell form left the server running.

Usage:
    DATABASE_URL=sqlite:///data/e2e.db AUTH_DEV_LOGIN=1 python -m api.serve_demo --port 8020
"""

from __future__ import annotations

import argparse

import uvicorn

from api import seed_demo


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    args = p.parse_args(argv)
    seed_demo.main(["--fresh"])
    uvicorn.run("api.main:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
