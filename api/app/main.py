"""GEO Three layers API (FastAPI).

The lifespan opens the connection pool at startup and closes it at shutdown. Two health checks:
/health only says the process is alive (liveness), /health/db runs a query through the pool and
reports its state (readiness: the API is useful only while it can reach the database).
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .db import pool
from .settings import settings

from .layers import router as layers_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await pool.open()
    yield
    await pool.close()


app = FastAPI(title="GEO Three layers API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_methods=["GET"])
app.include_router(layers_router)

@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/health/db")
async def health_db():
    try:
        async with pool.connection(timeout=5) as conn:  # default wait is 30 s, too long for a probe
            cur = await conn.execute(
                "SELECT current_user, current_database(), postgis_lib_version()"
            )
            user, database, postgis = await cur.fetchone()
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "error", "detail": str(exc)})
    stats = pool.get_stats()
    return {
        "status": "ok",
        "user": user,
        "database": database,
        "postgis": postgis,
        "pool": {k: stats.get(k, 0) for k in ("pool_min", "pool_max", "pool_size", "pool_available")},
    }
