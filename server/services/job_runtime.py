"""Unified cooperative job control, cancellation tokens, and shared resource governor.

Coordinates concurrent overnight background pipelines (Report Downloader,
Deterministic PDF Extraction, and Tier-3 AI Recovery) without starving CPU,
RAM, rate limits, or blocking the FastAPI event loop.
"""
from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Literal, Optional, Tuple

logger = logging.getLogger(__name__)

JobState = Literal[
    'idle',
    'running',
    'pausing',
    'paused',
    'stopping',
    'stopped',
    'completed',
    'failed',
]

# Shared resource semaphores (configurable via environment variables)
CSE_DOWNLOAD_LIMIT = max(1, min(6, int(os.environ.get('CSE_DOWNLOAD_CONCURRENCY', '3'))))
PDF_EXTRACT_LIMIT = max(1, min(4, int(os.environ.get('PDF_EXTRACT_CONCURRENCY', '2'))))
AI_RECOVERY_LIMIT = max(1, min(5, int(os.environ.get('AI_RECOVERY_CONCURRENCY', '2'))))

CSE_DOWNLOAD_SEM = threading.BoundedSemaphore(CSE_DOWNLOAD_LIMIT)
PDF_EXTRACT_SEM = threading.BoundedSemaphore(PDF_EXTRACT_LIMIT)
AI_RECOVERY_SEM = threading.BoundedSemaphore(AI_RECOVERY_LIMIT)

# Per-event-loop async semaphore cache for async downloader coroutines
_async_dl_sems: Dict[int, asyncio.Semaphore] = {}


def get_async_download_semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    lid = id(loop)
    sem = _async_dl_sems.get(lid)
    if sem is None:
        sem = asyncio.Semaphore(CSE_DOWNLOAD_LIMIT)
        _async_dl_sems[lid] = sem
    return sem


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


class JobControl:
    """Thread-safe cooperative pause/resume/stop token with interruptible sleep."""

    def __init__(
        self,
        name: str,
        *,
        stop_event: Optional[threading.Event] = None,
        pause_event: Optional[threading.Event] = None,
    ) -> None:
        self.name = name
        self._lock = threading.Lock()
        self.stop_event: threading.Event = stop_event if stop_event is not None else threading.Event()
        self.pause_event: threading.Event = pause_event if pause_event is not None else threading.Event()
        self._resume_event = threading.Event()
        if not self.pause_event.is_set():
            self._resume_event.set()
        self._state: JobState = 'idle'
        self._pause_reason: Optional[str] = None
        self._updated_at: str = _utc_now()

    def reset(self, state: JobState = 'running') -> None:
        self.stop_event.clear()
        self.pause_event.clear()
        self._resume_event.set()
        with self._lock:
            self._state = state
            self._pause_reason = None
            self._updated_at = _utc_now()

    @property
    def state(self) -> JobState:
        with self._lock:
            return self._state

    @property
    def pause_reason(self) -> Optional[str]:
        with self._lock:
            return self._pause_reason

    def is_stopped(self) -> bool:
        return self.stop_event.is_set()

    def is_paused(self) -> bool:
        return self.pause_event.is_set() and not self.stop_event.is_set()

    def request_pause(self, reason: str = 'manual') -> None:
        if self.stop_event.is_set():
            return
        self.pause_event.set()
        self._resume_event.clear()
        with self._lock:
            self._state = 'paused'
            self._pause_reason = reason
            self._updated_at = _utc_now()

    def request_pausing(self, reason: str = 'manual') -> None:
        if self.stop_event.is_set():
            return
        self.pause_event.set()
        self._resume_event.clear()
        with self._lock:
            self._state = 'pausing'
            self._pause_reason = reason
            self._updated_at = _utc_now()

    def request_resume(self) -> None:
        if self.stop_event.is_set():
            return
        self.pause_event.clear()
        self._resume_event.set()
        with self._lock:
            self._state = 'running'
            self._pause_reason = None
            self._updated_at = _utc_now()

    def request_stop(self) -> None:
        self.stop_event.set()
        self.pause_event.clear()
        # Immediately wake any thread blocked inside wait_if_paused()
        self._resume_event.set()
        with self._lock:
            if self._state not in ('stopped', 'completed', 'failed'):
                self._state = 'stopping'
            self._pause_reason = None
            self._updated_at = _utc_now()

    def mark_stopped(self) -> None:
        self.stop_event.set()
        self.pause_event.clear()
        self._resume_event.set()
        with self._lock:
            self._state = 'stopped'
            self._pause_reason = None
            self._updated_at = _utc_now()

    def mark_completed(self) -> None:
        with self._lock:
            self._state = 'completed'
            self._pause_reason = None
            self._updated_at = _utc_now()

    def mark_failed(self, reason: Optional[str] = None) -> None:
        with self._lock:
            self._state = 'failed'
            self._pause_reason = reason
            self._updated_at = _utc_now()

    def wait_if_paused(self, poll_sec: float = 0.2) -> bool:
        """Block while paused; returns False immediately if stop is requested."""
        while self.pause_event.is_set():
            if self.stop_event.is_set():
                return False
            self._resume_event.wait(timeout=max(0.02, poll_sec))
        return not self.stop_event.is_set()

    def interruptible_sleep(self, seconds: float) -> bool:
        """Sleep up to `seconds`; returns True if interrupted early by request_stop()."""
        if seconds <= 0:
            return self.stop_event.is_set()
        return self.stop_event.wait(timeout=seconds)

    async def interruptible_async_sleep(
        self,
        seconds: float,
        *,
        step_sec: float = 0.1,
        extra_check: Optional[Callable[[], bool]] = None,
    ) -> bool:
        """Async cooperative sleep; returns True if interrupted by stop or extra_check()."""
        deadline = time.monotonic() + max(0.0, seconds)
        while True:
            if self.stop_event.is_set() or (extra_check is not None and extra_check()):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(step_sec, remaining))

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'name': self.name,
                'state': self._state,
                'paused': self.pause_event.is_set(),
                'stop_requested': self.stop_event.is_set(),
                'pause_reason': self._pause_reason,
                'updated_at': self._updated_at,
            }


# Global registry for clean FastAPI lifespan shutdown
_registry_lock = threading.Lock()
_active_jobs: Dict[str, Tuple[JobControl, Optional[threading.Thread]]] = {}


def register_job(
    name: str,
    control: JobControl,
    thread: Optional[threading.Thread] = None,
) -> None:
    with _registry_lock:
        _active_jobs[name] = (control, thread)


def unregister_job(name: str) -> None:
    with _registry_lock:
        _active_jobs.pop(name, None)


def get_registered_jobs() -> Dict[str, Dict[str, Any]]:
    with _registry_lock:
        return {name: ctrl.snapshot() for name, (ctrl, _t) in _active_jobs.items()}


def stop_all_jobs(timeout_sec: float = 5.0) -> int:
    """Signal request_stop() on all registered background jobs and join briefly."""
    with _registry_lock:
        entries = list(_active_jobs.items())
    if not entries:
        return 0
    for name, (ctrl, _thr) in entries:
        try:
            logger.info('Shutdown: requesting stop for background job %s', name)
            ctrl.request_stop()
        except Exception as exc:
            logger.debug('Shutdown stop signal error for %s: %s', name, exc)

    deadline = time.monotonic() + max(0.1, timeout_sec)
    for name, (_ctrl, thr) in entries:
        if thr is not None and thr.is_alive():
            rem = max(0.05, deadline - time.monotonic())
            thr.join(timeout=rem)
            if thr.is_alive():
                logger.warning('Shutdown: worker %s did not exit within %.1fs', name, timeout_sec)
    return len(entries)
