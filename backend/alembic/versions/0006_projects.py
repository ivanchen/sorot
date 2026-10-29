"""Multi-project: projects table and papers.project_id.

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-29
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if "projects" not in tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("question", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_projects_user_id", "projects", ["user_id"])

    paper_cols = {c["name"] for c in inspector.get_columns("papers")}
    if "project_id" not in paper_cols:
        op.add_column("papers", sa.Column("project_id", sa.Integer(), nullable=True))

    conn = op.get_bind()
    users = conn.execute(sa.text("SELECT id, project_description FROM users")).fetchall()
    for user_id, project_description in users:
        existing = conn.execute(
            sa.text("SELECT id FROM projects WHERE user_id = :uid LIMIT 1"),
            {"uid": user_id},
        ).fetchone()
        if existing:
            project_id = existing[0]
        else:
            question = json.dumps(
                {"rq": (project_description or "").strip(), "why": "", "hyp": "", "falsify": "", "locked_at": None, "amendments": []}
            )
            conn.execute(
                sa.text(
                    "INSERT INTO projects (user_id, title, question, created_at, updated_at) "
                    "VALUES (:uid, :title, :question, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {"uid": user_id, "title": "My literature review", "question": question},
            )
            project_id = conn.execute(sa.text("SELECT last_insert_id()")).scalar()

        conn.execute(
            sa.text("UPDATE papers SET project_id = :pid WHERE user_id = :uid AND project_id IS NULL"),
            {"pid": project_id, "uid": user_id},
        )

    op.alter_column("papers", "project_id", existing_type=sa.Integer(), nullable=False)
    fk_names = {fk["name"] for fk in inspector.get_foreign_keys("papers")}
    if not any("project" in (name or "") for name in fk_names):
        op.create_foreign_key(
            "fk_papers_project_id_projects", "papers", "projects", ["project_id"], ["id"], ondelete="CASCADE"
        )


def downgrade() -> None:
    op.drop_constraint("fk_papers_project_id_projects", "papers", type_="foreignkey")
    op.drop_column("papers", "project_id")
    op.drop_index("ix_projects_user_id", table_name="projects")
    op.drop_table("projects")
