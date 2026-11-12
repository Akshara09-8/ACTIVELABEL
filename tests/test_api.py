"""Phase 3 tests: the active-learning loop driven through HTTP, on a temporary SQLite file."""

import threading
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select

from al_core.data import make_synthetic_pool, split_pool
from api import service
from api.db import database_url, make_engine, make_sessionmaker, upgrade
from api.main import create_app
from api.models import Label, QueueItem

A = {"X-User-Email": "annotator.a@example.com"}
B = {"X-User-Email": "annotator.b@example.com"}
NAMES = ["very low", "low", "high", "very high"]


@pytest.fixture
def url(tmp_path):
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


def seed_project(url, n=600, batch_size=10, strategy="least_confidence"):
    """Import a small synthetic project; returns (project id, clip_key -> true label)."""
    upgrade(url)
    pool, test = split_pool(make_synthetic_pool(n=n, seed=1), 0.25, seed=0)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        p = service.import_pool(
            s, "demo", "synthetic", pool, test, NAMES, strategy=strategy, batch_size=batch_size
        )
        s.commit()
        return p.id, dict(zip(pool.clip_ids.tolist(), pool.y.tolist(), strict=True))


@pytest.fixture
def app_and_project(url):
    app = create_app(url)
    pid, truth = seed_project(url)
    with TestClient(app) as client:
        yield client, pid, truth, url


def label_queue(client, pid, truth, headers, n=50):
    items = client.get(f"/projects/{pid}/queue", params={"n": n}, headers=headers).json()
    for it in items:
        r = client.post(
            f"/projects/{pid}/labels",
            json={"clip_id": it["clip_id"], "value": truth[it["clip_key"]]},
            headers=headers,
        )
        assert r.status_code == 201, r.text
    return items


# --- major: the full loop over HTTP ----------------------------------------------------------
def test_seed_retrain_queue_label_retrain(app_and_project):
    client, pid, truth, _ = app_and_project
    start = client.get(f"/projects/{pid}").json()
    assert start["n_labelled"] >= 4  # seed set, at least one per class

    r1 = client.post(f"/projects/{pid}/rounds", headers=A)
    assert r1.status_code == 201, r1.text
    assert r1.json()["queued"] == 10

    items = label_queue(client, pid, truth, A, n=10)
    assert len(items) == 10
    assert all(it["round"] == 1 and it["score"] is not None for it in items)

    r2 = client.post(f"/projects/{pid}/rounds", headers=A).json()
    assert r2["round"] == 2
    assert r2["n_labelled"] == start["n_labelled"] + 10

    m = client.get(f"/projects/{pid}/metrics").json()
    assert [row["round"] for row in m] == [1, 2]
    assert 0 <= m[1]["macro_f1"] <= 1

    new = client.get(f"/projects/{pid}/queue", headers=A).json()
    assert new and new[0]["round"] == 2  # a new queue from the new round


def test_labels_persist_across_restart(url):
    pid, truth = seed_project(url)
    app = create_app(url)
    with TestClient(app) as client:
        client.post(f"/projects/{pid}/rounds", headers=A)
        labelled = {it["clip_id"] for it in label_queue(client, pid, truth, A, n=5)}
        before = client.get(f"/projects/{pid}").json()["n_labelled"]
    app.state.engine.dispose()  # "server stops"

    app2 = create_app(url)  # "server starts again" on the same database file
    with TestClient(app2) as client:
        after = client.get(f"/projects/{pid}").json()["n_labelled"]
    assert after == before
    with make_sessionmaker(make_engine(url))() as s:
        stored = set(s.scalars(select(Label.clip_id)))
    assert labelled <= stored


def test_labelled_clip_never_reappears(app_and_project):
    client, pid, truth, url = app_and_project
    seen_labelled: set[int] = set()
    with make_sessionmaker(make_engine(url))() as s:
        seen_labelled |= set(service.latest_labels(s, pid))
    for _ in range(4):
        client.post(f"/projects/{pid}/rounds", headers=A)
        items = client.get(f"/projects/{pid}/queue", params={"n": 10}, headers=A).json()
        assert not {it["clip_id"] for it in items} & seen_labelled
        for it in items:
            client.post(
                f"/projects/{pid}/labels",
                json={"clip_id": it["clip_id"], "value": truth[it["clip_key"]]},
                headers=A,
            )
            seen_labelled.add(it["clip_id"])


def test_clip_labelled_outside_the_queue_is_not_handed_out(app_and_project):
    client, pid, truth, url = app_and_project
    client.post(f"/projects/{pid}/rounds", headers=A)
    with make_sessionmaker(make_engine(url))() as s:
        first = s.scalars(select(QueueItem).order_by(QueueItem.rank)).first()
        clip_id = first.clip_id
    client.post(f"/projects/{pid}/labels", json={"clip_id": clip_id, "value": 0}, headers=B)
    items = client.get(f"/projects/{pid}/queue", params={"n": 10}, headers=A).json()
    assert clip_id not in {it["clip_id"] for it in items}


def test_two_annotators_never_get_the_same_clip_over_http(app_and_project):
    client, pid, _, _ = app_and_project
    client.post(f"/projects/{pid}/rounds", headers=A)
    a = {it["clip_id"] for it in client.get(f"/projects/{pid}/queue?n=5", headers=A).json()}
    b = {it["clip_id"] for it in client.get(f"/projects/{pid}/queue?n=5", headers=B).json()}
    assert len(a) == 5 and len(b) == 5 and not a & b
    # asking again returns your own clips, not new ones
    again = {it["clip_id"] for it in client.get(f"/projects/{pid}/queue?n=5", headers=A).json()}
    assert again == a


def test_concurrent_claims_are_disjoint(url):
    create_app(url)
    pid, _ = seed_project(url, n=800, batch_size=40)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        service.run_round(s, pid)
        s.commit()

    results: dict[str, list[int]] = {}
    barrier = threading.Barrier(8)

    def worker(i):
        with Sessions() as s:
            user = service.get_or_create_user(s, f"user{i}@example.com")
            s.commit()
            barrier.wait()  # everyone asks at the same moment
            results[user.email] = [it.clip_id for it in service.claim(s, pid, user, n=5)]

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    claimed = [c for clips in results.values() for c in clips]
    assert len(claimed) == 40
    assert len(set(claimed)) == 40  # no clip handed to two annotators


# --- minor -------------------------------------------------------------------------------------
@pytest.mark.parametrize("value", [-1, 4, 99])
def test_out_of_range_label_is_422_with_clear_message(app_and_project, value):
    client, pid, _, _ = app_and_project
    client.post(f"/projects/{pid}/rounds", headers=A)
    clip = client.get(f"/projects/{pid}/queue", headers=A).json()[0]["clip_id"]
    r = client.post(f"/projects/{pid}/labels", json={"clip_id": clip, "value": value}, headers=A)
    assert r.status_code == 422
    assert "0 = very low" in r.json()["detail"] and "3 = very high" in r.json()["detail"]


def test_malformed_label_and_missing_user(app_and_project):
    client, pid, _, _ = app_and_project
    r = client.post(f"/projects/{pid}/labels", json={"clip_id": 1, "value": "high"}, headers=A)
    assert r.status_code == 422
    r = client.post(f"/projects/{pid}/labels", json={"clip_id": 1, "value": 0})
    assert r.status_code == 401
    assert client.get("/projects/999/metrics").status_code == 404


def test_test_clips_cannot_be_labelled(app_and_project):
    client, pid, _, url = app_and_project
    with make_sessionmaker(make_engine(url))() as s:
        test_clip = s.scalar(select(service.Clip.id).where(service.Clip.split == "test").limit(1))
    r = client.post(f"/projects/{pid}/labels", json={"clip_id": test_clip, "value": 0}, headers=A)
    assert r.status_code == 422 and "test clips" in r.json()["detail"]


def test_openapi_docs_load(app_and_project):
    client, *_ = app_and_project
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["queue", "labels", "rounds", "metrics"]:
        assert f"/projects/{{project_id}}/{p}" in paths


def test_retrain_on_1000_labelled_vectors_is_fast(url):
    create_app(url)
    rng = np.random.default_rng(0)
    from al_core.data import Pool

    n, d = 1500, 335  # facial + text feature size
    y = rng.integers(0, 3, n)
    X = rng.normal(size=(n, d)) + y[:, None] * 0.2
    pool = Pool(np.array([f"c{i}" for i in range(1200)]), X[:1200], y[:1200])
    test = Pool(np.array([f"t{i}" for i in range(300)]), X[1200:], y[1200:])
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:
        p = service.import_pool(s, "speed", "random", pool, test, ["neg", "neu", "pos"])
        seeder = service.get_or_create_user(s, "bulk@example.com")
        have = set(service.latest_labels(s, p.id))
        clips = s.scalars(select(service.Clip).where(service.Clip.split == "pool")).all()
        s.add_all(
            Label(clip_id=c.id, user_id=seeder.id, value=int(y[i]))
            for i, c in enumerate(clips[:1000])
            if c.id not in have
        )
        s.commit()
        t0 = time.perf_counter()
        rnd, _ = service.run_round(s, p.id)
        secs = time.perf_counter() - t0
    assert rnd.n_labelled >= 1000
    assert secs < 5, f"retrain took {secs:.2f} s"


def test_migration_creates_every_table(url):
    create_app(url)
    tables = set(inspect(make_engine(url)).get_table_names())
    expected = {"users", "projects", "clips", "labels", "rounds", "metrics", "queue_items"}
    assert expected <= tables and "alembic_version" in tables


def test_postgres_urls_use_psycopg_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@host:5432/db")
    assert database_url() == "postgresql+psycopg://u:p@host:5432/db"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/db")
    assert database_url().startswith("postgresql+psycopg://")
