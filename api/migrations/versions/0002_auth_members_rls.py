"""sign-in id, project members, row-level security (Postgres only)

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

API_ROLE = "activelabel_api"
PROJECT_TABLES = ["projects", "project_members", "clips", "rounds"]  # have project_id (or id)
CHILD_TABLES = ["labels", "metrics", "queue_items"]  # reach the project through a parent

RLS_SQL = f"""
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{API_ROLE}') THEN
    CREATE ROLE {API_ROLE} NOLOGIN NOBYPASSRLS;
  END IF;
END $$;
GRANT USAGE ON SCHEMA public TO {API_ROLE};
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {API_ROLE};
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {API_ROLE};
DO $$ BEGIN EXECUTE format('GRANT {API_ROLE} TO %I', current_user); END $$;

-- the signed-in user, set by the API for every transaction; unset means no access
CREATE OR REPLACE FUNCTION activelabel_uid() RETURNS integer LANGUAGE sql STABLE AS $$
  SELECT NULLIF(current_setting('app.user_id', true), '')::integer
$$;

CREATE OR REPLACE FUNCTION activelabel_can_access(pid integer) RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT EXISTS (SELECT 1 FROM users WHERE id = activelabel_uid() AND role = 'admin')
      OR EXISTS (SELECT 1 FROM project_members
                 WHERE project_id = pid AND user_id = activelabel_uid())
$$;

CREATE OR REPLACE FUNCTION activelabel_clip_project(cid integer) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT project_id FROM clips WHERE id = cid
$$;

CREATE OR REPLACE FUNCTION activelabel_round_project(rid integer) RETURNS integer
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT project_id FROM rounds WHERE id = rid
$$;
"""

POLICY = {
    "projects": "activelabel_can_access(id)",
    "project_members": "activelabel_can_access(project_id)",
    "clips": "activelabel_can_access(project_id)",
    "rounds": "activelabel_can_access(project_id)",
    "labels": "activelabel_can_access(activelabel_clip_project(clip_id))",
    "metrics": "activelabel_can_access(activelabel_round_project(round_id))",
    "queue_items": "activelabel_can_access(activelabel_round_project(round_id))",
}


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("auth_id", sa.String(length=200), nullable=True))
        b.create_unique_constraint("uq_users_auth_id", ["auth_id"])
    op.create_table(
        "project_members",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "user_id"),
    )
    op.create_index("ix_project_members_project_id", "project_members", ["project_id"])
    op.create_index("ix_project_members_user_id", "project_members", ["user_id"])

    if op.get_bind().dialect.name != "postgresql":
        return  # SQLite: the API's own checks apply; RLS is a Postgres feature
    op.execute(RLS_SQL)
    for table, expr in POLICY.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_by_project ON {table} FOR ALL TO {API_ROLE} "
            f"USING ({expr}) WITH CHECK ({expr})"
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        for table in POLICY:
            op.execute(f"DROP POLICY IF EXISTS {table}_by_project ON {table}")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        for fn in [
            "activelabel_can_access(integer)",
            "activelabel_clip_project(integer)",
            "activelabel_round_project(integer)",
            "activelabel_uid()",
        ]:
            op.execute(f"DROP FUNCTION IF EXISTS {fn}")
    op.drop_index("ix_project_members_user_id", table_name="project_members")
    op.drop_index("ix_project_members_project_id", table_name="project_members")
    op.drop_table("project_members")
    with op.batch_alter_table("users") as b:
        b.drop_constraint("uq_users_auth_id", type_="unique")
        b.drop_column("auth_id")
