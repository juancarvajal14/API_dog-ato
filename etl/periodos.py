from dataclasses import dataclass
from datetime import date, datetime, time, timedelta


@dataclass(frozen=True)
class Periodo:
    tipo: str
    inicio: datetime
    fin: datetime


def _inicio(tipo: str, dia: date) -> date:
    if tipo == "diario":
        return dia
    if tipo == "semanal":
        return dia - timedelta(days=dia.weekday())
    if tipo == "mensual":
        return dia.replace(day=1)
    if tipo == "trimestral":
        return date(dia.year, 3 * ((dia.month - 1) // 3) + 1, 1)
    raise ValueError(f"Periodo desconocido: {tipo}")


def _siguiente(tipo: str, inicio: date) -> date:
    if tipo == "diario":
        return inicio + timedelta(days=1)
    if tipo == "semanal":
        return inicio + timedelta(days=7)
    meses = 1 if tipo == "mensual" else 3
    m = inicio.month - 1 + meses
    return date(inicio.year + m // 12, m % 12 + 1, 1)


def _crear(tipo: str, inicio: date) -> Periodo:
    return Periodo(tipo, datetime.combine(inicio, time.min), datetime.combine(_siguiente(tipo, inicio), time.min))


def periodo_de(tipo: str, dia: date) -> Periodo:
    return _crear(tipo, _inicio(tipo, dia))


def periodos(tipo: str, desde: date, hasta: date) -> list[Periodo]:
    resultado, inicio = [], _inicio(tipo, desde)
    while inicio <= hasta:
        resultado.append(_crear(tipo, inicio))
        inicio = _siguiente(tipo, inicio)
    return resultado
