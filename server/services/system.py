import ctypes
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import Field
from ..db.connection import get_data_dir, get_default_db_path
from ..models import StrictBase
from .db_ops import get_backups_dir
from .pdf_cache import get_default_pdf_dir

PerformanceProfile = Literal['eco', 'balanced', 'max']


class PerformanceProfileConfig(StrictBase):
    profile: PerformanceProfile
    label: str
    parse_workers: int
    min_free_ram_pct: float
    low_priority: bool
    description: str


class HardwareInfo(StrictBase):
    cpu_logical: int
    cpu_physical: int
    total_ram_gb: float
    free_ram_gb: float
    free_ram_pct: float
    has_gpu: bool
    gpu_name: Optional[str] = None
    vram_total_mb: Optional[int] = None


class StorageInfo(StrictBase):
    data_dir: str
    db_path: str
    db_size_bytes: int
    db_size_mb: float
    pdfs_dir: str
    pdfs_count: int
    pdfs_size_bytes: int
    pdfs_size_mb: float
    backups_dir: str
    backups_count: int
    free_disk_gb: float
    free_disk_mb: float


class SystemStatusResponse(StrictBase):
    hardware: HardwareInfo
    performance_profile: PerformanceProfile
    parse_workers: int
    offline_mode: bool = True
    profiles: List[PerformanceProfileConfig] = Field(default_factory=list)
    storage: StorageInfo


PROFILE_CONFIGS: Dict[PerformanceProfile, PerformanceProfileConfig] = {
    'eco': PerformanceProfileConfig(
        profile='eco',
        label='Eco',
        parse_workers=1,
        min_free_ram_pct=20.0,
        low_priority=True,
        description='1 parsing worker, low process priority, pauses if free RAM < 20%.',
    ),
    'balanced': PerformanceProfileConfig(
        profile='balanced',
        label='Balanced (Default)',
        parse_workers=2,
        min_free_ram_pct=15.0,
        low_priority=False,
        description='2 parsing workers, standard priority, pauses if free RAM < 15%.',
    ),
    'max': PerformanceProfileConfig(
        profile='max',
        label='Max',
        parse_workers=4,
        min_free_ram_pct=10.0,
        low_priority=False,
        description='4 parsing workers, high throughput, pauses if free RAM < 10%.',
    ),
}


class _MemoryStatusEx(ctypes.Structure):
    _fields_ = [
        ('dwLength', ctypes.c_ulong),
        ('dwMemoryLoad', ctypes.c_ulong),
        ('ullTotalPhys', ctypes.c_ulonglong),
        ('ullAvailPhys', ctypes.c_ulonglong),
        ('ullTotalPageFile', ctypes.c_ulonglong),
        ('ullAvailPageFile', ctypes.c_ulonglong),
        ('ullTotalVirtual', ctypes.c_ulonglong),
        ('ullAvailVirtual', ctypes.c_ulonglong),
        ('sullAvailExtendedVirtual', ctypes.c_ulonglong),
    ]


def _read_ram_stats() -> Tuple[float, float, float]:
    if os.name == 'nt':
        try:
            mem = _MemoryStatusEx(dwLength=ctypes.sizeof(_MemoryStatusEx))
            ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
            if ok and mem.ullTotalPhys > 0:
                total_gb = round(mem.ullTotalPhys / (1024 ** 3), 2)
                free_gb = round(mem.ullAvailPhys / (1024 ** 3), 2)
                free_pct = round(mem.ullAvailPhys / mem.ullTotalPhys * 100.0, 1)
                return total_gb, free_gb, free_pct
        except Exception:
            pass
    elif hasattr(os, 'sysconf'):
        try:
            page_sz = os.sysconf('SC_PAGE_SIZE')
            total_pages = os.sysconf('SC_PHYS_PAGES')
            avail_pages = os.sysconf('SC_AVPHYS_PAGES')
            total_b = page_sz * total_pages
            avail_b = page_sz * avail_pages
            if total_b > 0:
                return (
                    round(total_b / (1024 ** 3), 2),
                    round(avail_b / (1024 ** 3), 2),
                    round(avail_b / total_b * 100.0, 1),
                )
        except Exception:
            pass
    return 0.0, 0.0, 100.0


def _read_gpu_stats() -> Tuple[bool, Optional[str], Optional[int]]:
    try:
        proc = subprocess.run(
            [
                'nvidia-smi',
                '--query-gpu=name,memory.total',
                '--format=csv,noheader,nounits',
            ],
            capture_output=True,
            text=True,
            timeout=3.0,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return False, None, None
        first = proc.stdout.strip().splitlines()[0]
        parts = [p.strip() for p in first.split(',')]
        if len(parts) < 2:
            return False, None, None
        return True, parts[0], int(float(parts[1]))
    except Exception:
        return False, None, None


def get_hardware_info() -> HardwareInfo:
    cpu_logical = os.cpu_count() or 4
    cpu_physical = max(1, cpu_logical // 2) if cpu_logical >= 2 else 1
    total_gb, free_gb, free_pct = _read_ram_stats()
    has_gpu, gpu_name, v_tot = _read_gpu_stats()
    return HardwareInfo(
        cpu_logical=cpu_logical,
        cpu_physical=cpu_physical,
        total_ram_gb=total_gb,
        free_ram_gb=free_gb,
        free_ram_pct=free_pct,
        has_gpu=has_gpu,
        gpu_name=gpu_name,
        vram_total_mb=v_tot,
    )


def get_storage_info() -> StorageInfo:
    data_dir = get_data_dir()
    db_path = Path(get_default_db_path())
    pdfs_dir = get_default_pdf_dir()
    backups_dir = get_backups_dir()

    db_bytes = 0
    for suffix in ('', '-wal', '-shm'):
        p = Path(str(db_path) + suffix)
        if p.exists() and p.is_file():
            db_bytes += p.stat().st_size

    pdf_count = 0
    pdf_bytes = 0
    if pdfs_dir.exists():
        for root, _, files in os.walk(pdfs_dir):
            for fn in files:
                if fn.lower().endswith('.pdf'):
                    pdf_count += 1
                    try:
                        pdf_bytes += (Path(root) / fn).stat().st_size
                    except OSError:
                        pass

    backups_count = 0
    if backups_dir.exists():
        backups_count = sum(
            1
            for f in backups_dir.iterdir()
            if f.is_file() and f.name.startswith('cse-analyst-') and f.name.endswith('.db')
        )

    usage_target = data_dir if data_dir.exists() else Path.cwd()
    disk = shutil.disk_usage(usage_target)
    return StorageInfo(
        data_dir=str(data_dir),
        db_path=str(db_path),
        db_size_bytes=db_bytes,
        db_size_mb=round(db_bytes / (1024.0 * 1024.0), 2),
        pdfs_dir=str(pdfs_dir),
        pdfs_count=pdf_count,
        pdfs_size_bytes=pdf_bytes,
        pdfs_size_mb=round(pdf_bytes / (1024.0 * 1024.0), 2),
        backups_dir=str(backups_dir),
        backups_count=backups_count,
        free_disk_gb=round(disk.free / (1024.0 ** 3), 2),
        free_disk_mb=round(disk.free / (1024.0 * 1024.0), 1),
    )


def build_system_status(profile: PerformanceProfile, offline_mode: bool = True) -> SystemStatusResponse:
    cfg = PROFILE_CONFIGS.get(profile, PROFILE_CONFIGS['balanced'])
    return SystemStatusResponse(
        hardware=get_hardware_info(),
        performance_profile=cfg.profile,
        parse_workers=cfg.parse_workers,
        offline_mode=offline_mode,
        profiles=[PROFILE_CONFIGS['eco'], PROFILE_CONFIGS['balanced'], PROFILE_CONFIGS['max']],
        storage=get_storage_info(),
    )
