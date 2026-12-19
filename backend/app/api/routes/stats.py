from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.services import stats_service

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get("/overview")
def overview(db: Session = Depends(get_db)) -> dict:
    return stats_service.overview(db)


@router.get("/analytics")
def analytics(days: int = Query(30, ge=7, le=180), db: Session = Depends(get_db)) -> dict:
    return stats_service.analytics(db, days)
