import psycopg

from . import migrate

with psycopg.connect() as db:
    migrate(db)
