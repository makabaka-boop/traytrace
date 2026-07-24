"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app import config
from app.database import init_db
from app.routers import admin, alerts, auth, dispositions, inspector, kitchen, query
from app.seed import seed_defaults

app = FastAPI(
    title=config.APP_TITLE,
    description=config.APP_DESCRIPTION,
    version=config.APP_VERSION,
    docs_url="/docs",       # Swagger UI
    redoc_url="/redoc",     # ReDoc
)

app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(kitchen.router)
app.include_router(inspector.router)
app.include_router(dispositions.router)
app.include_router(alerts.router)
app.include_router(query.router)


@app.on_event("startup")
def _startup() -> None:
    init_db()
    seed_defaults()


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["系统"], summary="健康检查")
def health():
    return {"status": "ok", "service": config.APP_TITLE, "port": config.PORT}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, reload=False)
