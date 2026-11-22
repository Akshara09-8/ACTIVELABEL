"""The active-learning loop on top of the database: import, retrain + requery, claim, label.

Everything here takes a SQLAlchemy Session, so the HTTP layer stays thin and tests can call it
directly. Model code is shared with the offline experiment through al_core.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from al_core.data import Pool, load_features
from al_core.model import evaluate, make_model
from al_core.strategies import STRATEGIES, Context
from api.models import Clip, Label, Metric, Project, ProjectMember, QueueItem, Round, User, now

__all__ = ["func", "QueueItem", "Round", "Clip"]

SEED_EMAIL = "seed-set@activelabel.local"


class NotFound(LookupError):
    pass


class Invalid(ValueError):
    pass


class Forbidden(PermissionError):
    pass


ROLES = ("admin", "annotator", "guest")


# --- users, roles, membership -------------------------------------------------------------------
def get_or_create_user(s: Session, email: str, role: str = "guest") -> User:
    email = email.strip().lower()
    user = s.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, role=role)
        s.add(user)
        s.flush()
    return user


def sign_in(s: Session, sub: str, email: str, admin_emails: set[str] = frozenset()) -> User:
    """Map a verified token to a user row: by sign-in id, else by email (an admin may have
    invited them before they signed in), else a new guest. ADMIN_EMAILS become admin."""
    user = s.scalar(select(User).where(User.auth_id == sub))
    if user is None:
        user = get_or_create_user(s, email)
        if user.auth_id is None:
            user.auth_id = sub
        elif user.auth_id != sub:
            raise Forbidden("this email is linked to a different sign-in")
    if email in admin_emails and user.role != "admin":
        user.role = "admin"
    s.flush()
    return user


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise Forbidden(f"{user.role}s cannot do this; it needs: {' or '.join(roles)}")


def can_access(s: Session, user: User, project_id: int) -> bool:
    if user.role == "admin":
        return True
    return (
        s.scalar(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == user.id
            )
        )
        is not None
    )


def get_project(s: Session, project_id: int, user: User | None = None) -> Project:
    """The project, if it exists and (when a user is given) they may see it. A project they
    may not see looks the same as one that does not exist."""
    project = s.get(Project, project_id)
    if project is None or (user is not None and not can_access(s, user, project_id)):
        raise NotFound(f"project {project_id} not found")
    return project


def visible_projects(s: Session, user: User) -> list[Project]:
    q = select(Project).order_by(Project.id)
    if user.role != "admin":
        q = q.join(ProjectMember, ProjectMember.project_id == Project.id).where(
            ProjectMember.user_id == user.id
        )
    return list(s.scalars(q))


def add_member(s: Session, project_id: int, email: str, role: str | None = None) -> User:
    """Give someone access to a project (they may not have signed in yet)."""
    get_project(s, project_id)
    user = get_or_create_user(s, email)
    if role is not None:
        set_role(s, user, role)
    exists = s.scalar(
        select(ProjectMember.id).where(
            ProjectMember.project_id == project_id, ProjectMember.user_id == user.id
        )
    )
    if exists is None:
        s.add(ProjectMember(project_id=project_id, user_id=user.id))
    s.flush()
    return user


def set_role(s: Session, user: User, role: str) -> User:
    if role not in ROLES:
        raise Invalid(f"role must be one of: {', '.join(ROLES)}")
    user.role = role
    s.flush()
    return user


# --- import -----------------------------------------------------------------------------------
def import_pool(
    s: Session,
    name: str,
    dataset: str,
    pool: Pool,
    test: Pool,
    label_set: list[str],
    strategy: str = "least_confidence",
    batch_size: int = 20,
    budget_pct: float = 5.0,
    seed_frac: float = 0.01,
    seed: int = 0,
    creator: User | None = None,
) -> Project:
    """Create a project from pool and test clips.

    The seed set (seed_frac of the pool, at least one clip per class where possible) is stored
    as labels from the seed-set user, using the dataset's own labels. Pool clips' other labels
    are never stored: the API only learns them from annotators. Test clips keep their gold label
    for scoring.
    """
    if strategy not in STRATEGIES:
        raise Invalid(f"unknown strategy '{strategy}'; choose from {sorted(STRATEGIES)}")
    project = Project(
        name=name,
        dataset=dataset,
        strategy=strategy,
        batch_size=batch_size,
        budget_pct=budget_pct,
        label_set=list(label_set),
        seed=seed,
    )
    s.add(project)
    s.flush()
    if creator is not None:
        s.add(ProjectMember(project_id=project.id, user_id=creator.id))

    def rows(p: Pool, split: str, gold: bool):
        for cid, x, y in zip(p.clip_ids, p.X.astype(np.float32), p.y, strict=True):
            yield {
                "project_id": project.id,
                "clip_key": str(cid),
                "split": split,
                "features": x.tobytes(),
                "gold_label": int(y) if gold else None,
            }

    s.execute(Clip.__table__.insert(), list(rows(pool, "pool", False)))
    s.execute(Clip.__table__.insert(), list(rows(test, "test", True)))

    rng = np.random.default_rng(seed)
    n_seed = max(len(label_set), round(seed_frac * len(pool)))
    seed_idx = set(rng.choice(len(pool), size=min(n_seed, len(pool)), replace=False).tolist())
    for c in np.unique(pool.y):  # make sure the first model has seen every class
        if not any(pool.y[i] == c for i in seed_idx):
            seed_idx.add(int(rng.choice(np.flatnonzero(pool.y == c))))
    ids = dict(
        s.execute(
            select(Clip.clip_key, Clip.id).where(
                Clip.project_id == project.id, Clip.split == "pool"
            )
        ).all()
    )
    seeder = get_or_create_user(s, SEED_EMAIL, role="admin")
    s.add_all(
        Label(clip_id=ids[str(pool.clip_ids[i])], user_id=seeder.id, value=int(pool.y[i]))
        for i in sorted(seed_idx)
    )
    s.flush()
    return project


def import_features_file(
    s: Session,
    path: str,
    name: str,
    label_set: list[str] | None = None,
    max_pool: int | None = None,
    **kwargs,
) -> Project:
    """Import a features table (see data/README.md). Clips with split == 'test' become the test
    set; the rest form the pool. max_pool caps the pool for a small demo."""
    data, split = load_features(path)
    if split is None:
        from al_core.data import split_pool

        pool, test = split_pool(data, 0.2, seed=kwargs.get("seed", 0))
    else:
        is_test = (split == "test").to_numpy()
        pool, test = data.subset(~is_test), data.subset(is_test)
    if max_pool and len(pool) > max_pool:
        rng = np.random.default_rng(kwargs.get("seed", 0))
        pool = pool.subset(np.sort(rng.choice(len(pool), max_pool, replace=False)))
    if label_set is None:
        label_set = [str(c) for c in np.unique(np.concatenate([pool.y, test.y]))]
    return import_pool(s, name, str(path), pool, test, label_set, **kwargs)


# --- loading the project's state --------------------------------------------------------------
@dataclass
class State:
    clip_ids: np.ndarray  # database ids, pool clips
    X: np.ndarray
    labels: dict[int, int]  # clip id -> latest label value
    test_X: np.ndarray
    test_y: np.ndarray


def _vectors(rows) -> np.ndarray:
    return np.vstack([np.frombuffer(f, dtype=np.float32) for f in rows]).astype(np.float64)


def latest_labels(s: Session, project_id: int) -> dict[int, int]:
    """Latest label per pool clip (by label id, which only grows)."""
    latest = (
        select(Label.clip_id, func.max(Label.id).label("lid"))
        .join(Clip, Clip.id == Label.clip_id)
        .where(Clip.project_id == project_id)
        .group_by(Label.clip_id)
        .subquery()
    )
    q = select(Label.clip_id, Label.value).join(latest, Label.id == latest.c.lid)
    return dict(s.execute(q).all())


def load_state(s: Session, project_id: int) -> State:
    pool_rows = s.execute(
        select(Clip.id, Clip.features)
        .where(Clip.project_id == project_id, Clip.split == "pool")
        .order_by(Clip.id)
    ).all()
    test_rows = s.execute(
        select(Clip.features, Clip.gold_label)
        .where(Clip.project_id == project_id, Clip.split == "test")
        .order_by(Clip.id)
    ).all()
    if not pool_rows or not test_rows:
        raise Invalid("project needs both pool and test clips")
    return State(
        clip_ids=np.array([r[0] for r in pool_rows]),
        X=_vectors(r[1] for r in pool_rows),
        labels=latest_labels(s, project_id),
        test_X=_vectors(r[0] for r in test_rows),
        test_y=np.array([r[1] for r in test_rows]),
    )


# --- retrain + requery ------------------------------------------------------------------------
UNCERTAINTY_SCORE = {
    "least_confidence": lambda p: 1.0 - p.max(axis=1),
    "hybrid": lambda p: 1.0 - p.max(axis=1),
    "margin": lambda p: 1.0 - (np.sort(p, axis=1)[:, -1] - np.sort(p, axis=1)[:, -2]),
    "entropy": lambda p: -(np.clip(p, 1e-12, 1) * np.log(np.clip(p, 1e-12, 1))).sum(axis=1),
}


def run_round(s: Session, project_id: int) -> tuple[Round, Metric]:
    """Retrain on every labelled pool clip, score on the test set, and queue the next batch.

    Queued items from earlier rounds become 'stale'; items an annotator holds stay assigned.
    """
    project = get_project(s, project_id)
    st = load_state(s, project_id)
    labelled_mask = np.isin(st.clip_ids, list(st.labels))
    if labelled_mask.sum() < 2:
        raise Invalid("need at least 2 labelled clips to train")
    y = np.array([st.labels[c] for c in st.clip_ids[labelled_mask]])
    if len(np.unique(y)) < 2:
        raise Invalid("labelled clips cover only one class; label more before retraining")

    number = (
        s.scalar(select(func.max(Round.number)).where(Round.project_id == project_id)) or 0
    ) + 1
    rnd = Round(
        project_id=project_id,
        number=number,
        n_labelled=int(labelled_mask.sum()),
        strategy=project.strategy,
        started_at=now(),
    )
    s.add(rnd)
    s.flush()

    model = make_model(project.seed).fit(st.X[labelled_mask], y)
    classes = np.arange(len(project.label_set))
    m = evaluate(model, st.test_X, st.test_y, classes)
    metric = Metric(
        round_id=rnd.id,
        accuracy=m["accuracy"],
        macro_f1=m["macro_f1"],
        per_class_json={"recall": m["recall"]},
    )
    s.add(metric)

    # retire the old queue, but keep clips someone is labelling right now
    old_rounds = select(Round.id).where(Round.project_id == project_id, Round.id != rnd.id)
    s.execute(
        update(QueueItem)
        .where(QueueItem.round_id.in_(old_rounds), QueueItem.status == "queued")
        .values(status="stale")
    )
    held = set(
        s.scalars(
            select(QueueItem.clip_id).where(
                QueueItem.round_id.in_(old_rounds), QueueItem.status == "assigned"
            )
        )
    )
    unlabelled = np.flatnonzero(~labelled_mask & ~np.isin(st.clip_ids, list(held)))
    k = min(project.batch_size, len(unlabelled))
    if k > 0:
        rng = np.random.default_rng([project.seed, number])
        mean, std = st.X.mean(axis=0), st.X.std(axis=0)
        X_scaled = (st.X - mean) / np.where(std > 0, std, 1.0)
        ctx = Context(model, st.X, X_scaled, unlabelled, np.flatnonzero(labelled_mask), k, rng)
        picked = STRATEGIES[project.strategy](ctx)
        scorer = UNCERTAINTY_SCORE.get(project.strategy)
        scores = scorer(model.predict_proba(st.X[picked])) if scorer else [None] * len(picked)
        s.add_all(
            QueueItem(
                round_id=rnd.id,
                clip_id=int(st.clip_ids[i]),
                score=None if sc is None else float(sc),
                rank=r,
            )
            for r, (i, sc) in enumerate(zip(picked, scores, strict=True))
        )
    rnd.finished_at = now()
    s.flush()
    return rnd, metric


# --- queue ------------------------------------------------------------------------------------
def claim(s: Session, project_id: int, user: User, n: int = 1) -> list[QueueItem]:
    """Hand the next n clips to this annotator.

    Clips already assigned to the same user come back first (resume after a reload). Each new
    claim is a conditional UPDATE (status must still be 'queued'), so two annotators asking at
    the same moment can never get the same clip, on SQLite or Postgres.
    """
    get_project(s, project_id)
    latest = s.scalar(
        select(Round.id)
        .where(Round.project_id == project_id)
        .order_by(Round.number.desc())
        .limit(1)
    )
    if latest is None:
        return []
    labelled = select(Label.clip_id)
    mine = list(
        s.scalars(
            select(QueueItem)
            .join(Round, Round.id == QueueItem.round_id)
            .where(
                Round.project_id == project_id,
                QueueItem.status == "assigned",
                QueueItem.assigned_to == user.id,
                QueueItem.clip_id.not_in(labelled),
            )
            .order_by(QueueItem.round_id, QueueItem.rank)
            .limit(n)
        )
    )
    candidates = s.scalars(
        select(QueueItem.id)
        .where(
            QueueItem.round_id == latest,
            QueueItem.status == "queued",
            QueueItem.clip_id.not_in(labelled),
        )
        .order_by(QueueItem.rank)
    ).all()
    for item_id in candidates:
        if len(mine) >= n:
            break
        res = s.execute(
            update(QueueItem)
            .where(QueueItem.id == item_id, QueueItem.status == "queued")
            .values(status="assigned", assigned_to=user.id, assigned_at=now())
        )
        if res.rowcount == 1:
            s.commit()  # make the claim visible to other annotators straight away
            mine.append(s.get(QueueItem, item_id))
    return mine


# --- labels -----------------------------------------------------------------------------------
def add_label(
    s: Session, project_id: int, clip_id: int, user: User, value: int, flagged: bool = False
) -> Label:
    project = get_project(s, project_id)
    clip = s.get(Clip, clip_id)
    if clip is None or clip.project_id != project_id:
        raise NotFound(f"clip {clip_id} not found in project {project_id}")
    if clip.split != "pool":
        raise Invalid("test clips cannot be labelled; they are only used for scoring")
    if not 0 <= value < len(project.label_set):
        names = ", ".join(f"{i} = {n}" for i, n in enumerate(project.label_set))
        raise Invalid(f"label value {value} is out of range; use one of: {names}")
    label = Label(clip_id=clip_id, user_id=user.id, value=value, flagged=flagged)
    s.add(label)
    s.execute(
        update(QueueItem)
        .where(QueueItem.clip_id == clip_id, QueueItem.status.in_(["queued", "assigned"]))
        .values(status="done")
    )
    s.flush()
    return label


def skip(s: Session, project_id: int, item_id: int, user: User) -> QueueItem:
    """Put a clip aside without labelling it. It may be picked again in a later round."""
    item = s.get(QueueItem, item_id)
    rnd = s.get(Round, item.round_id) if item else None
    if item is None or rnd.project_id != project_id:
        raise NotFound(f"queue item {item_id} not found in project {project_id}")
    if item.status != "assigned" or item.assigned_to != user.id:
        raise Invalid("you can only skip a clip you are currently labelling")
    item.status = "skipped"
    s.flush()
    return item


def budget_target(s: Session, project: Project) -> int:
    n_pool = s.scalar(
        select(func.count())
        .select_from(Clip)
        .where(Clip.project_id == project.id, Clip.split == "pool")
    )
    return max(1, round(project.budget_pct / 100 * n_pool))


def finish_batch_if_done(s: Session, project_id: int) -> int | None:
    """When every clip of the latest round is labelled or skipped, retrain and queue the next
    batch straight away, so annotators never wait for an admin. Stops at the label budget.
    Returns the new round number, or None."""
    project = get_project(s, project_id)
    latest = s.scalar(
        select(Round).where(Round.project_id == project_id).order_by(Round.number.desc()).limit(1)
    )
    if latest is None:
        return None
    open_items = s.scalar(
        select(func.count())
        .select_from(QueueItem)
        .where(QueueItem.round_id == latest.id, QueueItem.status.in_(["queued", "assigned"]))
    )
    if open_items:
        return None
    if len(latest_labels(s, project_id)) >= budget_target(s, project):
        return None
    rnd, _ = run_round(s, project_id)
    return rnd.number


def update_project(s: Session, project_id: int, **changes) -> Project:
    project = get_project(s, project_id)
    if "strategy" in changes and changes["strategy"] not in STRATEGIES:
        raise Invalid(f"unknown strategy '{changes['strategy']}'; choose from {sorted(STRATEGIES)}")
    for k, v in changes.items():
        setattr(project, k, v)
    s.flush()
    return project


def stats(s: Session, project_id: int) -> dict:
    """What the dashboard and labelling pages need besides the learning curve."""
    project = get_project(s, project_id)
    labels = latest_labels(s, project_id)
    counts = [0] * len(project.label_set)
    for v in labels.values():
        counts[v] += 1
    latest = s.scalar(
        select(Round).where(Round.project_id == project_id).order_by(Round.number.desc()).limit(1)
    )
    by_status = {}
    if latest is not None:
        by_status = dict(
            s.execute(
                select(QueueItem.status, func.count())
                .where(QueueItem.round_id == latest.id)
                .group_by(QueueItem.status)
            ).all()
        )
    target = budget_target(s, project)
    return {
        "n_labelled": len(labels),
        "label_counts": {name: counts[i] for i, name in enumerate(project.label_set)},
        "budget_target": target,
        "budget_reached": len(labels) >= target,
        "round": latest.number if latest else None,
        "batch_size": sum(by_status.values()),
        "batch_done": by_status.get("done", 0) + by_status.get("skipped", 0),
        "batch_open": by_status.get("queued", 0) + by_status.get("assigned", 0),
    }


def export_labels(s: Session, project_id: int) -> list[dict]:
    """Latest label per clip, with who gave it."""
    project = get_project(s, project_id)
    latest = (
        select(func.max(Label.id))
        .join(Clip, Clip.id == Label.clip_id)
        .where(Clip.project_id == project_id)
        .group_by(Label.clip_id)
    )
    q = (
        select(Clip.clip_key, Label.value, Label.flagged, User.email, Label.created_at)
        .join(Clip, Clip.id == Label.clip_id)
        .join(User, User.id == Label.user_id)
        .where(Label.id.in_(latest))
        .order_by(Clip.clip_key)
    )
    return [
        {
            "clip_key": k,
            "value": v,
            "label": project.label_set[v],
            "flagged": f,
            "labelled_by": e,
            "labelled_at": t.isoformat() if t else "",
        }
        for k, v, f, e, t in s.execute(q).all()
    ]


# --- metrics ----------------------------------------------------------------------------------
def metrics(s: Session, project_id: int) -> list[dict]:
    get_project(s, project_id)
    q = (
        select(Round, Metric)
        .join(Metric, Metric.round_id == Round.id)
        .where(Round.project_id == project_id)
        .order_by(Round.number)
    )
    return [
        {
            "round": r.number,
            "n_labelled": r.n_labelled,
            "strategy": r.strategy,
            "macro_f1": m.macro_f1,
            "accuracy": m.accuracy,
            "per_class": m.per_class_json,
            "finished_at": r.finished_at,
        }
        for r, m in s.execute(q).all()
    ]


def timed_round(s: Session, project_id: int) -> tuple[Round, Metric, float]:
    t0 = time.perf_counter()
    rnd, metric = run_round(s, project_id)
    return rnd, metric, time.perf_counter() - t0


# --- clip media ---------------------------------------------------------------------------------
def media(s: Session, storage, project_id: int, clip_id: int) -> dict:
    """A short-lived URL for a clip, or a placeholder when there is nothing to play."""
    clip = s.get(Clip, clip_id)
    if clip is None or clip.project_id != project_id:
        raise NotFound(f"clip {clip_id} not found in project {project_id}")
    base = {"clip_id": clip.id, "clip_key": clip.clip_key}
    if not clip.storage_key:
        return {
            **base,
            "url": None,
            "expires_at": None,
            "placeholder": True,
            "reason": "no media uploaded for this clip",
        }
    if not storage.exists(clip.storage_key):
        return {
            **base,
            "url": None,
            "expires_at": None,
            "placeholder": True,
            "reason": "media file is missing from storage",
        }
    url, exp = storage.signed_url(clip.storage_key)
    return {**base, "url": url, "expires_at": exp, "placeholder": False, "reason": None}
