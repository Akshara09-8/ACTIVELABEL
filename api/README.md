# api/

FastAPI backend for the labelling loop: **seed → retrain → queue → label → retrain**.
It reuses `al_core` (same model and strategies as the offline experiment).

| file             | what                                                             |
|------------------|------------------------------------------------------------------|
| `models.py`      | 7 tables: users, projects, clips, labels, rounds, metrics, queue_items |
| `migrations/`    | Alembic migrations (`0001_initial_schema.py`)                    |
| `db.py`          | engine, sessions, `upgrade()`; reads `DATABASE_URL`              |
| `service.py`     | import, retrain + requery, claim, label, metrics                 |
| `main.py`        | HTTP endpoints                                                   |

## Database

`DATABASE_URL` picks the database. Unset, it uses SQLite at `data/activelabel.db` (nothing to
install). For Postgres (Supabase, Neon), set it to the connection string the provider gives you;
`postgres://` URLs are switched to the psycopg 3 driver automatically. Tables are created by the
migrations when the server starts, or by hand:

```bash
python -c "from api.db import upgrade; upgrade()"
```

## Run

```bash
uvicorn api.main:app --port 8000
```

Interactive docs: http://127.0.0.1:8000/docs. Until sign-in arrives (Phase 4), every write names
its user in the `X-User-Email` header.

## Drive the loop with curl

```bash
# 1. create a project from a features table (3,000-clip pool for a quick demo); 1% seed set is labelled
curl -X POST http://127.0.0.1:8000/projects -H "X-User-Email: you@example.com" -H "Content-Type: application/json" -d '{"name":"MOSEI sentiment pilot","features_path":"data/mosei_facial_text_features.parquet","label_set":["negative","neutral","positive"],"strategy":"least_confidence","batch_size":20,"max_pool":3000}'
```

```bash
# 2. retrain and queue the next batch
curl -X POST http://127.0.0.1:8000/projects/1/rounds -H "X-User-Email: you@example.com"
```

```bash
# 3. take the next 3 clips (each annotator gets different ones)
curl "http://127.0.0.1:8000/projects/1/queue?n=3" -H "X-User-Email: you@example.com"
```

```bash
# 4. label a clip (value is an index into label_set: 0 negative, 1 neutral, 2 positive)
curl -X POST http://127.0.0.1:8000/projects/1/labels -H "X-User-Email: you@example.com" -H "Content-Type: application/json" -d '{"clip_id":219,"value":2}'
```

```bash
# 5. the learning curve so far
curl http://127.0.0.1:8000/projects/1/metrics
```

## Endpoints

| method | path                              | what                                            |
|--------|-----------------------------------|-------------------------------------------------|
| POST   | `/projects`                       | import a features table; labels a 1% seed set   |
| GET    | `/projects`, `/projects/{id}`     | project settings and clip/label counts          |
| POST   | `/projects/{id}/rounds`           | retrain, score on the test set, queue next batch |
| GET    | `/projects/{id}/queue?n=`         | claim the next n clips (yours come back first)  |
| POST   | `/projects/{id}/labels`           | record a label (422 with valid values if wrong) |
| GET    | `/projects/{id}/metrics`          | one row per round: macro-F1, accuracy, recall   |
| GET    | `/strategies`, `/health`          | strategy names; liveness                        |

**No double handouts.** A claim is a conditional `UPDATE … WHERE status = 'queued'`, so two
annotators asking at the same moment never get the same clip (tested with 8 threads).
**No repeats.** A labelled clip is excluded when the queue is built and again when it is handed out.
