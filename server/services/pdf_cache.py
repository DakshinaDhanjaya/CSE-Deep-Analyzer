import asyncio
import re
import time
from pathlib import Path
from typing import Optional, Tuple
import httpx
from ..db.connection import get_data_dir

CSE_CDN_BASE = 'https://cdn.cse.lk'
_last_download_at = 0.0
_download_lock = asyncio.Lock()


def get_default_pdf_dir() -> Path:
    return get_data_dir() / 'pdfs'


def get_pdf_cache_path(report_path: str, cache_dir: Optional[Path] = None) -> Path:
    target_dir = cache_dir or get_default_pdf_dir()
    cleaned = re.sub(r'[^a-zA-Z0-9._/-]', '_', report_path.lstrip('/'))
    flat_name = cleaned.replace('/', '__')
    return target_dir / flat_name


def is_valid_pdf_buffer(buf: bytes) -> bool:
    return bool(buf) and len(buf) >= 100 and buf[:5] == b'%PDF-'


async def download_pdf_cached(
    report_path: str,
    cache_dir: Optional[Path] = None,
    min_delay_ms: int = 1500,
) -> Tuple[str, bytes, bool]:
    global _last_download_at
    target_dir = cache_dir or get_default_pdf_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    local_path = get_pdf_cache_path(report_path, target_dir)
    if local_path.exists():
        existing = local_path.read_bytes()
        if is_valid_pdf_buffer(existing):
            return str(local_path), existing, True
        local_path.unlink(missing_ok=True)

    normalized_rel = report_path.lstrip('/')
    url = f'{CSE_CDN_BASE}/{normalized_rel}'
    min_delay_sec = max(0.0, min_delay_ms / 1000.0)

    last_err: Optional[Exception] = None
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        for attempt in range(3):
            try:
                async with _download_lock:
                    now = time.monotonic()
                    elapsed = now - _last_download_at
                    if _last_download_at > 0 and elapsed < min_delay_sec:
                        await asyncio.sleep(min_delay_sec - elapsed)
                    _last_download_at = time.monotonic()

                resp = await client.get(
                    url,
                    headers={
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
                        'Accept': 'application/pdf,*/*',
                        'Referer': 'https://www.cse.lk/',
                    },
                )
                if resp.status_code == 429 or resp.status_code >= 500:
                    raise RuntimeError(f'CDN HTTP {resp.status_code}')
                if resp.status_code >= 400:
                    raise ValueError(f'CDN HTTP {resp.status_code} for {normalized_rel}')

                data = resp.content
                if not is_valid_pdf_buffer(data):
                    raise ValueError(f'Downloaded file is not a valid PDF ({normalized_rel})')

                local_path.write_bytes(data)
                return str(local_path), data, False
            except ValueError:
                raise
            except Exception as err:
                last_err = err
                if attempt < 2:
                    await asyncio.sleep((2 ** attempt) * 1.5)

    raise last_err if last_err is not None else RuntimeError('PDF download failed')
