"""Phase 4 tests: sign-in, roles, project isolation and private clip playback."""

import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from api import service
from api.auth import mint_dev_token
from api.db import make_engine, make_sessionmaker, upgrade
from api.models import Clip, User
from api.storage import S3Storage
from api.upload_clips import upload
from tests.helpers import ADMIN, SECRET, A, B, bearer, make_app, seed_project

GUEST = bearer("guest@example.com")
OUTSIDER = bearer("outsider@example.com")


class Clock:
    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t


@pytest.fixture
def env(tmp_path):
    url = f"sqlite:///{(tmp_path / 'auth.db').as_posix()}"
    clock = Clock()
    app = make_app(url, media_root=tmp_path / "clips", clock=clock)
    pid, truth = seed_project(url)
    Sessions = make_sessionmaker(make_engine(url))
    with Sessions() as s:  # guest is a member of the project but only a guest
        service.add_member(s, pid, "guest@example.com")
        s.commit()
    with TestClient(app) as client:
        client.post(f"/projects/{pid}/rounds", headers=A)
        yield client, pid, truth, Sessions, clock, tmp_path


# --- major: roles ------------------------------------------------------------------------------
def test_annotator_cannot_call_admin_endpoints(env):
    client, pid, *_ = env
    calls = [
        ("post", "/projects", {"name": "x", "features_path": "x.csv"}),
        ("post", f"/projects/{pid}/rounds", None),
        ("post", f"/projects/{pid}/members", {"email": "x@example.com"}),
        ("patch", "/users/1", {"role": "admin"}),
        ("get", "/users", None),
    ]
    for method, path, body in calls:
        r = client.request(method, path, json=body, headers=B)
        assert r.status_code == 403, (method, path, r.text)
        assert "needs: admin" in r.json()["detail"]


def test_guest_cannot_write_labels(env):
    client, pid, *_ = env
    assert client.get("/me", headers=GUEST).json()["role"] == "guest"
    r = client.post(f"/projects/{pid}/labels", json={"clip_id": 1, "value": 0}, headers=GUEST)
    assert r.status_code == 403
    assert client.get(f"/projects/{pid}/queue", headers=GUEST).status_code == 403
    # but a guest can see the results of their project
    assert client.get(f"/projects/{pid}/metrics", headers=GUEST).status_code == 200


def test_missing_or_bad_tokens_are_401(env):
    client, pid, *_ = env
    assert client.get(f"/projects/{pid}").status_code == 401
    expired = bearer("annotator.b@example.com", ttl=-10)
    r = client.get(f"/projects/{pid}", headers=expired)
    assert r.status_code == 401 and "expired" in r.json()["detail"]
    forged = {"Authorization": f"Bearer {mint_dev_token(ADMIN, 'wrong-secret-' * 3)}"}
    assert client.get(f"/projects/{pid}", headers=forged).status_code == 401
    wrong_aud = {"Authorization": f"Bearer {mint_dev_token(ADMIN, SECRET, audience='anon')}"}
    assert client.get(f"/projects/{pid}", headers=wrong_aud).status_code == 401
    no_email = jwt.encode(
        {"sub": "x", "aud": "authenticated", "exp": int(time.time()) + 60}, SECRET, "HS256"
    )
    r = client.get("/me", headers={"Authorization": f"Bearer {no_email}"})
    assert r.status_code == 401


# --- major: one project's data is invisible to non-members ----------------------------------
def test_non_members_cannot_see_another_projects_labels(env):
    client, pid, _, Sessions, *_ = env
    # a second project that B is not part of
    with Sessions() as s:
        other = service.import_pool(
            s,
            "other",
            "synthetic",
            *_tiny_pools(),
            ["a", "b"],
            creator=s.scalar(select(User).where(User.email == ADMIN)),
        )
        s.commit()
    for path in [f"/projects/{other.id}", f"/projects/{other.id}/metrics"]:
        assert client.get(path, headers=B).status_code == 404
    assert client.get(f"/projects/{other.id}/queue", headers=B).status_code == 404
    r = client.post(f"/projects/{other.id}/labels", json={"clip_id": 1, "value": 0}, headers=B)
    assert r.status_code == 404
    assert [p["id"] for p in client.get("/projects", headers=B).json()] == [pid]
    assert {p["id"] for p in client.get("/projects", headers=A).json()} == {pid, other.id}
    assert client.get(f"/projects/{pid}", headers=OUTSIDER).status_code == 404


def _tiny_pools():
    from al_core.data import make_synthetic_pool, split_pool

    return split_pool(make_synthetic_pool(n=60, weights=(0.5, 0.5), seed=9), 0.3, seed=0)


# --- major: signed clip URLs expire -----------------------------------------------------------
def _upload_one(Sessions, client, pid, tmp_path, content=b"fake video bytes"):
    with Sessions() as s:
        clip = s.scalars(select(Clip).where(Clip.split == "pool").limit(1)).first()
    folder = tmp_path / "incoming"
    folder.mkdir(exist_ok=True)
    (folder / f"{clip.clip_key}.mp4").write_bytes(content)
    (folder / "not-a-clip.mp4").write_bytes(b"x")
    res = upload(Sessions, client.app.state.storage, pid, folder)
    assert res == {"uploaded": 1, "unmatched": ["not-a-clip.mp4"]}
    return clip


def test_clip_url_works_then_expires(env):
    client, pid, _, Sessions, clock, tmp_path = env
    clip = _upload_one(Sessions, client, pid, tmp_path)
    m = client.get(f"/projects/{pid}/clips/{clip.id}/media", headers=B).json()
    assert m["placeholder"] is False and m["url"].startswith("/media/projects/")
    assert m["expires_at"] - clock.t == pytest.approx(600, abs=2)  # 10 minutes

    r = client.get(m["url"])  # no sign-in needed: the URL itself is the permission
    assert r.status_code == 200 and r.content == b"fake video bytes"

    clock.t += 601
    r = client.get(m["url"])
    assert r.status_code == 403 and r.json()["detail"] == "link expired"


def test_tampered_clip_url_is_refused(env):
    client, pid, _, Sessions, _, tmp_path = env
    clip = _upload_one(Sessions, client, pid, tmp_path)
    url = client.get(f"/projects/{pid}/clips/{clip.id}/media", headers=B).json()["url"]
    later = url.replace("exp=", "exp=9")  # try to extend the expiry
    assert client.get(later).status_code == 403
    assert client.get(url.replace("sig=", "sig=0")).status_code == 403


def test_guest_cannot_get_clip_urls(env):
    client, pid, *_ = env
    assert client.get(f"/projects/{pid}/clips/1/media", headers=GUEST).status_code == 403


# --- minor: missing media is a placeholder, not a crash ----------------------------------------
def test_missing_clip_media_is_a_placeholder(env):
    client, pid, _, Sessions, _, tmp_path = env
    with Sessions() as s:
        bare = s.scalars(select(Clip).where(Clip.split == "pool").offset(5).limit(1)).first()
    m = client.get(f"/projects/{pid}/clips/{bare.id}/media", headers=B).json()
    assert m["placeholder"] is True and "no media" in m["reason"]

    clip = _upload_one(Sessions, client, pid, tmp_path)
    client.app.state.storage.path(f"projects/{pid}/{clip.clip_key}.mp4").unlink()
    r = client.get(f"/projects/{pid}/clips/{clip.id}/media", headers=B)
    assert r.status_code == 200
    assert r.json()["placeholder"] is True and "missing" in r.json()["reason"]


# --- exit: a second account can sign in and label ----------------------------------------------
def test_second_account_signs_in_and_labels(env):
    client, pid, truth, *_ = env
    second = bearer("second@example.com", sub="supabase-uuid-2")
    assert client.get("/me", headers=second).json()["role"] == "guest"  # new sign-ups: guest
    r = client.post(
        f"/projects/{pid}/members",
        json={"email": "second@example.com", "role": "annotator"},
        headers=A,
    )
    assert r.status_code == 201 and r.json()["role"] == "annotator"
    item = client.get(f"/projects/{pid}/queue", headers=second).json()[0]
    r = client.post(
        f"/projects/{pid}/labels",
        json={"clip_id": item["clip_id"], "value": truth[item["clip_key"]]},
        headers=second,
    )
    assert r.status_code == 201


def test_invited_email_links_to_first_sign_in(env):
    client, pid, _, Sessions, *_ = env
    client.post(
        f"/projects/{pid}/members",
        json={"email": "New@Example.com", "role": "annotator"},
        headers=A,
    )
    me = client.get("/me", headers=bearer("new@example.com", sub="uuid-new")).json()
    assert me["role"] == "annotator"
    with Sessions() as s:
        assert s.scalar(select(User.auth_id).where(User.email == "new@example.com")) == "uuid-new"
    # someone else signing in with the same email but another account is refused
    r = client.get("/me", headers=bearer("new@example.com", sub="uuid-intruder"))
    assert r.status_code == 403


def test_admin_changes_roles(env):
    client, *_ = env
    users = {u["email"]: u for u in client.get("/users", headers=A).json()}
    gid = users["guest@example.com"]["id"]
    r = client.patch(f"/users/{gid}", json={"role": "annotator"}, headers=A)
    assert r.json()["role"] == "annotator"
    assert client.patch(f"/users/{gid}", json={"role": "boss"}, headers=A).status_code == 422


# --- storage: S3 / Cloudflare R2 presigned URLs (offline) ---------------------------------------
def test_s3_presigned_url_carries_a_10_minute_expiry():
    st = S3Storage(
        "clips",
        ttl=600,
        endpoint_url="https://account-id.r2.cloudflarestorage.com",
        aws_access_key_id="AKIAEXAMPLE",
        aws_secret_access_key="example-secret",  # pragma: allowlist secret
    )
    url, exp = st.signed_url("projects/1/abc.mp4")
    assert "X-Amz-Expires=600" in url and "X-Amz-Signature=" in url
    assert url.startswith("https://account-id.r2.cloudflarestorage.com/clips/projects/1/abc.mp4")
    assert exp == pytest.approx(time.time() + 600, abs=2)
    with pytest.raises(ValueError):
        st.signed_url("../secrets")


# --- Postgres row-level security (runs when TEST_DATABASE_URL points at a Postgres) -----------
PG = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not PG, reason="set TEST_DATABASE_URL to a throwaway Postgres to run")
def test_postgres_rls_hides_other_projects_labels():
    engine = make_engine(PG)
    with engine.begin() as c:  # start from an empty schema
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    upgrade(PG)
    pid1, _ = seed_project(PG, n=200, name="p1")
    pid2, _ = seed_project(PG, n=200, name="p2")
    Sessions = make_sessionmaker(engine)
    with Sessions() as s:
        outsider = service.get_or_create_user(s, "outsider@example.com", role="annotator")
        service.add_member(s, pid1, "outsider@example.com")
        s.commit()
        uid = outsider.id

    def visible(sql):
        with engine.begin() as c:
            c.execute(text("SET LOCAL ROLE activelabel_api"))
            c.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(uid)})
            return c.execute(text(sql)).scalar()

    projects_seen = visible(
        "SELECT array_agg(DISTINCT c.project_id) FROM labels l JOIN clips c ON c.id = l.clip_id"
    )
    assert projects_seen == [pid1]
    assert visible(f"SELECT count(*) FROM clips WHERE project_id = {pid2}") == 0
    assert visible("SELECT count(*) FROM projects") == 1
    with engine.begin() as c:  # without a user id, nothing is visible
        c.execute(text("SET LOCAL ROLE activelabel_api"))
        assert c.execute(text("SELECT count(*) FROM labels")).scalar() == 0


@pytest.mark.skipif(not PG, reason="set TEST_DATABASE_URL to a throwaway Postgres to run")
def test_postgres_full_loop_with_rls_switched_on():
    """The whole HTTP loop on Postgres, where every request runs under row-level security."""
    engine = make_engine(PG)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    engine.dispose()
    app = make_app(PG)
    pid, truth = seed_project(PG, n=600, batch_size=5)  # budget ~22, room for a round
    with TestClient(app) as client:
        assert client.post(f"/projects/{pid}/rounds", headers=A).status_code == 201
        items = client.get(f"/projects/{pid}/queue", params={"n": 5}, headers=B).json()
        assert len(items) == 5
        for it in items:
            r = client.post(
                f"/projects/{pid}/labels",
                json={"clip_id": it["clip_id"], "value": truth[it["clip_key"]]},
                headers=B,
            )
            assert r.status_code == 201, r.text
        # the annotator's last label finishes the batch and retrains under row-level security
        assert r.json()["next_round"] == 2
        r3 = client.post(f"/projects/{pid}/rounds", headers=A).json()  # admin can still force one
        assert r3["round"] == 3
        assert len(client.get(f"/projects/{pid}/metrics", headers=B).json()) == 3
        assert client.get("/health/db").json()["database"] == "ok"
        # an outsider sees nothing, and the database agrees
        assert client.get("/projects", headers=OUTSIDER).json() == []
        assert client.get(f"/projects/{pid}/metrics", headers=OUTSIDER).status_code == 404
    app.state.engine.dispose()
