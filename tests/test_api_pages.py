"""Phase 5 backend additions the pages rely on: skip, auto-round, stats, settings, export."""

import pytest
from fastapi.testclient import TestClient

from api.auth import AuthSettings
from api.main import create_app
from api.storage import LocalStorage
from tests.helpers import ADMIN, SECRET, A, B, make_app, seed_project


@pytest.fixture
def env(tmp_path):
    url = f"sqlite:///{(tmp_path / 'p.db').as_posix()}"
    app = make_app(url)
    pid, truth = seed_project(url, batch_size=4)
    with TestClient(app) as client:
        client.post(f"/projects/{pid}/rounds", headers=A)
        yield client, pid, truth


def take(client, pid, headers=B):
    return client.get(f"/projects/{pid}/queue", headers=headers).json()[0]


def test_skip_then_finishing_the_batch_starts_the_next_round(env):
    client, pid, truth = env
    first = take(client, pid)
    r = client.post(f"/projects/{pid}/queue/{first['queue_item_id']}/skip", headers=B)
    assert r.status_code == 200 and r.json()["next_round"] is None
    last = None
    for _ in range(3):
        it = take(client, pid)
        assert it["clip_id"] != first["clip_id"]
        last = client.post(
            f"/projects/{pid}/labels",
            json={"clip_id": it["clip_id"], "value": truth[it["clip_key"]]},
            headers=B,
        ).json()
    assert last["next_round"] == 2
    s = client.get(f"/projects/{pid}/stats", headers=B).json()
    assert s["round"] == 2 and s["batch_done"] == 0 and s["batch_open"] == 4


def test_cannot_skip_someone_elses_clip(env):
    client, pid, _ = env
    it = take(client, pid, A)
    r = client.post(f"/projects/{pid}/queue/{it['queue_item_id']}/skip", headers=B)
    assert r.status_code == 422


def test_stats_count_labels_per_class(env):
    client, pid, _ = env
    s = client.get(f"/projects/{pid}/stats", headers=B).json()
    assert sum(s["label_counts"].values()) == s["n_labelled"]
    assert set(s["label_counts"]) == {"very low", "low", "high", "very high"}
    n_pool = client.get(f"/projects/{pid}", headers=B).json()["n_pool"]
    assert s["batch_size"] == 4 and s["budget_target"] == round(0.05 * n_pool)


def test_auto_round_stops_at_the_budget(env):
    client, pid, truth = env
    client.patch(f"/projects/{pid}", json={"budget_pct": 0.1}, headers=A)  # already reached
    for _ in range(4):
        it = take(client, pid)
        last = client.post(
            f"/projects/{pid}/labels",
            json={"clip_id": it["clip_id"], "value": truth[it["clip_key"]]},
            headers=B,
        ).json()
    assert last["next_round"] is None
    assert client.get(f"/projects/{pid}/stats", headers=B).json()["budget_reached"] is True


def test_admin_updates_settings_annotator_cannot(env):
    client, pid, _ = env
    r = client.patch(f"/projects/{pid}", json={"strategy": "kmeans", "batch_size": 8}, headers=A)
    assert r.status_code == 200 and r.json()["strategy"] == "kmeans" and r.json()["batch_size"] == 8
    assert (
        client.patch(f"/projects/{pid}", json={"strategy": "magic"}, headers=A).status_code == 422
    )
    assert client.patch(f"/projects/{pid}", json={"batch_size": 8}, headers=B).status_code == 403


def test_export_labels_csv(env):
    client, pid, _ = env
    r = client.get(f"/projects/{pid}/labels.csv", headers=A)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    lines = r.text.strip().splitlines()
    assert lines[0] == "clip_key,value,label,flagged,labelled_by,labelled_at"
    assert len(lines) - 1 == client.get(f"/projects/{pid}/stats", headers=A).json()["n_labelled"]
    assert client.get(f"/projects/{pid}/labels.csv", headers=B).status_code == 403


def test_dev_login_only_when_switched_on(tmp_path):
    url = f"sqlite:///{(tmp_path / 'd.db').as_posix()}"
    auth = AuthSettings(jwt_secret=SECRET, admin_emails={ADMIN})
    st = LocalStorage(tmp_path / "clips", SECRET)
    with TestClient(create_app(url, auth=auth, storage=st, dev_login=False)) as c:
        assert c.post("/dev/login", json={"email": ADMIN}).status_code == 404
    with TestClient(create_app(url, auth=auth, storage=st, dev_login=True)) as c:
        tok = c.post("/dev/login", json={"email": ADMIN}).json()["access_token"]
        me = c.get("/me", headers={"Authorization": f"Bearer {tok}"}).json()
        assert me["role"] == "admin"


def test_cors_allows_the_dev_server(env):
    client, *_ = env
    r = client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
