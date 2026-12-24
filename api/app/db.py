"""Connection pool shared by all requests.

Opening a PostgreSQL connection costs a TCP + auth handshake and a fresh backend process, and the
first query on it plans ~17 ms slower while catalog caches warm up (docs/notes.md). The pool keeps
min_size..max_size connections open and lends one per request: `async with pool.connection()`
returns it afterwards (committing, or rolling back on an error). check_connection pings a connection
before lending it, so one broken by a database restart is replaced instead of failing a request.
application_name shows up in pg_stat_activity, which makes the API's sessions easy to spot.
"""
from psycopg_pool import AsyncConnectionPool

from .settings import settings

pool = AsyncConnectionPool(
    conninfo="",  # everything comes from the PG* environment variables
    min_size=settings.pool_min_size,
    max_size=settings.pool_max_size,
    kwargs={"application_name": "geothree-api"},
    check=AsyncConnectionPool.check_connection,
    open=False,  # opened in the app's lifespan, inside the running event loop
)
