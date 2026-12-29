import logging
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from .db.connection import close_db, get_db
from .db.downloader import reset_stale_download_jobs
from .db.ingestion import reset_stale_running_jobs
from .routes import audit, backtest, downloader, extraction_tier3, financials, ingestion, label_review, macro_regime, ops_jobs, pipelines, portfolio, portfolio_optimizer, proxy, qualitative, screener, settings, signals, sync, sync_hub, system
from .services.symbols import repair_orphan_symbols
from .services.job_runtime import stop_all_jobs
from .services.sync_scheduler import start_scheduler, stop_scheduler


def find_free_port(host: str = '127.0.0.1') -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    get_db()
    repair_orphan_symbols()
    reset_stale_running_jobs()
    reset_stale_download_jobs()
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler(timeout_sec=2.0)
        stop_all_jobs(timeout_sec=5.0)
        from .services.worker_pool import shutdown_pdf_worker_pool
        shutdown_pdf_worker_pool()
        from .services.cse_client import close_shared_client
        await close_shared_client()
        close_db()


def create_app(serve_static: bool = False) -> FastAPI:
    app = FastAPI(title='CSE Analyst Core API', lifespan=_lifespan)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_req: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=400,
            content={'error': 'Validation failed', 'details': exc.errors()},
        )

    @app.exception_handler(ValidationError)
    async def pydantic_exception_handler(_req: Request, exc: ValidationError):
        return JSONResponse(
            status_code=400,
            content={'error': 'Validation failed', 'details': exc.errors()},
        )

    @app.exception_handler(ValueError)
    async def value_error_handler(_req: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={'error': str(exc)})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(req: Request, exc: Exception):
        logging.getLogger(__name__).exception('Unhandled error on %s %s', req.method, req.url.path)
        return JSONResponse(status_code=500, content={'error': 'Internal server error'})

    @app.get('/api/health')
    async def health():
        return {'status': 'ok'}

    app.include_router(proxy.router)
    app.include_router(financials.router)
    app.include_router(ingestion.router)
    app.include_router(signals.router)
    app.include_router(signals.announcements_router)
    app.include_router(screener.router)
    app.include_router(portfolio.router)
    app.include_router(portfolio_optimizer.router)
    app.include_router(macro_regime.router)
    app.include_router(backtest.router)
    app.include_router(settings.router)
    app.include_router(system.router)
    app.include_router(downloader.router)
    app.include_router(label_review.router)
    app.include_router(pipelines.router)
    app.include_router(extraction_tier3.router)
    app.include_router(extraction_tier3.ai_keys_router)
    app.include_router(extraction_tier3.keys_router)
    app.include_router(qualitative.router)
    app.include_router(sync.router)
    app.include_router(sync.cloud_access_router)
    app.include_router(sync_hub.router)
    app.include_router(ops_jobs.router)
    app.include_router(audit.router)

    if serve_static or os.environ.get('CSE_SERVE_STATIC') == '1':
        dist_dir = Path.cwd() / 'dist'
        assets_dir = dist_dir / 'assets'
        if assets_dir.exists():
            app.mount('/assets', StaticFiles(directory=str(assets_dir)), name='assets')
        if dist_dir.exists():
            dist_root = dist_dir.resolve()

            @app.get('/{full_path:path}')
            async def spa_fallback(full_path: str):
                candidate = (dist_dir / full_path).resolve()
                if full_path and candidate.is_relative_to(dist_root) and candidate.is_file():
                    if candidate.name in ('favicon.ico', 'logo.svg', 'app-icon.png'):
                        return FileResponse(
                            str(candidate),
                            headers={'Cache-Control': 'no-cache, must-revalidate'},
                        )
                    return FileResponse(str(candidate))
                index_file = dist_dir / 'index.html'
                if index_file.exists():
                    return FileResponse(str(index_file))
                return JSONResponse(status_code=404, content={'error': 'Not found'})

    return app
