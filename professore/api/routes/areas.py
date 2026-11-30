"""Aree tematiche: raggruppamento organizzativo delle materie in sidebar."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from professore.db import get_db
from professore.models import ThemeArea
from professore.schemas import AreaCreate, AreaOut

router = APIRouter(prefix="/areas", tags=["aree"])


@router.post("", response_model=AreaOut, status_code=201)
def create_area(payload: AreaCreate, db: Session = Depends(get_db)) -> ThemeArea:
    area = ThemeArea(name=payload.name)
    db.add(area)
    db.commit()
    return area


@router.get("", response_model=list[AreaOut])
def list_areas(db: Session = Depends(get_db)) -> list[ThemeArea]:
    return db.execute(select(ThemeArea).order_by(ThemeArea.order_index, ThemeArea.name)).scalars().all()


@router.delete("/{area_id}", status_code=204, response_model=None)
def delete_area(area_id: uuid.UUID, db: Session = Depends(get_db)) -> None:
    area = db.get(ThemeArea, area_id)
    if area is None:
        raise HTTPException(404, "Area inesistente")
    # Le materie figlie tornano area_id=NULL via ondelete="SET NULL".
    db.delete(area)
    db.commit()
