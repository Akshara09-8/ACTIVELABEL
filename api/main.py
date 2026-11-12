"""HTTP API. Run locally with:  uvicorn api.main:app --reload

Phase 3 identifies the caller by the X-User-Email header; Phase 4 replaces it with sign-in.
Interactive docs: http://127.0.0.1:8000/docs
"""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from al_core.strategies import STRATEGIES
from api import service
from api.db import make_engine, make_sessionmaker, upgrade
from api.models import Clip, Project, User


# --- request / response shapes -----------------------------------------------------------------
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


# --- app ---------------------------------------------------------------------------------------
def create_app(database_url: str | None = None, migrate: bool = True) -> FastAPI:
    if migrate:
        upgrade(database_url)
    engine = make_engine(database_url)
    Sessions = make_sessionmaker(engine)

    app = FastAPI(
        title="ActiveLabel API",
        version="0.3.0",
        description="Active learning for behaviour annotation: queue, labels, rounds, metrics.",
    )
    app.state.engine = engine

    def db() -> Iterator[Session]:
        with Sessions() as s:
            try:
                yield s
                s.commit()
            except Exception:
                s.rollback()
                raise

    DB = Annotated[Session, Depends(db)]

    def current_user(s: DB, x_user_email: Annotated[str | None, Header()] = None) -> User:
        if not x_user_email or "@" not in x_user_email:
            raise HTTPException(401, "send your email in the X-User-Email header")
        return service.get_or_create_user(s, x_user_email)

    Me = Annotated[User, Depends(current_user)]

    @app.exception_handler(service.NotFound)
    async def _not_found(_: Request, e: service.NotFound):
        return JSONResponse(status_code=404, content={"detail": str(e)})

    @app.exception_handler(service.Invalid)
    async def _invalid(_: Request, e: service.Invalid):
        return JSONResponse(status_code=422, content={"detail": str(e)})

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/strategies")
    def strategies() -> list[str]:
        return sorted(STRATEGIES)

    def project_out(s: Session, p: Project) -> ProjectOut:
        counts = dict(
            s.execute(
                select(Clip.split, service.func.count())
                .where(Clip.project_id == p.id)
                .group_by(Clip.split)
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
    def create_project(body: ProjectIn, s: DB, _: Me) -> ProjectOut:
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
            )
        except FileNotFoundError as e:
            raise HTTPException(422, f"features file not found: {e}") from e
        return project_out(s, p)

    @app.get("/projects")
    def list_projects(s: DB) -> list[ProjectOut]:
        return [project_out(s, p) for p in s.scalars(select(Project).order_by(Project.id))]

    @app.get("/projects/{project_id}")
    def get_project(project_id: int, s: DB) -> ProjectOut:
        return project_out(s, service.get_project(s, project_id))

    @app.get("/projects/{project_id}/queue")
    def get_queue(
        project_id: int, s: DB, me: Me, n: Annotated[int, Query(ge=1, le=50)] = 1
    ) -> list[QueueOut]:
        items = service.claim(s, project_id, me, n)
        out = []
        for it in items:
            clip = s.get(Clip, it.clip_id)
            rnd = s.get(service.Round, it.round_id)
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
    def post_label(project_id: int, body: LabelIn, s: DB, me: Me) -> LabelOut:
        lab = service.add_label(s, project_id, body.clip_id, me, body.value, body.flagged)
        return LabelOut(
            id=lab.id,
            clip_id=lab.clip_id,
            value=lab.value,
            flagged=lab.flagged,
            created_at=lab.created_at,
        )

    @app.post("/projects/{project_id}/rounds", status_code=201)
    def post_round(project_id: int, s: DB, _: Me) -> RoundOut:
        rnd, metric, secs = service.timed_round(s, project_id)
        queued = s.scalar(
            select(service.func.count())
            .select_from(service.QueueItem)
            .where(service.QueueItem.round_id == rnd.id)
        )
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
    def get_metrics(project_id: int, s: DB) -> list[MetricOut]:
        return [MetricOut(**m) for m in service.metrics(s, project_id)]

    return app


def __getattr__(name: str):
    """`uvicorn api.main:app` builds the app on first access (so imports stay side-effect free)."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
