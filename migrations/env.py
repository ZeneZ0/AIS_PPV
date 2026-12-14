import os

from alembic import context
from sqlalchemy import create_engine

with create_engine(
    os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://")
).connect() as con:
    context.configure(connection=con)
    with context.begin_transaction():
        context.run_migrations()
