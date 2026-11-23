from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Meta(BaseModel):
    operador: Literal[">=", "<="]
    valor: float
    unidad: str
    texto: str | None = None


class Punto(BaseModel):
    inicio: datetime
    fin: datetime
    valor: float | None
    numerador: float | None = None
    denominador: float | None = None
    cumple: bool | None
    parcial: bool = False


class KpiDefinicion(BaseModel):
    codigo: str
    nombre: str
    rol: str
    ambito: Literal["clinica", "veterinario"]
    periodo: Literal["diario", "semanal", "mensual", "trimestral"]
    meta: Meta
    descripcion: str | None = None
    formula: str
    fuentes: str | None = None


class KpiResumen(KpiDefinicion):
    actual: Punto | None
    anterior: Punto | None
    variacion: float | None
    tendencia: Literal["mejora", "empeora", "igual"] | None


class VeterinarioRef(BaseModel):
    id: int
    nombre: str
    activo: bool


class Ejecucion(BaseModel):
    id: str
    inicio: datetime
    fin: datetime | None
    estado: str
    origen: str | None = None
    kpis: int
    resultados: int
    errores: list[dict] = []


class Totales(BaseModel):
    kpis: int
    medidos: int
    cumplen: int
    no_cumplen: int
    sin_datos: int
    porcentaje_cumplimiento: float | None


class ResumenOut(BaseModel):
    veterinario: VeterinarioRef | None
    puede_ver_todos: bool
    puede_actualizar: bool
    ultima_ejecucion: Ejecucion | None
    totales: Totales
    kpis: list[KpiResumen]


class SerieOut(BaseModel):
    kpi: KpiDefinicion
    veterinario: VeterinarioRef | None
    puntos: list[Punto]


class ComparativoFila(VeterinarioRef):
    valor: float | None
    numerador: float | None = None
    denominador: float | None = None
    cumple: bool | None


class ComparativoOut(BaseModel):
    kpi: KpiDefinicion
    inicio: datetime | None
    fin: datetime | None
    parcial: bool
    veterinarios: list[ComparativoFila]
