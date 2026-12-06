"""HTTP API. Run locally with:  uvicorn api.main:app --reload

Every call (except /health and /media) needs `Authorization: Bearer <access token>` from the auth
provider. Roles: admin (everything), annotator (label clips in their projects), guest (view
results of their projects). Interactive docs: http://127.0.0.1:8000/docs
"""

import csv
import io
import os
import secrets
from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import event, func, select, text
from sqlalchemy.orm import Session

from al_core.strategies import STRATEGIES
from api import service
from api.auth import AuthError, AuthSettings, Verifier, mint_dev_token
from api.db import make_engine, make_sessionmaker, upgrade
from api.models import Clip, Project, QueueItem, Round, User
from api.storage import LocalStorage, Storage, make_storage


# --- request / response shapes -------------------------------------------------------------------
class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    features_path: str = Field(description="Server-side path to a features table (CSV/parquet)")
    label_set: list[str] | None = Field(None, description="Class names; default: label values")
    strategy: str = "least_confidence"
    batch_size: int = Field(20, ge=1, le=500)
    budget_pct: float = Field(5.0, gt=0, le=100)
    seed_frac: float = Field(0.01, gt=0, lt=1)
    max_pool: int | None = Field(None, ge=10, description="Cap the pool size for a small demo")
    seed: int = 0


class ProjectOut(BaseModel):
    id: int
    name: str
    dataset: str
    strategy: str
    batch_size: int
    budget_pct: float
    label_set: list[str]
    n_pool: int
    n_test: int
    n_labelled: int


class UserOut(BaseModel):
    id: int
    email: str
    role: str


class MemberIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+$")
    role: str | None = Field(None, description="Also set their role: admin, annotator or guest")


class RoleIn(BaseModel):
    role: str


class QueueOut(BaseModel):
    queue_item_id: int
    clip_id: int
    clip_key: str
    round: int
    rank: int
    strategy: str
    score: float | None = Field(description="Strategy score; higher = more uncertain")


class LabelIn(BaseModel):
    clip_id: int
    value: int = Field(description="Index into the project's label_set")
    flagged: bool = False


class LabelOut(BaseModel):
    id: int
    clip_id: int
    value: int
    flagged: bool
    created_at: datetime
    next_round: int | None = Field(
        None, description="Set when this label finished the batch and a new round started"
    )


class ProjectPatch(BaseModel):
    strategy: str | None = None
    batch_size: int | None = Field(None, ge=1, le=500)
    budget_pct: float | None = Field(None, gt=0, le=100)


class StatsOut(BaseModel):
    n_labelled: int
    label_counts: dict[str, int]
    budget_target: int
    budget_reached: bool
    round: int | None
    batch_size: int
    batch_done: int
    batch_open: int


class DevLoginIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+$")


class RoundOut(BaseModel):
    round: int
    n_labelled: int
    strategy: str
    macro_f1: float
    accuracy: float
    queued: int
    seconds: float


class MetricOut(BaseModel):
    round: int
    n_labelled: int
    strategy: str
    macro_f1: float
    accuracy: float
    per_class: dict
    finished_at: datetime | None


class MediaOut(BaseModel):
    clip_id: int
    clip_key: str
    url: str | None
    expires_at: int | None = Field(description="Unix time the URL stops working")
    placeholder: bool
    reason: str | None


# --- app -----------------------------------------------------------------------------------------
def create_app(
    database_url: str | None = None,
    migrate: bool = True,
    auth: AuthSettings | None = None,
    storage: Storage | None = None,
    dev_login: bool | None = None,
) -> FastAPI:
    if migrate:
        upgrade(database_url)
    engine = make_engine(database_url)
    Sessions = make_sessionmaker(engine)
    auth = auth or AuthSettings.from_env()
    if dev_login is None:
        dev_login = os.environ.get("AUTH_DEV_LOGIN") == "1"
    if dev_login and not auth.jwt_secret:
        # Local development only: a throwaway signing key, so no secret needs to live anywhere.
        # Tokens stop working when the server restarts.
        auth.jwt_secret = secrets.token_urlsafe(32)
    verifier = Verifier(auth)
    storage = storage or make_storage(fallback_secret=auth.jwt_secret)
    is_postgres = engine.dialect.name == "postgresql"

    @event.listens_for(Sessions, "after_begin")
    def _rls_context(session, transaction, connection):
        """On Postgres, every transaction runs as the restricted API role with the signed-in
        user's id, so row-level security decides which rows are visible."""
        uid = session.info.get("uid")
        if is_postgres and uid is not None:
            connection.execute(text("SET LOCAL ROLE activelabel_api"))
            connection.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(uid)})

    app = FastAPI(
        title="ActiveLabel API",
        version="0.6.0",
        description="Active learning for behaviour annotation: queue, labels, rounds, metrics.",
    )
    app.state.engine = engine
    app.state.storage = storage
    origins = os.environ.get("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def db() -> Iterator[Session]:
        # Endpoints that change data commit before they return: FastAPI runs the code after
        # `yield` once the response is already on its way, so a commit here alone could let the
        # client's next request read the database before the change is saved.
        with Sessions() as s:
            try:
                yield s
                s.commit()
            except Exception:
                s.rollback()
                raise

    DB = Annotated[Session, Depends(db)]
    bearer = HTTPBearer(auto_error=False)

    def current_user(
        s: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
    ) -> User:
        if creds is None:
            raise HTTPException(401, "sign in first (send Authorization: Bearer <token>)")
        try:
            ident = verifier.verify(creds.credentials)
        except AuthError as e:
            raise HTTPException(401, str(e)) from e
        user = service.sign_in(s, ident.sub, ident.email, auth.admin_emails)
        s.commit()  # end the unrestricted transaction; later ones carry the user's id
        s.info["uid"] = user.id
        return user

    Me = Annotated[User, Depends(current_user)]

    def admin(user: Me) -> User:
        service.require_role(user, "admin")
        return user

    def annotator(user: Me) -> User:
        service.require_role(user, "admin", "annotator")
        return user

    Admin = Annotated[User, Depends(admin)]
    Annotator = Annotated[User, Depends(annotator)]

    @app.exception_handler(service.NotFound)
    async def _not_found(_: Request, e: service.NotFound):
        return JSONResponse(status_code=404, content={"detail": str(e)})

    @app.exception_handler(service.Invalid)
    async def _invalid(_: Request, e: service.Invalid):
        return JSONResponse(status_code=422, content={"detail": str(e)})

    @app.exception_handler(service.Forbidden)
    async def _forbidden(_: Request, e: service.Forbidden):
        return JSONResponse(status_code=403, content={"detail": str(e)})

    @app.get("/health/db")
    def health_db(s: DB) -> dict:
        """Touches the database too, so a keep-alive ping also stops a free database pausing."""
        s.execute(text("SELECT 1"))
        return {"status": "ok", "database": "ok"}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/strategies")
    def strategies() -> list[str]:
        return sorted(STRATEGIES)

    if dev_login:
        if not auth.jwt_secret:
            raise RuntimeError("AUTH_DEV_LOGIN needs AUTH_JWT_SECRET")

        @app.post("/dev/login", include_in_schema=False)
        def dev_login_token(body: DevLoginIn) -> dict:
            """Local development only (AUTH_DEV_LOGIN=1): a token for any email, no email sent."""
            return {"access_token": mint_dev_token(body.email.lower(), auth.jwt_secret)}

    # --- users ---------------------------------------------------------------------------------
    @app.get("/me")
    def me(user: Me) -> UserOut:
        return UserOut(id=user.id, email=user.email, role=user.role)

    @app.get("/users")
    def list_users(s: DB, _: Admin) -> list[UserOut]:
        users = s.scalars(select(User).where(User.email != service.SEED_EMAIL).order_by(User.id))
        return [UserOut(id=u.id, email=u.email, role=u.role) for u in users]

    @app.patch("/users/{user_id}")
    def change_role(user_id: int, body: RoleIn, s: DB, _: Admin) -> UserOut:
        user = s.get(User, user_id)
        if user is None:
            raise HTTPException(404, f"user {user_id} not found")
        service.set_role(s, user, body.role)
        s.commit()
        return UserOut(id=user.id, email=user.email, role=user.role)

    # --- projects ------------------------------------------------------------------------------
    def project_out(s: Session, p: Project) -> ProjectOut:
        counts = dict(
            s.execute(
                select(Clip.split, func.count()).where(Clip.project_id == p.id).group_by(Clip.split)
            ).all()
        )
        return ProjectOut(
            id=p.id,
            name=p.name,
            dataset=p.dataset,
            strategy=p.strategy,
            batch_size=p.batch_size,
            budget_pct=p.budget_pct,
            label_set=p.label_set,
            n_pool=counts.get("pool", 0),
            n_test=counts.get("test", 0),
            n_labelled=len(service.latest_labels(s, p.id)),
        )

    @app.post("/projects", status_code=201)
    def create_project(body: ProjectIn, s: DB, user: Admin) -> ProjectOut:
        try:
            p = service.import_features_file(
                s,
                body.features_path,
                body.name,
                label_set=body.label_set,
                max_pool=body.max_pool,
                strategy=body.strategy,
                batch_size=body.batch_size,
                budget_pct=body.budget_pct,
                seed_frac=body.seed_frac,
                seed=body.seed,
                creator=user,
            )
        except FileNotFoundError as e:
            raise HTTPException(422, f"features file not found: {e}") from e
        s.commit()
        return project_out(s, p)

    @app.get("/projects")
    def list_projects(s: DB, user: Me) -> list[ProjectOut]:
        return [project_out(s, p) for p in service.visible_projects(s, user)]

    @app.get("/projects/{project_id}")
    def get_project(project_id: int, s: DB, user: Me) -> ProjectOut:
        return project_out(s, service.get_project(s, project_id, user))

    @app.post("/projects/{project_id}/members", status_code=201)
    def add_member(project_id: int, body: MemberIn, s: DB, _: Admin) -> UserOut:
        u = service.add_member(s, project_id, body.email, body.role)
        s.commit()
        return UserOut(id=u.id, email=u.email, role=u.role)

    # --- the loop ------------------------------------------------------------------------------
    @app.get("/projects/{project_id}/queue")
    def get_queue(
        project_id: int, s: DB, user: Annotator, n: Annotated[int, Query(ge=1, le=50)] = 1
    ) -> list[QueueOut]:
        service.get_project(s, project_id, user)
        out = []
        for it in service.claim(s, project_id, user, n):
            clip = s.get(Clip, it.clip_id)
            rnd = s.get(Round, it.round_id)
            out.append(
                QueueOut(
                    queue_item_id=it.id,
                    clip_id=it.clip_id,
                    clip_key=clip.clip_key,
                    round=rnd.number,
                    rank=it.rank,
                    strategy=rnd.strategy,
                    score=it.score,
                )
            )
        return out

    @app.post("/projects/{project_id}/labels", status_code=201)
    def post_label(project_id: int, body: LabelIn, s: DB, user: Annotator) -> LabelOut:
        service.get_project(s, project_id, user)
        lab = service.add_label(s, project_id, body.clip_id, user, body.value, body.flagged)
        nxt = service.finish_batch_if_done(s, project_id)
        s.commit()  # before responding: the page's very next read must see this label
        return LabelOut(
            id=lab.id,
            clip_id=lab.clip_id,
            value=lab.value,
            flagged=lab.flagged,
            created_at=lab.created_at,
            next_round=nxt,
        )

    @app.post("/projects/{project_id}/queue/{item_id}/skip")
    def skip_clip(project_id: int, item_id: int, s: DB, user: Annotator) -> dict:
        service.get_project(s, project_id, user)
        service.skip(s, project_id, item_id, user)
        nxt = service.finish_batch_if_done(s, project_id)
        s.commit()
        return {"skipped": item_id, "next_round": nxt}

    @app.get("/projects/{project_id}/stats")
    def get_stats(project_id: int, s: DB, user: Me) -> StatsOut:
        service.get_project(s, project_id, user)
        return StatsOut(**service.stats(s, project_id))

    @app.patch("/projects/{project_id}")
    def patch_project(project_id: int, body: ProjectPatch, s: DB, _: Admin) -> ProjectOut:
        p = service.update_project(s, project_id, **body.model_dump(exclude_none=True))
        s.commit()
        return project_out(s, p)

    @app.get("/projects/{project_id}/labels.csv")
    def export_labels(project_id: int, s: DB, _: Admin) -> Response:
        rows = service.export_labels(s, project_id)
        buf = io.StringIO()
        cols = ["clip_key", "value", "label", "flagged", "labelled_by", "labelled_at"]
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
        return Response(
            buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="project-{project_id}-labels.csv"'
            },
        )

    @app.post("/projects/{project_id}/rounds", status_code=201)
    def post_round(project_id: int, s: DB, _: Admin) -> RoundOut:
        rnd, metric, secs = service.timed_round(s, project_id)
        queued = s.scalar(
            select(func.count()).select_from(QueueItem).where(QueueItem.round_id == rnd.id)
        )
        s.commit()
        return RoundOut(
            round=rnd.number,
            n_labelled=rnd.n_labelled,
            strategy=rnd.strategy,
            macro_f1=metric.macro_f1,
            accuracy=metric.accuracy,
            queued=queued,
            seconds=round(secs, 3),
        )

    @app.get("/projects/{project_id}/metrics")
    def get_metrics(project_id: int, s: DB, user: Me) -> list[MetricOut]:
        service.get_project(s, project_id, user)
        return [MetricOut(**m) for m in service.metrics(s, project_id)]

    # --- clip playback -------------------------------------------------------------------------
    @app.get("/projects/{project_id}/clips/{clip_id}/media")
    def clip_media(project_id: int, clip_id: int, s: DB, user: Annotator) -> MediaOut:
        service.get_project(s, project_id, user)
        return MediaOut(**service.media(s, storage, project_id, clip_id))

    if isinstance(storage, LocalStorage):

        @app.get("/media/{key:path}", include_in_schema=False)
        def serve_media(key: str, exp: int, sig: str):
            reason = storage.check(key, exp, sig)
            if reason:
                raise HTTPException(403, reason)
            path = storage.path(key)
            if not path.is_file():
                raise HTTPException(404, "media file is missing")
            return FileResponse(path, headers={"Cache-Control": "private, max-age=60"})

    return app


def __getattr__(name: str):
    """`uvicorn api.main:app` builds the app on first access (so imports stay side-effect free)."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
