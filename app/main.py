from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import db, seed, worker
from app.routes import error, router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.seeded = False
    db.open_pool()
    seed.apply_schema_and_seed()
    app.state.seeded = True
    worker.start()
    yield
    worker.stop()
    db.close_pool()


app = FastAPI(title="Listing Moderation Service", lifespan=lifespan)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def on_validation_error(request, exc: RequestValidationError):
    msg = "; ".join(
        f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
    )
    return error(400, "invalid_request", msg)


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
