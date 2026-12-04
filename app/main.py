from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app import db, seed


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.seeded = False
    db.open_pool()
    seed.apply_schema_and_seed()
    app.state.seeded = True
    yield
    db.close_pool()


app = FastAPI(title="Listing Moderation Service", lifespan=lifespan)


@app.get("/livez")
def livez():
    # Liveness: chỉ cho biết process còn phản hồi. KHÔNG chạm DB.
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    # Readiness: seed đã nạp xong VÀ DB truy vấn được.
    if getattr(app.state, "seeded", False) and db.ping():
        return {"status": "ok"}
    return JSONResponse({"status": "unavailable"}, status_code=503)
