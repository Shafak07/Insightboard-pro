"""Make datasets.status use the dataset_status enum with the values the code uses.

The model maps datasets.status to a Postgres enum named dataset_status with the
values uploading, processing, ready and error. The first migration created the
column as plain text, and some databases were set up with an enum that has
pending and failed instead. In both cases the app could not store a failed
upload, so it stayed "processing" forever.
"""

from __future__ import annotations

from alembic import op

revision = "20240521_dataset_status"
down_revision = "20240520_live_connections"
branch_labels = None
depends_on = None

CODE_VALUES = ("uploading", "processing", "ready", "error")
# Older labels some databases used, mapped to the ones the code uses
LEGACY_VALUES = {"pending": "processing", "failed": "error"}


def upgrade() -> None:
    values = ", ".join(f"'{v}'" for v in CODE_VALUES)
    op.execute(
        f"""
        DO $$ BEGIN
            CREATE TYPE public.dataset_status AS ENUM ({values});
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    # New enum values must be committed before rows can use them
    with op.get_context().autocommit_block():
        for value in CODE_VALUES:
            op.execute(f"ALTER TYPE public.dataset_status ADD VALUE IF NOT EXISTS '{value}'")

    # Map older labels while the column is compared as text
    for old, new in LEGACY_VALUES.items():
        op.execute(f"UPDATE public.datasets SET status = '{new}' WHERE status::text = '{old}'")

    # Convert a plain-text column to the enum; a no-op if it already uses it
    op.execute(
        """
        DO $$ BEGIN
            IF (SELECT udt_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'datasets'
                  AND column_name = 'status') <> 'dataset_status' THEN
                ALTER TABLE public.datasets ALTER COLUMN status DROP DEFAULT;
                ALTER TABLE public.datasets
                    ALTER COLUMN status TYPE public.dataset_status
                    USING status::text::public.dataset_status;
            END IF;
        END $$;
        """
    )
    op.execute("ALTER TABLE public.datasets ALTER COLUMN status SET DEFAULT 'processing'")


def downgrade() -> None:
    # Postgres cannot drop enum values; the extra values are harmless.
    pass
