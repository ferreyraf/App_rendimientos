"""Qué trae cada versión, de la más nueva a la más vieja. Se muestra en
Acerca de y es el texto de la Release de GitHub (packaging/notas_release.py).
Al publicar una versión, sumarla acá arriba."""

NOVEDADES = (
    {
        "version": "3.4.3",
        "fecha": "2026-12-23",
        "titulo": "Sueldo mes a mes",
        "cambios": (
            "El sueldo (y cualquier ingreso con aumentos) se estima a partir del último cobro real que registraste en Este mes, sumando solo los aumentos de los meses siguientes.",
            "Configuración muestra el monto del próximo cobro o pago con sus aumentos, y no solo el monto base.",
        ),
    },
    {
        "version": "3.4.2",
        "fecha": "2026-12-23",
        "titulo": "Proyección desde hoy",
        "cambios": (
            "El gráfico y el detalle diario de la proyección arrancan 3 días antes de hoy, en vez de en el primer aporte; la fecha de fin sigue siendo la que elegís.",
        ),
    },
    {
        "version": "3.4.1",
        "fecha": "2026-12-23",
        "titulo": "Proyección más prolija",
        "cambios": (
            "El gráfico de proyección marca los fines de semana y feriados con una tira finita debajo del eje, en vez de franjas que tapaban el gráfico.",
            "Los feriados conservan un tinte de fondo muy suave; los días seguidos se ven como un solo bloque.",
        ),
    },
    {
        "version": "3.4.0",
        "fecha": "2026-12-23",
        "titulo": "Feriados",
        "cambios": (
            "Finanzas → Feriados: un calendario para marcar los feriados y demás días no hábiles, de a uno o por rango (ej. del 23 al 28).",
            "El rulo trata un feriado como un fin de semana: no capturan las billeteras de días hábiles, sí Nx, y los rendimientos se acreditan el próximo día hábil con todos los días acumulados.",
            "Los cobros por «n-ésimo día hábil» y el vencimiento de impuestos también saltean los feriados.",
            "El gráfico de proyección marca con franjas los fines de semana y los feriados, y el detalle diario los señala.",
            "La billetera nueva pasa a llamarse Banco Ciudad.",
            "Recuperar datos también muestra los respaldos hechos a mano antes de un cambio grande (ej. «antes-aguinaldos»).",
            "Si instalar otra versión falla, la app se abre con la versión de antes y avisa qué pasó; el detalle queda en logs/instalacion.log.",
            "Seguridad: otras páginas abiertas en el navegador ya no pueden mandarle cambios a la app (como restaurar un respaldo).",
        ),
    },
    {
        "version": "3.3.0",
        "fecha": "2026-10-19",
        "titulo": "Actualizaciones desde la app",
        "cambios": (
            "Acerca de muestra las novedades de cada versión.",
            "Actualizar desde la propia app: elegís si instalar la versión nueva y si hacer un respaldo de tus datos antes; se descarga, se instala y la app se vuelve a abrir sola.",
            "Volver a una versión anterior, descargándola de GitHub o (en Linux) con la que quedó guardada al actualizar, sin internet.",
            "Recuperar datos: lista los respaldos automáticos y los de antes de cada actualización, y restaura el que elijas.",
            "Arreglo en Linux: el AppImage descargado de GitHub no podía consultar internet en algunas distros (aviso de versión nueva, dólar e IPC).",
        ),
    },
    {
        "version": "3.2.0",
        "fecha": "2026-10-19",
        "titulo": "Alimentación",
        "cambios": (
            "Sección nueva Alimentación con diario de comidas: anotás un alimento y cuánto (en gramos o por unidad) y calcula calorías, proteínas, carbohidratos y grasas.",
            "También se pueden cargar las macros a mano (ej. comida afuera) o guardar comidas frecuentes para anotarlas con un clic.",
            "Lista de alimentos propia, que arranca con básicos: pollo, huevo, repollo, papa, milanesa de soja, zanahoria, yogur casero, leche proteica, batata y boniato.",
            "Objetivos diarios calculados con tus datos (sexo, edad, altura, peso, actividad y objetivo) o puestos a mano.",
            "La pantalla Hoy suma las calorías del día y las barras de macros; sus indicadores van todos en una fila.",
        ),
    },
    {
        "version": "3.1.0",
        "fecha": "2026-10-18",
        "titulo": "Red de casa y aguinaldo",
        "cambios": (
            "La versión web se sirve por HTTPS en la red de casa, con certificado propio, para usarla desde el celular.",
            "Contraseña de acceso para la versión web (la de escritorio no la pide).",
            "Aguinaldo automático dividido en blanco y negro.",
        ),
    },
    {
        "version": "3.0.0",
        "fecha": "2026-10-18",
        "titulo": "Bitácora",
        "cambios": (
            "La app pasa a llamarse Bitácora: tu día en un solo lugar, con la pantalla Hoy de inicio.",
            "Rutina: hábitos con checklist y rachas, tareas, registro de sueño, ánimo y peso, agenda por horarios con avisos y alarmas.",
            "Entrenamiento: gimnasio (rutinas, series en vivo, récords y progreso) y cardio (distancia, tiempo y ritmo).",
            "Finanzas: todo lo de la V2 (el rulo entre billeteras, gastos, ingresos y dólares).",
            "Instalador de Windows con todo incluido y AppImage para Linux.",
        ),
    },
)


def de_version(version: str) -> dict | None:
    return next((n for n in NOVEDADES if n["version"] == version), None)


def markdown(version: str) -> str:
    """Texto de la Release de GitHub de `version`."""
    n = de_version(version)
    if n is None:
        return ""
    return f"## {n['titulo']}\n\n" + "\n".join(f"- {c}" for c in n["cambios"]) + "\n"
