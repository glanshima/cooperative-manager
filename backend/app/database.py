import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is not set. Copy .env.example to .env and fill in your "
        "Neon Postgres connection string."
    )

# pool_pre_ping avoids stale-connection errors after Neon's compute
# auto-suspends and resumes on the next query.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)


def apply_runtime_schema_fixes():
    """Apply idempotent compatibility fixes needed before ORM queries run."""
    with engine.begin() as connection:
        column_state = connection.execute(text(
            "SELECT is_nullable, column_default "
            "FROM information_schema.columns "
            "WHERE table_schema = current_schema() "
            "AND table_name = 'members' "
            "AND column_name = 'self_photo_upload_used'"
        )).first()
        if (
            column_state
            and column_state.is_nullable == "NO"
            and column_state.column_default == "false"
        ):
            return

        connection.execute(text(
            "ALTER TABLE members "
            "ADD COLUMN IF NOT EXISTS self_photo_upload_used BOOLEAN"
        ))
        connection.execute(text(
            "UPDATE members SET self_photo_upload_used = TRUE "
            "WHERE self_photo_upload_used IS NULL AND photo_url IS NOT NULL"
        ))
        connection.execute(text(
            "UPDATE members SET self_photo_upload_used = FALSE "
            "WHERE self_photo_upload_used IS NULL"
        ))
        connection.execute(text(
            "ALTER TABLE members ALTER COLUMN self_photo_upload_used "
            "SET DEFAULT FALSE"
        ))
        connection.execute(text(
            "ALTER TABLE members ALTER COLUMN self_photo_upload_used "
            "SET NOT NULL"
        ))

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
