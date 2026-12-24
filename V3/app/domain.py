from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

WEEKDAYS = (0, 1, 2, 3, 4)  # lunes a viernes
WEEKEND = (5, 6)  # sabado y domingo

# Feriados (y demás días no hábiles que no son fin de semana). Los carga la
# app desde la base en cada pedido (`definir_feriados`): son los mismos para
# toda la app, así que no hace falta pasarlos por cada función.
_feriados: frozenset[date] = frozenset()


def definir_feriados(fechas) -> None:
    global _feriados
    _feriados = frozenset(fechas)


def es_feriado(dia: date) -> bool:
    return dia in _feriados


def es_habil(dia: date) -> bool:
    """Lunes a viernes que no es feriado."""
    return dia.weekday() in WEEKDAYS and dia not in _feriados


def tipo_de_dia(dia: date) -> str:
    """'habil', 'feriado' o 'finde' (un feriado en sábado o domingo cuenta como feriado)."""
    if dia in _feriados:
        return "feriado"
    return "habil" if dia.weekday() in WEEKDAYS else "finde"


@dataclass(frozen=True)
class Wallet:
    id: str
    name: str
    capture_time: str  # "HH:MM"
    payout_time: str  # "HH:MM": acreditación del rendimiento del día anterior
    active_weekdays: tuple[int, ...]
    default_tna: float  # porcentaje, ej. 18.44
    bundles_weekend_payout: bool = False  # True: banca tradicional, no procesa pagos sábado/domingo
    activo: bool = True  # False: se excluye por completo de la simulación
    monto_minimo: float = 0.0  # por debajo de esto, no genera rendimiento
    monto_maximo: float | None = None  # por encima de esto, el excedente no genera rendimiento (None = sin techo)
    reparto_socio_id: str | None = None  # id de la billetera que recibe el excedente del split
    reparto_umbral: float | None = None  # monto que esta billetera se queda para sí en el split
    reparto_hora: str | None = None  # "HH:MM": hora del split (sábado) y del merge (lunes)


DEFAULT_WALLETS = [
    Wallet(
        "uala", "UALA", "09:00", "19:00", WEEKDAYS, 18.44,
        bundles_weekend_payout=True, monto_minimo=10_000,
    ),
    Wallet("montemar", "Montemar Pay", "16:00", "15:00", WEEKDAYS, 19.0, bundles_weekend_payout=True),
    Wallet(
        "mercadopago", "MercadoPago", "17:20", "02:00", (4,), 17.0,
        bundles_weekend_payout=True,  # solo viernes: acumula 3 días de rendimiento el lunes
    ),
    Wallet("galicia", "Galicia", "22:00", "19:00", WEEKDAYS, 15.7, bundles_weekend_payout=True),
    Wallet("new_wallet", "Banco Ciudad", "09:00", "19:00", WEEKDAYS, 0.0, bundles_weekend_payout=True),
    Wallet(
        "nx", "Nx", "22:00", "08:00", WEEKEND, 18.0, bundles_weekend_payout=False,
        monto_maximo=1_000_000,
    ),
    Wallet("personal_pay", "Personal Pay", "22:00", "08:00", WEEKDAYS, 17.8, bundles_weekend_payout=True),
]


def opera_el_dia(wallet: Wallet, dia: date) -> bool:
    """Si la billetera captura ese día. Un feriado es como un fin de semana:
    no operan las billeteras de días hábiles y sí las de fin de semana (Nx)."""
    if dia in _feriados:
        return any(d in WEEKEND for d in wallet.active_weekdays)
    return dia.weekday() in wallet.active_weekdays


def daily_yield(amount: float, tna_percent: float) -> float:
    return amount * (tna_percent / 100) / 365


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


@dataclass
class CaptureEvent:
    wallet_id: str
    wallet_name: str
    timestamp: datetime
    monto_capturado: float
    tna: float
    rendimiento: float
    dias_acumulados: int = 1  # >1 cuando el pago se acumula por fin de semana (ej. viernes: 3)
    limitado: bool = False  # True si el piso/techo de la billetera alteró el cálculo


@dataclass(frozen=True)
class MovimientoRecurrente:
    """Definición de un egreso o ingreso etiquetado, cargada por el usuario.

    Si `recurrente` es True, se aplica todos los meses en `dia_mes`. Por
    default `dia_mes` es un día calendario (1-31; si el mes no lo tiene, se
    aplica el último día del mes). Si `dia_habil` es True, en cambio,
    `dia_mes` cuenta días hábiles (lunes a viernes) desde el 1ro del mes —
    útil para sueldos que se acreditan, por ejemplo, el "5to día hábil".

    Si `recurrente` es False, es puntual y se aplica una única vez en `fecha`.
    Si es recurrente, `fecha` es opcional y marca desde cuándo corre (ej. una
    cuota que arranca en noviembre): no hay ocurrencias anteriores a ella.

    `categoria` es una clasificación libre y opcional (ej. "Vivienda",
    "Servicios") usada solo para agrupar en reportes — no afecta el cálculo.

    `aumento_pct`, `aumento_inicio` y `aumento_periodo_meses` permiten estimar
    incrementos periódicos (ej. ajuste cuatrimestral de alquiler, o un aumento
    de sueldo cada 3 meses): a partir de `aumento_inicio`, cada
    `aumento_periodo_meses` completos transcurridos multiplica `monto` por
    (1 + aumento_pct/100), de forma compuesta. Sin efecto si `aumento_pct` es
    0 o `aumento_inicio` es None.

    `ajustes` registra el % real de períodos puntuales, como pares
    (primer día del mes del ajuste, pct) — ej. el alquiler se ajustó 7,8% en
    febrero según IPC. Cada período con ajuste real usa ese % en lugar de
    `aumento_pct`, que queda como estimación para los períodos sin dato.

    `moneda` es "ARS" o "USD": `monto` está expresado en esa moneda y
    `cotizacion` (pesos por unidad, la resuelve la capa de datos) lo pasa a
    pesos para todos los cálculos.

    `hasta` (solo recurrentes) es la última fecha en que corre, ej. la última
    cuota; None = sin fin.

    `pagos` registra lo que realmente se pagó/cobró en ocurrencias puntuales,
    como pares (fecha de la ocurrencia, monto en pesos): esa ocurrencia usa el
    monto real en vez del estimado (y una cuota en dólares queda fija a la
    cotización de ese día). `pagos_aguinaldo` es lo mismo para el aguinaldo.

    `aguinaldo` (ingresos recurrentes, ej. sueldo) genera medio aguinaldo por
    semestre: 50% del mayor monto cobrado en el semestre. 0 = no; 1 = se
    cobra el 30/06 y el 18/12; 2 = se cobra con el sueldo de julio y enero.
    `aguinaldo_negro_pct` (0-100) parte ese aguinaldo en dos: esa porción
    como "Aguinaldo negro" y el resto como "Aguinaldo blanco", cada uno con
    sus propios cobros reales (`pagos_aguinaldo` / `pagos_aguinaldo_negro`).
    """

    etiqueta: str
    monto: float
    recurrente: bool
    fecha: date | None = None
    dia_mes: int | None = None
    dia_habil: bool = False
    categoria: str = ""
    aumento_pct: float = 0.0
    aumento_inicio: date | None = None
    aumento_periodo_meses: int = 4
    ajustes: tuple[tuple[date, float], ...] = ()
    moneda: str = "ARS"
    cotizacion: float = 1.0
    hasta: date | None = None
    aguinaldo: int = 0
    aguinaldo_negro_pct: float = 0.0
    pagos: tuple[tuple[date, float], ...] = ()
    pagos_aguinaldo: tuple[tuple[date, float], ...] = ()
    pagos_aguinaldo_negro: tuple[tuple[date, float], ...] = ()
    # Ingresos (ej. sueldo): el estimado de un mes parte del último cobro real
    # registrado. Los gastos no, porque varían con el consumo (gas, luz).
    parte_del_ultimo_real: bool = False

    @property
    def monto_en_pesos(self) -> float:
        return self.monto * self.cotizacion


@dataclass
class Movimiento:
    etiqueta: str
    monto: float
    categoria: str = ""


@dataclass
class DaySummary:
    date: date
    captures: list[CaptureEvent] = field(default_factory=list)
    rendimiento_generado: float = 0.0
    rendimiento_acreditado: float = 0.0
    aporte_recibido: float = 0.0
    ingresos: list[Movimiento] = field(default_factory=list)
    egresos: list[Movimiento] = field(default_factory=list)
    capital_apertura: float = 0.0
    capital_cierre: float = 0.0

    @property
    def ingreso_recibido(self) -> float:
        return sum(m.monto for m in self.ingresos)

    @property
    def egreso_pagado(self) -> float:
        return sum(m.monto for m in self.egresos)


@dataclass
class _Evento:
    timestamp: datetime
    tipo: str  # "capture" | "payout" | "aporte" | "ingreso" | "egreso" | "split" | "merge"
    wallet_id: str = ""
    wallet_name: str = ""
    rendimiento: float = 0.0  # solo "payout"; lo completa la captura emparejada
    monto: float = 0.0  # solo "aporte"/"ingreso"/"egreso"
    etiqueta: str = ""  # solo "ingreso"/"egreso"
    pago: "_Evento | None" = None  # solo "capture": referencia a su evento de pago
    dias_acumulados: int = 1  # solo "capture": cuántos días de rendimiento acumula su pago
    ancla_id: str = ""  # solo "split"/"merge": billetera que se queda con el umbral
    socio_id: str = ""  # solo "split"/"merge": billetera que recibe el excedente
    umbral: float = 0.0  # solo "split"


def _n_esimo_dia_habil(anio: int, mes: int, n: int) -> date:
    """El n-ésimo día hábil (lunes a viernes, sin feriados) del mes."""
    dia, habiles = date(anio, mes, 1), 0
    while True:
        if es_habil(dia):
            habiles += 1
            if habiles == n:
                return dia
        dia += timedelta(days=1)


def _fechas_recurrentes(dia_mes: int, dia_habil: bool, start: date, end: date) -> list[date]:
    """Fechas concretas (una por mes) en que cae un `dia_mes` recurrente
    entre `start` y `end` (inclusive). Si `dia_habil` es False (día
    calendario) y el mes no tiene ese día (ej. 31 en febrero), usa el
    último día de ese mes. Si `dia_habil` es True, `dia_mes` cuenta días
    hábiles desde el 1ro del mes (ej. 5 = 5to día hábil)."""
    fechas = []
    anio, mes = start.year, start.month
    while date(anio, mes, 1) <= end:
        if dia_habil:
            fecha_evento = _n_esimo_dia_habil(anio, mes, dia_mes)
        else:
            ultimo_dia = calendar.monthrange(anio, mes)[1]
            fecha_evento = date(anio, mes, min(dia_mes, ultimo_dia))
        if start <= fecha_evento <= end:
            fechas.append(fecha_evento)
        anio, mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
    return fechas


def sumar_meses(fecha: date, meses: int) -> date:
    """Primer día del mes que cae `meses` meses después de `fecha`."""
    total = fecha.year * 12 + (fecha.month - 1) + meses
    return date(total // 12, total % 12 + 1, 1)


def _tiene_aumento(item: MovimientoRecurrente) -> bool:
    return item.aumento_inicio is not None and bool(item.aumento_pct or item.ajustes)


def fechas_de_ajuste(item: MovimientoRecurrente, hasta: date) -> list[date]:
    """Meses (primer día) en que se aplica cada ajuste periódico de `item`,
    desde el primero después de `aumento_inicio` hasta `hasta` inclusive."""
    if item.aumento_inicio is None:
        return []
    periodo = item.aumento_periodo_meses or 4
    fechas = []
    k = 1
    while (f := sumar_meses(item.aumento_inicio, k * periodo)) <= hasta:
        fechas.append(f)
        k += 1
    return fechas


def pct_del_ajuste(item: MovimientoRecurrente, fecha_ajuste: date) -> tuple[float, bool]:
    """(% aplicado en el ajuste de ese mes, True si es un ajuste real cargado
    o False si es la estimación de `aumento_pct`)."""
    for fecha, pct in item.ajustes:
        if (fecha.year, fecha.month) == (fecha_ajuste.year, fecha_ajuste.month):
            return pct, True
    return item.aumento_pct, False


def fechas_del_movimiento(item: MovimientoRecurrente, start: date, end: date) -> list[date]:
    """Fechas en que se aplica `item` entre `start` y `end` (inclusive): una
    por mes si es recurrente (a partir de su `fecha` "desde", si tiene), o su
    única `fecha` si es puntual."""
    if item.recurrente:
        desde = max(start, item.fecha) if item.fecha else start
        hasta = min(end, item.hasta) if item.hasta else end
        return _fechas_recurrentes(item.dia_mes, item.dia_habil, desde, hasta)
    return [item.fecha] if item.fecha is not None and start <= item.fecha <= end else []


def pago_registrado(item: MovimientoRecurrente, fecha: date) -> float | None:
    """Monto real cargado para la ocurrencia de esa fecha, o None."""
    for f, monto in item.pagos:
        if f == fecha:
            return monto
    return None


def monto_estimado(item: MovimientoRecurrente, fecha: date) -> float:
    """Monto en pesos que se espera para la ocurrencia de esa fecha (con
    aumentos y cotización), sin mirar si ya se cargó el real."""
    return _monto_con_aumento(item, fecha)


def monto_ocurrencia(item: MovimientoRecurrente, fecha: date) -> float:
    """Monto en pesos de la ocurrencia de esa fecha: el real si se cargó
    (ver `pagos`), si no el estimado con sus aumentos."""
    real = pago_registrado(item, fecha)
    return real if real is not None else _monto_con_aumento(item, fecha)


def _fecha_aguinaldo(item: MovimientoRecurrente, anio: int, semestre: int) -> date | None:
    """Cuándo se cobra el medio aguinaldo de ese semestre (1 o 2)."""
    if item.aguinaldo == 1:
        return date(anio, 6, 30) if semestre == 1 else date(anio, 12, 18)
    # Con el sueldo del mes siguiente al cierre del semestre (julio / enero).
    anio_cobro, mes_cobro = (anio, 7) if semestre == 1 else (anio + 1, 1)
    ultimo = date(anio_cobro, mes_cobro, calendar.monthrange(anio_cobro, mes_cobro)[1])
    fechas = _fechas_recurrentes(item.dia_mes, item.dia_habil, date(anio_cobro, mes_cobro, 1), ultimo)
    return fechas[0] if fechas else None


def aguinaldos_por_clave(
    ingresos: list[MovimientoRecurrente], desde: date, hasta: date,
) -> list[tuple[str, MovimientoRecurrente]]:
    """Medio aguinaldo de cada ingreso recurrente con `aguinaldo` activo que
    se cobra entre `desde` y `hasta`, como ingresos puntuales: el 50% del
    mayor monto que pagó ese ingreso en el semestre. Cada uno va con su clave
    de pagos ('aguinaldo', o 'aguinaldo_negro' para la parte en negro si
    `aguinaldo_negro_pct` lo divide)."""
    resultado = []
    for item in ingresos:
        if not item.recurrente or not item.aguinaldo:
            continue
        negro = min(max(item.aguinaldo_negro_pct, 0.0), 100.0) / 100
        for anio in range(desde.year - 1, hasta.year + 1):
            for semestre, (mes_ini, mes_fin) in ((1, (1, 6)), (2, (7, 12))):
                cobro = _fecha_aguinaldo(item, anio, semestre)
                if cobro is None or not (desde <= cobro <= hasta):
                    continue
                inicio = date(anio, mes_ini, 1)
                fin = date(anio, mes_fin, calendar.monthrange(anio, mes_fin)[1])
                montos = [monto_ocurrencia(item, f) for f in fechas_del_movimiento(item, inicio, fin)]
                if not montos:
                    continue
                total = max(montos) / 2
                if negro:
                    partes = [
                        ("aguinaldo", f"Aguinaldo blanco ({item.etiqueta})", total * (1 - negro), item.pagos_aguinaldo),
                        ("aguinaldo_negro", f"Aguinaldo negro ({item.etiqueta})", total * negro, item.pagos_aguinaldo_negro),
                    ]
                else:
                    partes = [("aguinaldo", f"Aguinaldo ({item.etiqueta})", total, item.pagos_aguinaldo)]
                for clave, etiqueta, monto, pagos in partes:
                    if monto <= 0:
                        continue
                    resultado.append((clave, MovimientoRecurrente(
                        etiqueta=etiqueta,
                        monto=monto,
                        recurrente=False,
                        fecha=cobro,
                        categoria=item.categoria,
                        pagos=pagos,
                    )))
    return resultado


def aguinaldos(ingresos: list[MovimientoRecurrente], desde: date, hasta: date) -> list[MovimientoRecurrente]:
    """Como `aguinaldos_por_clave`, sin las claves."""
    return [m for _, m in aguinaldos_por_clave(ingresos, desde, hasta)]


def _monto_con_aumento(item: MovimientoRecurrente, fecha: date) -> float:
    """`item.monto` ajustado por los aumentos periódicos compuestos
    transcurridos entre `aumento_inicio` y `fecha` (ver `MovimientoRecurrente`):
    cada período usa su ajuste real si está cargado, o `aumento_pct` si no.
    Si hay un cobro real registrado antes, parte de ese monto.
    Sin aumento configurado, devuelve `item.monto` sin cambios."""
    if not _tiene_aumento(item) or fecha < item.aumento_inicio:
        return item.monto_en_pesos
    monto = item.monto_en_pesos
    desde = None
    # En los ingresos en pesos, el último cobro real registrado antes de `fecha` es el
    # punto de partida (ej. el sueldo que de verdad cobraste en diciembre):
    # solo se le suman los aumentos de los meses posteriores. En dólares no,
    # porque el real queda en pesos y el monto sigue a la cotización.
    if item.parte_del_ultimo_real and item.moneda == "ARS":
        previos = [(f, m) for f, m in item.pagos if item.aumento_inicio <= f < fecha]
        if previos:
            desde, monto = max(previos)
    for fecha_ajuste in fechas_de_ajuste(item, fecha):
        if desde is None or fecha_ajuste > desde:
            monto *= 1 + pct_del_ajuste(item, fecha_ajuste)[0] / 100
    return monto


def proximos_movimientos(
    egresos: list[MovimientoRecurrente],
    ingresos: list[MovimientoRecurrente],
    desde: date,
    hasta: date,
) -> list[dict]:
    """Cada ingreso/egreso que cae entre `desde` y `hasta`, con su fecha y su
    monto en pesos (con signo: + ingreso, - egreso), ordenados por fecha."""
    resultado = []
    for items, signo in ((ingresos, 1), (egresos, -1)):
        for item in items:
            for fecha in fechas_del_movimiento(item, desde, hasta):
                resultado.append({
                    "fecha": fecha,
                    "etiqueta": item.etiqueta,
                    "categoria": item.categoria,
                    "monto": signo * monto_ocurrencia(item, fecha),
                    "moneda": item.moneda,
                    "monto_original": item.monto,
                })
    resultado.sort(key=lambda m: (m["fecha"], -m["monto"]))
    return resultado


def calendario_ajustes(item: MovimientoRecurrente, hasta: date) -> list[dict]:
    """Cada ajuste periódico hasta `hasta`, con el % que aplica (real o
    estimado) y el monto resultante desde ese mes — para mostrar y editar
    los ajustes en Configuración. Alcanza con `aumento_inicio`: un % estimado
    en 0 sirve para cargar cada ajuste a mano a medida que se conoce."""
    if item.aumento_inicio is None:
        return []
    calendario = []
    for fecha_ajuste in fechas_de_ajuste(item, hasta):
        pct, real = pct_del_ajuste(item, fecha_ajuste)
        calendario.append({
            "fecha": fecha_ajuste,
            "pct": pct,
            "real": real,
            "monto": _monto_con_aumento(item, fecha_ajuste),
        })
    return calendario


def movimientos_del_mes(items: list[MovimientoRecurrente], anio: int, mes: int) -> list[Movimiento]:
    """Los egresos/ingresos (recurrentes resueltos a la fecha que les toca
    ese mes, más los puntuales que caen en el mes) — para reportes tipo
    "mes actual", no para la simulación día a día del rulo."""
    primer_dia = date(anio, mes, 1)
    ultimo_dia = date(anio, mes, calendar.monthrange(anio, mes)[1])
    resultado = []
    for item in items:
        resultado += [
            Movimiento(item.etiqueta, monto_ocurrencia(item, f), item.categoria)
            for f in fechas_del_movimiento(item, primer_dia, ultimo_dia)
        ]
    return resultado


def simulate(
    aportes: list[tuple[date, float]],
    egresos: list[MovimientoRecurrente],
    ingresos: list[MovimientoRecurrente],
    end_date: date,
    wallets: list[Wallet],
    ajustes_saldo: list[tuple[datetime, float]] = (),
) -> list[DaySummary]:
    """Reconstruye día a día el capital del rulo hasta end_date (inclusive).

    `ajustes_saldo` son correcciones (momento, monto) que llevan el capital
    simulado al saldo real que cargó el usuario (ver `ajustes_por_controles`).

    `aportes` es la lista de inyecciones de capital (fecha, monto) — el primer
    aporte cronológico marca el arranque de la simulación, y aportes
    posteriores (ej. uno por mes) se suman al capital en su propia fecha.

    `egresos` e `ingresos` son listas de `MovimientoRecurrente` etiquetados:
    puntuales (una fecha) o recurrentes (todos los meses en `dia_mes`, ej.
    alquiler el día 10 o sueldo el día 5; si el mes no tiene ese día, cae el
    último día del mes).

    Cada captura genera un rendimiento pendiente que se acredita 24hs después
    (en el payout_time de la billetera). Si esa billetera no procesa pagos en
    fin de semana (`bundles_weekend_payout`) y el día de pago cae sábado o
    domingo, se pospone al lunes y se acumulan los días de por medio (ej. una
    captura del viernes acredita el lunes el rendimiento de viernes+sábado+
    domingo juntos, en vez de perderse el fin de semana). Los feriados cuentan
    como fin de semana (ver `opera_el_dia` y `es_habil`). Nx no tiene este
    comportamiento porque procesa pagos todos los días, incluido el findesemana.

    Simplificación: usa la TNA y los horarios *actuales* de cada billetera para
    todo el rango histórico, no reconstruye cambios pasados de tasa u horario.
    """
    start_date = min(fecha for fecha, _ in aportes)
    wallets_by_id = {w.id: w for w in wallets}

    def _eventos_movimiento(items: list[MovimientoRecurrente], tipo: str) -> list[_Evento]:
        eventos = []
        for item in items:
            fechas = fechas_del_movimiento(item, start_date, end_date)
            eventos += [
                _Evento(
                    datetime.combine(f, time.min),
                    tipo,
                    monto=monto_ocurrencia(item, f),
                    etiqueta=item.etiqueta,
                )
                for f in fechas
            ]
        return eventos

    eventos: list[_Evento] = (
        [
            _Evento(datetime.combine(fecha, time.min), "aporte", monto=monto)
            for fecha, monto in aportes
        ]
        + [
            _Evento(momento, "aporte", monto=monto)
            for momento, monto in ajustes_saldo
            if momento.date() <= end_date
        ]
        + _eventos_movimiento(egresos, "egreso")
        + _eventos_movimiento(ingresos, "ingreso")
    )
    fecha = start_date
    while fecha <= end_date:
        weekday = fecha.weekday()

        if weekday == 5:  # sábado: posible split de fin de semana
            for wallet in wallets:
                socio = wallets_by_id.get(wallet.reparto_socio_id) if wallet.reparto_socio_id else None
                if wallet.activo and socio is not None and socio.activo:
                    split_ts = datetime.combine(fecha, _parse_hhmm(wallet.reparto_hora))
                    merge_ts = datetime.combine(
                        fecha + timedelta(days=2), _parse_hhmm(wallet.reparto_hora)
                    )
                    eventos.append(
                        _Evento(
                            split_ts, "split",
                            ancla_id=wallet.id, socio_id=socio.id, umbral=wallet.reparto_umbral,
                        )
                    )
                    eventos.append(
                        _Evento(merge_ts, "merge", ancla_id=wallet.id, socio_id=socio.id)
                    )

        for wallet in wallets:
            if not wallet.activo or not opera_el_dia(wallet, fecha):
                continue
            captura_ts = datetime.combine(fecha, _parse_hhmm(wallet.capture_time))

            payout_dia = fecha + timedelta(days=1)
            dias_acumulados = 1
            if wallet.bundles_weekend_payout:
                while not es_habil(payout_dia):
                    payout_dia += timedelta(days=1)
                    dias_acumulados += 1
            payout_ts = datetime.combine(payout_dia, _parse_hhmm(wallet.payout_time))

            evento_pago = _Evento(payout_ts, "payout", wallet.id, wallet.name)
            evento_captura = _Evento(
                captura_ts,
                "capture",
                wallet.id,
                wallet.name,
                pago=evento_pago,
                dias_acumulados=dias_acumulados,
            )
            eventos.append(evento_captura)
            eventos.append(evento_pago)
        fecha += timedelta(days=1)

    orden_tipo = {"aporte": 0, "ingreso": 0, "egreso": 0, "payout": 1, "merge": 2, "split": 3, "capture": 4}
    eventos.sort(key=lambda e: (e.timestamp, orden_tipo[e.tipo], e.wallet_id))

    capital = 0.0
    en_reparto = False
    pozos: dict[str, float] = {}
    reparto_ancla_id: str | None = None
    reparto_umbral_actual: float | None = None
    summaries: dict[date, DaySummary] = {}

    def capital_total() -> float:
        return sum(pozos.values()) if en_reparto else capital

    def capital_de(wallet_id: str) -> float:
        if en_reparto and wallet_id in pozos:
            return pozos[wallet_id]
        return capital

    def sumar_capital(monto: float) -> None:
        # Un aporte/ingreso que cae en plena ventana de split no puede
        # sumarse al `capital` global: ese valor queda "dormido" hasta el
        # merge, que lo pisa por completo (pozos[ancla] + pozos[socio]) y el
        # monto se perdería. Se reparte igual que el split original: primero
        # completa el umbral del ancla, el resto va al socio.
        nonlocal capital
        if en_reparto:
            disponible_ancla = pozos.get(reparto_ancla_id, 0.0)
            espacio = max((reparto_umbral_actual or 0.0) - disponible_ancla, 0.0)
            a_ancla = min(monto, espacio)
            pozos[reparto_ancla_id] = disponible_ancla + a_ancla
            socio_id = next(k for k in pozos if k != reparto_ancla_id)
            pozos[socio_id] = pozos.get(socio_id, 0.0) + (monto - a_ancla)
        else:
            capital += monto

    def restar_capital(monto: float) -> None:
        # Simétrico: primero descuenta del pozo del socio (hasta dejarlo en
        # 0) y el remanente sale del ancla.
        nonlocal capital
        if en_reparto:
            socio_id = next(k for k in pozos if k != reparto_ancla_id)
            disponible_socio = pozos.get(socio_id, 0.0)
            del_socio = min(monto, disponible_socio)
            pozos[socio_id] = disponible_socio - del_socio
            pozos[reparto_ancla_id] = pozos.get(reparto_ancla_id, 0.0) - (monto - del_socio)
        else:
            capital -= monto

    def summary_for(d: date) -> DaySummary:
        if d not in summaries:
            summaries[d] = DaySummary(date=d, capital_apertura=capital_total())
        return summaries[d]

    for evento in eventos:
        dia = summary_for(evento.timestamp.date())
        if evento.tipo == "capture":
            wallet = wallets_by_id[evento.wallet_id]
            disponible = capital_de(evento.wallet_id)
            base = disponible
            limitado = False
            if disponible < wallet.monto_minimo:
                base = 0.0
                limitado = disponible > 0
            elif wallet.monto_maximo is not None and disponible > wallet.monto_maximo:
                base = wallet.monto_maximo
                limitado = True
            rendimiento = daily_yield(base, wallet.default_tna)
            dia.captures.append(
                CaptureEvent(
                    wallet_id=wallet.id,
                    wallet_name=wallet.name,
                    timestamp=evento.timestamp,
                    monto_capturado=disponible,
                    tna=wallet.default_tna,
                    rendimiento=rendimiento,
                    dias_acumulados=evento.dias_acumulados,
                    limitado=limitado,
                )
            )
            dia.rendimiento_generado += rendimiento
            evento.pago.rendimiento = rendimiento * evento.dias_acumulados
        elif evento.tipo == "payout":
            if en_reparto and evento.wallet_id in pozos:
                pozos[evento.wallet_id] += evento.rendimiento
            else:
                capital += evento.rendimiento
            dia.rendimiento_acreditado += evento.rendimiento
        elif evento.tipo == "aporte":
            sumar_capital(evento.monto)
            dia.aporte_recibido += evento.monto
        elif evento.tipo == "ingreso":
            sumar_capital(evento.monto)
            dia.ingresos.append(Movimiento(evento.etiqueta, evento.monto))
        elif evento.tipo == "egreso":
            restar_capital(evento.monto)
            dia.egresos.append(Movimiento(evento.etiqueta, evento.monto))
        elif evento.tipo == "split":
            monto_ancla = min(capital, evento.umbral)
            pozos = {evento.ancla_id: monto_ancla, evento.socio_id: capital - monto_ancla}
            en_reparto = True
            reparto_ancla_id = evento.ancla_id
            reparto_umbral_actual = evento.umbral
        else:  # "merge"
            capital = pozos.get(evento.ancla_id, 0.0) + pozos.get(evento.socio_id, 0.0)
            pozos = {}
            en_reparto = False
            reparto_ancla_id = None
            reparto_umbral_actual = None
        dia.capital_cierre = capital_total()

    return [summaries[d] for d in sorted(summaries) if start_date <= d <= end_date]


MESES_NOMBRE = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def alertas_financieras(
    capital_por_dia: dict[date, float],
    hoy: date,
    egresos: list[MovimientoRecurrente],
    ingresos: list[MovimientoRecurrente],
    meses_adelante: int = 6,
) -> list[dict]:
    """Avisos sobre lo que viene, a partir del capital proyectado día a día:
    cuándo el capital pasaría a negativo (y con qué se recupera), pagos
    grandes en las próximas 3 semanas y meses que gastan más de lo que entra.
    Cada aviso: {"nivel": "peligro"|"aviso", "texto": str}. Los montos van
    como números para que la vista los formatee."""
    alertas = []
    dias = sorted(d for d in capital_por_dia if d >= hoy)

    # 1) Capital negativo.
    negativo = next((d for d in dias if capital_por_dia[d] < -0.5), None)
    if negativo is not None:
        recupera = next((d for d in dias if d > negativo and capital_por_dia[d] >= 0), None)
        ingreso = None
        if recupera is not None:
            del_dia = [m for m in proximos_movimientos([], ingresos, recupera, recupera) if m["monto"] > 0]
            ingreso = del_dia[0]["etiqueta"] if del_dia else None
        alertas.append({
            "nivel": "peligro",
            "tipo": "negativo",
            "fecha": negativo,
            "monto": capital_por_dia[negativo],
            "recupera": recupera,
            "ingreso": ingreso,
        })

    # 2) Pagos grandes cercanos (≥ 30% de lo que habría ese día).
    grandes = []
    for m in proximos_movimientos(egresos, [], hoy + timedelta(days=1), hoy + timedelta(days=21)):
        disponible = capital_por_dia.get(m["fecha"] - timedelta(days=1))
        if disponible and disponible > 0 and -m["monto"] >= 0.3 * disponible:
            grandes.append({
                "nivel": "aviso",
                "tipo": "pago_grande",
                "fecha": m["fecha"],
                "etiqueta": m["etiqueta"],
                "monto": -m["monto"],
                "pct": -m["monto"] / disponible * 100,
            })
    alertas += grandes[:3]

    # 3) Meses con saldo negativo (gastos > ingresos).
    for i in range(meses_adelante):
        primero = sumar_meses(hoy, i)
        saldo = (
            sum(x.monto for x in movimientos_del_mes(ingresos, primero.year, primero.month))
            - sum(x.monto for x in movimientos_del_mes(egresos, primero.year, primero.month))
        )
        if saldo < -0.5:
            alertas.append({
                "nivel": "aviso",
                "tipo": "mes_negativo",
                "mes": MESES_NOMBRE[primero.month - 1],
                "anio": primero.year,
                "monto": -saldo,
            })
    return alertas


def ajustes_por_controles(
    aportes: list[tuple[date, float]],
    egresos: list[MovimientoRecurrente],
    ingresos: list[MovimientoRecurrente],
    wallets: list[Wallet],
    controles: list[tuple[date, float]],
) -> list[dict]:
    """Para cada control de saldo real (fecha, monto), la corrección que lleva
    el capital simulado a ese monto al cierre de ese día. Se calculan en orden:
    cada control parte de la simulación ya corregida por los anteriores."""
    if not aportes:
        return []
    inicio = min(fecha for fecha, _ in aportes)
    resultado = []
    ajustes: list[tuple[datetime, float]] = []
    for fecha, real in sorted(controles):
        if fecha < inicio:
            continue
        dias = simulate(aportes, egresos, ingresos, fecha, wallets, ajustes)
        simulado = dias[-1].capital_cierre if dias else 0.0
        diferencia = real - simulado
        momento = datetime.combine(fecha, time(23, 59, 59))
        ajustes.append((momento, diferencia))
        resultado.append({"fecha": fecha, "real": real, "simulado": simulado, "diferencia": diferencia, "momento": momento})
    return resultado


def proxima_captura(desde: datetime, wallets: list[Wallet]) -> tuple[datetime, Wallet] | None:
    """Encuentra la próxima captura (acción manual: mover el dinero) desde `desde`.

    Busca hasta 21 días adelante: alcanza aun con varios feriados seguidos.
    """
    activos = [w for w in wallets if w.activo]
    if not activos:
        return None

    candidatos: list[tuple[datetime, Wallet]] = []
    for dias in range(21):
        fecha = desde.date() + timedelta(days=dias)
        for wallet in activos:
            if not opera_el_dia(wallet, fecha):
                continue
            ts = datetime.combine(fecha, _parse_hhmm(wallet.capture_time))
            if ts >= desde:
                candidatos.append((ts, wallet))

    if not candidatos:
        return None
    return min(candidatos, key=lambda item: item[0])


def billetera_actual(desde: datetime, wallets: list[Wallet]) -> tuple[datetime, Wallet] | None:
    """Encuentra la última captura ya ocurrida antes de `desde` — dónde está la
    plata físicamente en este momento, según el rulo.

    Busca hasta 21 días atrás, simétrico a `proxima_captura`.
    """
    activos = [w for w in wallets if w.activo]
    if not activos:
        return None

    candidatos: list[tuple[datetime, Wallet]] = []
    for dias in range(21):
        fecha = desde.date() - timedelta(days=dias)
        for wallet in activos:
            if not opera_el_dia(wallet, fecha):
                continue
            ts = datetime.combine(fecha, _parse_hhmm(wallet.capture_time))
            if ts <= desde:
                candidatos.append((ts, wallet))

    if not candidatos:
        return None
    return max(candidatos, key=lambda item: item[0])


def _flujos_movimiento(
    items: list[MovimientoRecurrente], start: date, end: date, signo: int
) -> list[tuple[date, float]]:
    """Resuelve egresos/ingresos etiquetados a flujos de caja fechados (mismo
    criterio que `simulate` para recurrentes/puntuales), con `signo` -1 o 1."""
    flujos = []
    for item in items:
        fechas = fechas_del_movimiento(item, start, end)
        flujos += [(f, signo * monto_ocurrencia(item, f)) for f in fechas]
    return flujos


def capital_simple(
    aportes: list[tuple[date, float]],
    tna_percent: float,
    hasta: date,
    egresos: list[MovimientoRecurrente] | None = None,
    ingresos: list[MovimientoRecurrente] | None = None,
) -> float:
    """Capital resultante de dejar cada aporte quieto (interés simple, sin
    capitalizar) desde su propia fecha hasta `hasta`, a una TNA fija.

    Si se pasan `egresos`/`ingresos`, se suman como flujos fechados (negativos
    y positivos respectivamente) igual que en `simulate` — para comparar la
    estrategia de "dejar todo quieto" contra el rulo real en igualdad de
    condiciones (los mismos gastos e ingresos afectando a ambos)."""
    start = min(fecha for fecha, _ in aportes)
    flujos = list(aportes)
    if egresos:
        flujos += _flujos_movimiento(egresos, start, hasta, signo=-1)
    if ingresos:
        flujos += _flujos_movimiento(ingresos, start, hasta, signo=1)
    return sum(
        monto + monto * (tna_percent / 100) * ((hasta - fecha).days + 1) / 365
        for fecha, monto in flujos
        if fecha <= hasta
    )


def capital_sin_rendimiento(
    aportes: list[tuple[date, float]],
    egresos: list[MovimientoRecurrente],
    ingresos: list[MovimientoRecurrente],
    hasta: date,
) -> dict[date, float]:
    """Saldo de cierre de cada día si la plata no generara ningún interés
    (aportes + ingresos - egresos acumulados), desde el primer aporte hasta
    `hasta` — la línea "sin rulo" para comparar contra `simulate`."""
    start = min(fecha for fecha, _ in aportes)
    flujos: dict[date, float] = {}
    for fecha, monto in (
        list(aportes)
        + _flujos_movimiento(egresos, start, hasta, signo=-1)
        + _flujos_movimiento(ingresos, start, hasta, signo=1)
    ):
        flujos[fecha] = flujos.get(fecha, 0.0) + monto
    saldos = {}
    saldo = 0.0
    dia = start
    while dia <= hasta:
        saldo += flujos.get(dia, 0.0)
        saldos[dia] = saldo
        dia += timedelta(days=1)
    return saldos


def fecha_recuperacion(
    summaries: list[DaySummary], capital_base: float, monto: float, desde: date
) -> date | None:
    """Primera fecha, desde `desde` en adelante, en que el capital de cierre
    supera a `capital_base` en al menos `monto` — cuánto tardaría el rulo en
    generar, en ganancia acumulada, lo mismo que costó un gasto puntual.
    `None` si no se alcanza dentro del rango simulado."""
    return next(
        (s.date for s in summaries if s.date >= desde and s.capital_cierre - capital_base >= monto),
        None,
    )


def tea_del_rulo(summaries: list[DaySummary]) -> float:
    """TEA (%) que efectivamente rinde el rulo: rendimiento acreditado por
    día sobre el capital de cada día, anualizado. No la distorsionan sueldo,
    gastos ni aportes (que mueven el capital pero no son rendimiento)."""
    capital_dias = sum(s.capital_apertura for s in summaries if s.capital_apertura > 0)
    if capital_dias <= 0:
        return 0.0
    rendimiento = sum(s.rendimiento_acreditado for s in summaries if s.capital_apertura > 0)
    return ((1 + rendimiento / capital_dias) ** 365 - 1) * 100


def tasa_efectiva_anual(principal_total: float, capital_final: float, dias: int) -> float:
    """TEA (%) implícita en haber convertido principal_total en capital_final
    a lo largo de `dias` días corridos."""
    if principal_total <= 0 or dias <= 0:
        return 0.0
    return ((capital_final / principal_total) ** (365 / dias) - 1) * 100


def proximo_vencimiento_impuestos(desde: date, dia_limite: int = 10) -> date:
    """Próxima fecha límite de pago: el `dia_limite` del mes actual si todavía
    no pasó, o del mes siguiente si ya pasó. Si cae en un día no hábil (fin
    de semana o feriado), se adelanta al día hábil anterior."""
    if desde.day <= dia_limite:
        vencimiento = desde.replace(day=dia_limite)
    elif desde.month == 12:
        vencimiento = date(desde.year + 1, 1, dia_limite)
    else:
        vencimiento = date(desde.year, desde.month + 1, dia_limite)

    while not es_habil(vencimiento):
        vencimiento -= timedelta(days=1)
    return vencimiento
