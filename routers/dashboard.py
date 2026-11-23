from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from core.database import get_db
from core.deps import require_permiso
from schemas.dashboard import ComparativoOut, Ejecucion, KpiDefinicion, ResumenOut, SerieOut
from services import dashboard_service as servicio

router = APIRouter(prefix="/dashboard", tags=["Dashboard de KPIs"])

MODULO = servicio.MODULO


@router.get("/resumen", response_model=ResumenOut)
def resumen(veterinario_id: int | None = None, db: Session = Depends(get_db),
            sesion: dict = Depends(require_permiso(MODULO, "LEER"))):
    return servicio.resumen(db, sesion, veterinario_id)


@router.get("/kpis", response_model=list[KpiDefinicion])
def catalogo(db: Session = Depends(get_db), sesion: dict = Depends(require_permiso(MODULO, "LEER"))):
    return servicio.catalogo(db, sesion)


@router.get("/kpis/{codigo}/serie", response_model=SerieOut)
def serie(codigo: str, veterinario_id: int | None = None, desde: date | None = None, hasta: date | None = None,
          limite: int = Query(12, ge=1, le=200), db: Session = Depends(get_db),
          sesion: dict = Depends(require_permiso(MODULO, "LEER"))):
    return servicio.serie(db, sesion, codigo, veterinario_id, desde, hasta, limite)


@router.get("/kpis/{codigo}/comparativo", response_model=ComparativoOut)
def comparativo(codigo: str, inicio: date | None = None, db: Session = Depends(get_db),
                sesion: dict = Depends(require_permiso(MODULO, "LEER"))):
    return servicio.comparativo(db, sesion, codigo, inicio)


@router.get("/ejecuciones", response_model=list[Ejecucion],
            dependencies=[Depends(require_permiso(MODULO, "ACTUALIZAR"))])
def ejecuciones(limite: int = Query(10, ge=1, le=100)):
    return servicio.ejecuciones(limite)


@router.post("/actualizar", response_model=Ejecucion, dependencies=[Depends(require_permiso(MODULO, "ACTUALIZAR"))])
def actualizar():
    return servicio.actualizar()
