"""Feriados y demás días no hábiles (Finanzas → Feriados).

El rulo trata un feriado como un día de fin de semana: no capturan las
billeteras de días hábiles, sí las de fin de semana (Nx), y los pagos que
esperan al próximo día hábil lo esperan también (ver domain.opera_el_dia y
domain.es_habil). Los fines de semana ya son no hábiles: no hace falta
cargarlos.
"""

import calendar
from datetime import date, timedelta

from flask import Blueprint, flash, redirect, render_template, request, url_for

from . import db
from .domain import MESES_NOMBRE, WEEKEND

bp = Blueprint("feriados", __name__, url_prefix="/feriados")

DIAS_CORTOS = ("L", "M", "M", "J", "V", "S", "D")
MAX_DIAS_RANGO = 60


def _mes_pedido() -> date:
    """Primer día del mes a mostrar (?mes=2026-12), o el de hoy."""
    try:
        anio, mes = (int(x) for x in (request.values.get("mes") or "").split("-"))
        return date(anio, mes, 1)
    except ValueError:
        return date.today().replace(day=1)


def _volver(primero: date):
    return redirect(url_for("feriados.inicio", mes=f"{primero:%Y-%m}"))


@bp.route("/")
def inicio():
    hoy = date.today()
    primero = _mes_pedido()
    feriados = db.get_feriados(db.get_db())
    _, n_dias = calendar.monthrange(primero.year, primero.month)
    celdas = [None] * primero.weekday()
    for n in range(1, n_dias + 1):
        d = primero.replace(day=n)
        celdas.append({
            "fecha": d,
            "finde": d.weekday() in WEEKEND,
            "feriado": d in feriados,
            "descripcion": feriados.get(d, ""),
        })
    anterior = (primero - timedelta(days=1)).replace(day=1)
    siguiente = primero + timedelta(days=n_dias)
    proximos = [(f, desc) for f, desc in feriados.items() if f >= hoy]
    pasados = [(f, desc) for f, desc in feriados.items() if f < hoy][-10:][::-1]
    return render_template(
        "feriados.html",
        hoy=hoy,
        primero=primero,
        nombre_mes=f"{MESES_NOMBRE[primero.month - 1].capitalize()} {primero.year}",
        anterior=anterior,
        siguiente=siguiente,
        dias_cortos=DIAS_CORTOS,
        celdas=celdas,
        proximos=proximos,
        pasados=pasados,
    )


@bp.route("/alternar", methods=["POST"])
def alternar():
    """Marca o desmarca un día suelto desde el calendario."""
    primero = _mes_pedido()
    try:
        fecha = date.fromisoformat(request.form.get("fecha", ""))
    except ValueError:
        flash("Fecha inválida.", "error")
        return _volver(primero)
    conn = db.get_db()
    if fecha in db.get_feriados(conn):
        db.quitar_feriados(conn, [fecha])
        flash(f"El {fecha:%d/%m/%Y} vuelve a ser día hábil.", "success")
    elif fecha.weekday() in WEEKEND:
        flash("Sábados y domingos ya cuentan como días no hábiles.", "error")
    else:
        db.agregar_feriados(conn, [fecha], request.form.get("descripcion", "").strip()[:80])
        flash(f"El {fecha:%d/%m/%Y} quedó como feriado.", "success")
    return _volver(primero)


@bp.route("/agregar", methods=["POST"])
def agregar():
    """Un feriado o un rango (ej. del 23 al 28): se guardan los días de lunes
    a viernes del rango, porque el fin de semana ya es no hábil."""
    try:
        desde = date.fromisoformat(request.form.get("desde", ""))
        hasta = date.fromisoformat(request.form.get("hasta") or request.form.get("desde", ""))
    except ValueError:
        flash("Fecha inválida.", "error")
        return redirect(url_for("feriados.inicio"))
    if hasta < desde:
        desde, hasta = hasta, desde
    if (hasta - desde).days >= MAX_DIAS_RANGO:
        flash(f"El rango puede tener hasta {MAX_DIAS_RANGO} días.", "error")
        return _volver(desde.replace(day=1))
    dias = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    habiles = [d for d in dias if d.weekday() not in WEEKEND]
    if not habiles:
        flash("Ese rango es solo fin de semana: ya cuenta como no hábil.", "error")
        return _volver(desde.replace(day=1))
    db.agregar_feriados(db.get_db(), habiles, request.form.get("descripcion", "").strip()[:80])
    texto = f"el {desde:%d/%m}" if desde == hasta else f"del {desde:%d/%m} al {hasta:%d/%m}"
    flash(f"Feriado {texto}: {len(habiles)} día(s) hábil(es) pasan a no hábiles.", "success")
    return _volver(desde.replace(day=1))


@bp.route("/quitar", methods=["POST"])
def quitar():
    try:
        fecha = date.fromisoformat(request.form.get("fecha", ""))
    except ValueError:
        flash("Fecha inválida.", "error")
        return redirect(url_for("feriados.inicio"))
    db.quitar_feriados(db.get_db(), [fecha])
    flash(f"El {fecha:%d/%m/%Y} vuelve a ser día hábil.", "success")
    return _volver(_mes_pedido())
