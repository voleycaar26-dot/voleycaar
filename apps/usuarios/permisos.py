"""
Qué puede hacer cada persona de la comisión, sección por sección.

Cada usuario tiene, para cada sección, uno de tres niveles:

- **nada**: la sección no aparece en el menú y no se puede entrar ni
  escribiendo la dirección.
- **ver**: la ve, pero no puede cambiar nada (ningún formulario se guarda).
- **editar**: la ve y la puede modificar.

El rol (Subcomisión, Tesorería, Profe) es solo una plantilla: al crear el
usuario tilda los permisos típicos y después se ajustan a mano. El
superusuario (la dueña del sistema) tiene todo, y es la única que maneja
usuarios, permisos y el registro de actividad.

El control es central (ver `PermisosMiddleware`): cada dirección pertenece a
una sección, y para entrar hace falta "ver"; para mandar un formulario
(POST), "editar". Así una pantalla nueva queda protegida sin acordarse.
"""

NADA, VER, EDITAR = "nada", "ver", "editar"
NIVELES = [(NADA, "No la ve"), (VER, "Ve"), (EDITAR, "Edita")]
ORDEN = {NADA: 0, VER: 1, EDITAR: 2}

# (clave, nombre, qué incluye). El orden es el del formulario.
SECCIONES = [
    ("padron", "Padrón", "Fichas de jugadores, tutores, inscripciones, bajas, importar y exportar."),
    ("medico", "Datos médicos", "Alergias, medicación, certificados escaneados y aprobar aptos que mandan los jugadores."),
    ("categorias", "Categorías", "Categorías, horarios y planteles."),
    ("asistencia", "Asistencia", "Tomar y ver asistencia."),
    ("liga", "Liga", "Equipos, números de camiseta y partidos."),
    ("utileria", "Utilería", "Inventario de pelotas, redes, camisetas."),
    ("calendario", "Calendario", "Eventos del club."),
    ("cuotas", "Cobranza", "Cuotas, cobros, anulaciones, recibos, libre deuda y recordatorios de deuda."),
    ("sorteo", "Sorteo", "Armar y hacer el sorteo mensual."),
    ("caja", "Administración", "La caja del club: ingresos y egresos."),
    ("reportes", "Reportes", "Reportes mensuales y anuales."),
    ("institucional", "Institucional y seguros", "Vencimientos, pólizas y documentos del club."),
    ("temporadas", "Temporadas", "Crear y cerrar temporadas."),
]
CLAVES = [s[0] for s in SECCIONES]
NOMBRE = {s[0]: s[1] for s in SECCIONES}

# Lo que se tilda solo al elegir el rol. Lo que no figura, queda en "nada".
PLANTILLAS = {
    "subcomision": {clave: EDITAR for clave in CLAVES},
    "tesoreria": {
        "cuotas": EDITAR, "sorteo": EDITAR, "caja": EDITAR, "reportes": VER,
        "padron": VER, "categorias": VER, "asistencia": VER, "calendario": VER,
    },
    "profesor": {
        "padron": VER, "categorias": VER, "asistencia": EDITAR, "liga": EDITAR, "utileria": VER,
    },
}


def plantilla(rol):
    base = {clave: NADA for clave in CLAVES}
    base.update(PLANTILLAS.get(rol, {}))
    return base


# Dirección → sección. Se busca el prefijo más largo.
RUTAS = [
    ("/medico/faltantes.pdf", "padron"),
    ("/medico/", "medico"),
    ("/padron/", "padron"),
    ("/categorias/", "categorias"),
    ("/asistencia/", "asistencia"),
    ("/liga/", "liga"),
    ("/utileria/", "utileria"),
    ("/calendario/", "calendario"),
    ("/cuotas/sorteos/", "sorteo"),
    ("/cuotas/", "cuotas"),
    ("/administracion/", "caja"),
    ("/reportes/", "reportes"),
    ("/institucional/", "institucional"),
    ("/seguros/", "institucional"),
    ("/temporadas/", "temporadas"),
]
RUTAS.sort(key=lambda r: len(r[0]), reverse=True)

# La ficha en blanco del apto (para llevar al médico) no tiene datos de salud:
# alcanza con poder ver el padrón.
EN_BLANCO = "/en-blanco/"

# Solo la dueña del sistema.
SOLO_DUENIA = ("/staff/", "/actividad/", "/administracion/copia-de-seguridad/")

# Los recordatorios del tablero los usan también los profes: se controlan en
# su propia vista.
SIN_SECCION = ("/calendario/recordatorios/",)


def seccion_de(path):
    if path.startswith(SIN_SECCION):
        return None
    if path.startswith("/medico/") and EN_BLANCO in path:
        return "padron"
    for prefijo, seccion in RUTAS:
        if path.startswith(prefijo):
            return seccion
    return None


class _Nivel:
    """Para los templates: `user.puede.ver.cuotas`, `user.puede.editar.padron`."""

    def __init__(self, usuario, minimo):
        self._usuario, self._minimo = usuario, minimo

    def __getattr__(self, seccion):
        if seccion.startswith("_"):
            raise AttributeError(seccion)
        return ORDEN[self._usuario.nivel(seccion)] >= ORDEN[self._minimo]


class Puede:
    def __init__(self, usuario):
        self.ver = _Nivel(usuario, VER)
        self.editar = _Nivel(usuario, EDITAR)
        self._usuario = usuario

    @property
    def comision(self):
        """Si ve algo del grupo Comisión del menú."""
        grupo = ("cuotas", "sorteo", "caja", "reportes", "institucional", "calendario", "temporadas")
        return self._usuario.is_superuser or any(self._usuario.puede_ver(s) for s in grupo)
