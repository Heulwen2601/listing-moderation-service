from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app import db


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.open_pool()
    yield
    db.close_pool()


app = FastAPI(title="Listing Moderation Service", lifespan=lifespan)


@app.get("/livez")
def livez():
    # Liveness: chỉ cho biết process còn phản hồi. KHÔNG chạm DB,
    # vì DB chết mà restart app thì không giúp ích gì.
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    # Readiness: sẵn sàng nhận traffic khi DB truy vấn được.
    if db.ping():
        return {"status": "ok"}
    return JSONResponse({"status": "unavailable"}, status_code=503)
