import asyncio
from fastapi import APIRouter

from ..services.data_audit import run_data_quality_audit

router = APIRouter(prefix='/api/audit', tags=['audit'])


@router.get('/data-quality')
async def get_data_quality_audit():
    return await asyncio.to_thread(run_data_quality_audit)
