import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError

from app import models  # noqa: F401  (registers tables on Base.metadata)
from app.db import engine, ensure_schema
from app.routes.profiles import router as profiles_router
from app.routes.recommendations import router as recommendations_router
from matching.embeddings import get_embedder

DB_CONNECT_RETRIES = 10
DB_CONNECT_RETRY_DELAY_SECONDS = 1.0

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    for attempt in range(1, DB_CONNECT_RETRIES + 1):
        try:
            ensure_schema(engine)
            break
        except OperationalError:
            if attempt == DB_CONNECT_RETRIES:
                raise
            time.sleep(DB_CONNECT_RETRY_DELAY_SECONDS)
    # Load the embedding model once at startup so the first request after a
    # Space wakes up doesn't pay for it.
    get_embedder()
    yield


app = FastAPI(title="BusinessMatch", lifespan=lifespan)
app.include_router(profiles_router)
app.include_router(recommendations_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# Serve the built React SPA (frontend/dist, produced by `npm run build`).
# Missing in the test environment, where only the /api/* routes are hit.
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str) -> FileResponse:
        return FileResponse(FRONTEND_DIST / "index.html")
