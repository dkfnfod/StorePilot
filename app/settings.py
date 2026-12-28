import os


def database_url():
    return os.getenv(
        "DATABASE_URL", "postgresql+asyncpg://postgres:localdemo@localhost:55432/store"
    )
