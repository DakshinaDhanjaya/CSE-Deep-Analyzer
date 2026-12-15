from fastapi import APIRouter
from ..services.ingestion_queue import get_ingestion_status

router = APIRouter(prefix='/api/ingestion')


@router.get('/status')
async def ingestion_status():
    return get_ingestion_status()
