"""Dedicated Low-Priority Process Pool for CPU-Heavy PDF Extraction.

Keeps PyMuPDF / pdfplumber parsing completely outside the FastAPI web server process
so Python's GIL is NEVER starved during heavy downloads, local re-extraction, or
AI recovery PDF prep. Uses `spawn` context for Windows safety and sets
BELOW_NORMAL_PRIORITY_CLASS (Windows) / nice(+10) (POSIX) on worker processes.
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import multiprocessing
import os
import sys
import threading
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from typing import Any, Callable, Optional, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar('T')

_pool_lock = threading.Lock()
_executor: Optional[ProcessPoolExecutor] = None
_shutdown_registered = False


def _lower_process_priority() -> None:
    """Lower current worker process CPU priority so FastAPI & UI always win scheduling."""
    try:
        if sys.platform == 'win32':
            import ctypes
            BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS)
        else:
            os.nice(10)
    except Exception:
        pass


def _worker_initializer() -> None:
    _lower_process_priority()


def get_pdf_worker_pool() -> ProcessPoolExecutor:
    global _executor, _shutdown_registered
    with _pool_lock:
        if _executor is None:
            max_workers = max(1, min(2, (os.cpu_count() or 2) - 1))
            ctx = multiprocessing.get_context('spawn')
            _executor = ProcessPoolExecutor(
                max_workers=max_workers,
                mp_context=ctx,
                initializer=_worker_initializer,
            )
            if not _shutdown_registered:
                atexit.register(shutdown_pdf_worker_pool)
                _shutdown_registered = True
            logger.info('Initialized low-priority PDF worker pool (spawn, max_workers=%d)', max_workers)
        return _executor


def _reset_pool_if_broken(broken_pool: ProcessPoolExecutor) -> None:
    """Discard a crashed/broken ProcessPoolExecutor so the next call spawns a fresh worker."""
    global _executor
    with _pool_lock:
        if _executor is broken_pool:
            _executor = None
    try:
        broken_pool.shutdown(wait=False, cancel_futures=True)
    except Exception:
        pass


def submit_pdf_task(fn: Callable[..., T], *args: Any, **kwargs: Any) -> Future[T]:
    """Submit a pure-CPU top-level picklable PDF function to the isolated low-priority worker pool."""
    pool = get_pdf_worker_pool()
    try:
        return pool.submit(fn, *args, **kwargs)
    except BrokenProcessPool:
        _reset_pool_if_broken(pool)
        fresh = get_pdf_worker_pool()
        return fresh.submit(fn, *args, **kwargs)


async def run_pdf_task_async(
    fn: Callable[..., T],
    *args: Any,
    timeout: Optional[float] = None,
) -> T:
    """Await a top-level picklable PDF function off the FastAPI event loop and CPython GIL."""
    loop = asyncio.get_running_loop()
    pool = get_pdf_worker_pool()
    try:
        coro = loop.run_in_executor(pool, fn, *args)
        if timeout is not None and timeout > 0:
            return await asyncio.wait_for(coro, timeout=timeout)
        return await coro
    except BrokenProcessPool:
        logger.warning('PDF worker pool crashed (BrokenProcessPool); resetting pool for retry.')
        _reset_pool_if_broken(pool)
        fresh = get_pdf_worker_pool()
        coro = loop.run_in_executor(fresh, fn, *args)
        if timeout is not None and timeout > 0:
            return await asyncio.wait_for(coro, timeout=timeout)
        return await coro


def shutdown_pdf_worker_pool() -> None:
    global _executor
    with _pool_lock:
        pool = _executor
        _executor = None
    if pool is not None:
        try:
            pool.shutdown(wait=False, cancel_futures=True)
        except Exception as exc:
            logger.debug('PDF worker pool shutdown warning: %s', exc)
