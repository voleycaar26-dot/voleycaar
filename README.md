# Sistema de gestión · Subcomisión de Vóley

Club Atlético Argentino de Rojas

---

## Arrancar en tu máquina

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # Mac / Linux

pip install -r requirements.txt

copy .env.example .env          # Windows
cp .env.example .env            # Mac / Linux

python manage.py migrate
python manage.py arrancar
python manage.py runserver
```

Entrá a **http://127.0.0.1:8000**

El comando `arrancar` deja creada la temporada en curso, las seis categorías
y el usuario administrador `admin`.

La contraseña sale de `ADMIN_PASSWORD`. Si esa variable está vacía, el comando
genera una al azar y la muestra **una sola vez** en la terminal: anotala en ese
momento. Cambiala apenas entres.

No hay contraseña por defecto escrita en el código a propósito. Este repo va a
estar publicado y adentro hay datos de salud de menores: una contraseña fija en
el README es la puerta abierta.

---

## Qué hay hecho

| # | Módulo | Estado |
|---|---|---|
| 1 | Usuarios y permisos | Listo |
| 2 | Padrón de jugadores + ficha individual | Listo |
| 3 | Temporadas | Listo |
| 4 | Fichas médicas + PDF descargable | Listo |
| 3 + 6 | Categorías con plantel y asistencia | Listo |
| 7 | Utilería (inventario) | Listo |
| 9 | Liga: equipos, camisetas y partidos | Listo |
| 10 | Calendario del club | Listo |
| 13 | Soporte institucional (vencimientos) | Adelantado |
| 5 | Cuotas y pagos | Listo |
| 11 | Reportes mensuales y anuales | Listo |
| 12 | Administración (caja del club) | Listo |

El módulo 13 se adelantó a propósito: el seguro de la actividad está vencido y
la competencia arranca el segundo fin de semana de agosto. Un apto médico
vencido es un problema; la actividad con menores y el seguro caído es otra
escala de problema.

---

## Cómo está armado

```
Alumno ──┬── FichaMedica          datos de la persona
         ├── Tutor
         └── Inscripcion          jugador + temporada + categoría
                  ├── Cuota            (módulo 5)
                  ├── Asistencia       (módulo 6)
                  └── Convocatoria     (módulo 9)
```

**Por qué existe `Inscripcion` en el medio.** Un jugador puede jugar en Sub-17 y
sumar en Mayores.

- **Cuota** → el arancel depende de la categoría. Si en marzo estaba en Sub-15
  y en julio pasó a Sub-17, el monto cambió. Colgada de `Alumno` a secas, no hay
  forma de saber qué arancel correspondía cada mes.
- **Asistencia** → faltó el martes, ¿a Sub-17 o a Mayores? Sin `Inscripcion`
  esa pregunta no tiene respuesta.
- **Convocatoria** → es al plantel de una categoría, no a la persona.

El año que viene se crea la Temporada 2027, se reinscribe a los jugadores, y todo
2026 queda intacto y consultable.

En la pantalla nada de esto se nota: se entra a la ficha del jugador y se ve
todo junto.

---

## Categorías y asistencia

La categoría no es una fila de configuración: es el plantel. **Categorías** →
la categoría → adentro están sus jugadores con nombre y apellido, tomados del
padrón, los horarios de entrenamiento, y el botón para tomar asistencia.

Antes había que saltar entre dos secciones del menú para hacer una sola cosa.
Ahora Asistencia no tiene entrada propia: se entra por la categoría, que es
donde el profe ya está mirando a sus jugadores.

La planilla se toma desde el celular, parado al borde de la cancha, con los dos
botones de cada jugador.

**La clase se identifica con fecha y horario.** El horario sale de los
entrenamientos cargados en la categoría según el día de la semana, no de un
campo nuevo: si el martes entrena de 19 a 20:30, la asistencia del martes es la
de esa clase. Si se elige un día sin entrenamiento programado —un recuperatorio,
un cambio de día— deja cargar igual pero avisa.

La planilla arranca con **todas presentes** y el profe marca solo las que
faltaron. Es al revés de lo que parece intuitivo, pero es lo que pasa en la
práctica: faltan dos o tres, no veinte. Marcar la excepción es mucho más rápido
que confirmar una por una.

Dos estados y nada más: **P**resente y **A**usente. Vino o no vino. Esto es un
deporte, no una escuela: acá no se lleva registro de justificaciones. El campo
de nota aparece solo al marcar la falta, para que la lista no ocupe el doble en
una pantalla de celular.

Se puede volver a un día anterior y corregir: hay un registro por inscripción y
por fecha, garantizado por la base. Si el profe toca "Guardar" dos veces con
mala señal, no quedan dos filas contradictorias del mismo entrenamiento.

Toma asistencia la subcomisión, y el profesor solo en sus categorías. Tesorería
mira pero no toca: la asistencia no es un dato económico.

En **Historial** está el porcentaje de presentes de cada jugador y los últimos
treinta entrenamientos.

---

## Utilería

Inventario de lo que tiene el club: pelotas, redes, camisetas, conos, botiquín.

**Cada fila es un lote, no una unidad.** "12 pelotas" no sirve si cinco están
pinchadas: van dos filas, una de 7 en buen estado y otra de 5 para reparar. Es
la diferencia entre saber cuánto hay y saber con cuánto se puede entrenar el
martes. Arriba de la lista hay un bloque con lo que está en estado regular o
para reparar, que es lo único que hay que mirar seguido.

Cada artículo lleva **dónde está** (depósito, bolso de partidos, casa del
profe): lo que no se sabe dónde está, se pierde. Y puede atarse a una categoría
si es de ella —las camisetas de Sub-15— o quedar como del club.

**Lo que se da de baja no se borra**: queda con estado *De baja*, deja de
contar en los totales y se ve tildando "Ver las de baja". En dos años, cuando
haya que justificar una compra, la pregunta va a ser cuántas pelotas se
rompieron en la temporada.

El inventario lo mira cualquiera del club —el profe necesita saber con cuántas
pelotas cuenta— pero solo la subcomisión lo edita.

---

## Liga

El recorrido es **Liga → equipo → partido**.

**El equipo no es la categoría.** De Sub-15 pueden salir doce jugadores al torneo
y quedar seis entrenando: el equipo es el recorte que compite. Por eso el
plantel se elige de la categoría en vez de heredarse entero, y una misma
categoría puede tener dos equipos —el del regional y el de la liga local— con
planteles distintos.

**El número de camiseta vive en el equipo, no en el partido.** Se asigna una
vez y queda: sirve para saber quién tiene la 7 cuando en diciembre falta una
camiseta. Asignarlo partido por partido obligaba a recargar catorce números
cada sábado, y a los tres partidos nadie lo cargaba más. El tilde de *Devuelta*
se usa al cierre, cuando la camiseta vuelve al club.

En la lista se elige el plantel poniendo un número: la que se deja sin número
no integra el equipo. Solo aparecen las que tienen `compite` tildado.

**Dos jugadores no pueden llevar el mismo número.** La base lo impide, y la
pantalla lo rechaza antes con un mensaje que dice cuál era el número repetido y
de quién. Un número rechazado no borra el que la jugador ya tenía.

**Los partidos se cargan desde el equipo**, con un botón: rival, fecha,
horario, condición y locación. Es donde el profe ya está parado mirando a su
plantel.

Arriba de la Liga está lo único que se mira seguido: **qué camisetas no
volvieron**, con nombre y número.

Arman equipos y cargan partidos la subcomisión y los profesores, cada uno en
sus categorías.

---

## Calendario

Un mes con todo lo que pasa: partidos, reuniones, viajes, torneos y los
vencimientos institucionales.

**Solo el evento es un modelo nuevo.** Los partidos se leen del fixture y los
vencimientos de Institucional, donde ya estaban. Copiarlos al calendario sería
tener dos fechas para lo mismo, y en dos semanas una de las dos estaría mal.

En el celular la grilla del mes se esconde y queda la agenda en vertical: 31
casillas en una pantalla de teléfono no se leen. Los colores del calendario y
de la agenda son los mismos, así que la referencia de abajo sirve para las dos.

El profesor ve los eventos del club y los de sus categorías, no las reuniones
de otra. Los vencimientos institucionales los ve solo la subcomisión, igual que
en el resto del sistema.

### Recordatorios

En el tablero, la lista de "no me olvido de esto": llamar al padre de Martina,
comprar vendas, pedir presupuesto de camisetas.

**Se carga en el mismo lugar donde se lee.** El campo de alta está arriba de la
lista, en el tablero: un recordatorio que exige navegar a otra pantalla para
anotarse no se anota nunca.

La fecha es opcional. Los que tienen fecha van primero y por orden, los sueltos
al final. El que se pasó de fecha queda en rojo con *"Era para el..."*.

Es distinto de un **vencimiento**, que tiene consecuencia institucional y papel
de por medio, y de un **evento**, que ocurre a una hora en un lugar. El
recordatorio es una tarea, y se tilda cuando está hecha. Tildar y destildar es
el mismo botón: tildar de más pasa seguido.

---

## Cuotas y pagos

La cuota cuelga de `Inscripcion`, no de `Alumno`: el arancel depende de la
categoría, y si en marzo estaba en Sub-15 y en julio pasó a Sub-17, el monto de
cada mes tiene que quedar atado a dónde estaba.

**El monto se copia al emitir la cuota**, no se lee de la categoría al
mostrarla. Cuando en septiembre suba el arancel, las cuotas de marzo tienen que
seguir diciendo lo que se cobró en marzo. Un sistema que recalcula el pasado
cada vez que cambia un precio no sirve para rendir cuentas.

**Cuotas → Emitir cuotas del mes** genera una por cada inscripción activa. Es
idempotente: la que ya existe no se toca, así que se puede volver a correr
después de inscribir a alguien y se emite solo la suya. Tiene *Solo simular*,
igual que la importación del padrón.

**El pago es un modelo aparte** porque en un club se paga en partes: la madre
trae la mitad el martes y el resto el sábado. Con un booleano "pagada" esa
realidad no entra, y quien cobra termina anotándolo en un cuaderno. Cada cuota
lleva su lista de pagos con fecha, medio, comprobante y quién cobró.

Estados: *Pendiente*, *Pago parcial*, *Vencida*, *Pagada* y *Exenta* (becas, que
no cuentan como deuda).

Todo el módulo lo ven la subcomisión y tesorería. El profesor queda afuera a
propósito.

---

## Reportes

Mensuales y anuales, por temporada. Cuatro bloques: **participantes**,
**aptos médicos**, **concurrencia** a los entrenamientos y **cuotas**. En el
anual hay además un desglose mes a mes, y cada mes es un link a su propio
reporte.

**Este módulo no tiene modelos**: lee lo que ya cargaron los demás. Un reporte
que guarda sus propios números es un número que se desactualiza — si mañana se
corrige una asistencia mal tomada, el reporte de marzo tiene que cambiar solo.

**Los aptos médicos son a hoy, no al cierre del período.** El sistema guarda la
ficha vigente de cada jugador, no una foto de cómo estaba el padrón cada 30 de
abril. La pantalla lo dice en un aviso para que nadie lea ese número como
histórico. Para tenerlo habría que registrar el historial de estados, y no vale
la pena hasta que alguien lo pida.

Los ven la subcomisión y tesorería.

---

## Checklist del adulto responsable

En la ficha de cada jugador, arriba de todo, hay un bloque con tres renglones:
si es **menor de 18**, y el **nombre** y el **teléfono** del adulto responsable.

**Los tildes son calculados, no marcables.** La edad sale de la fecha de
nacimiento y el responsable, del tutor marcado como contacto principal. Un
tilde que alguien pueda poner sin que el dato esté es justo lo que falla cuando
hay que llamar a una madre desde el borde de la cancha a las nueve de la noche.
Por eso son marcas de estado y no casillas: una casilla invita a tildarla.

Con una menor, que falte el responsable se marca en **rojo** y el bloque avisa
que no debería entrenar. Con una mayor de edad queda como pendiente, en gris:
es deseable pero no obligatorio.

El teléfono trae el botón de WhatsApp al lado, que es como se avisa de verdad.
El adulto responsable se carga desde *Editar datos*, en el bloque de tutores.

---

## Cómo está organizado el menú

Arriba, lo que usa el profe todos los días y a un solo toque: **Tablero,
Padrón, Asistencia, Categorías, Partidos, Utilería**.

Abajo, un grupo plegado llamado **Comisión** con lo que se mira cada tanto:
Calendario, Cuotas, Institucional, Reportes, Seguros, Temporadas y Staff. La
diferencia no es de permisos —eso ya lo resuelven los roles— sino de uso: el
profe entra veinte veces por semana, la comisión una vez cada tanto.

El grupo arranca desplegado si estás parado en alguna de sus pantallas, para no
esconder lo que se está mirando.

**Los permisos se cierran en la vista, no en el menú.** Esconder un link y
dejar la URL abierta no es un permiso: cada pantalla de Comisión rechaza al
profesor aunque escriba la dirección a mano.

### Seguros

Tiene entrada propia porque la actividad con menores y el seguro caído no es un
tema más de la lista institucional. Pero **no es un modelo nuevo**: un seguro ya
es un `Vencimiento` de tipo seguro. Duplicarlo daría dos fechas de vencimiento
para la misma póliza, y en dos semanas una de las dos estaría mal.

---

## Aptos médicos

**No hay módulo de aptos médicos.** El apto vive en la ficha de cada jugador,
que es donde se mira: el estado, las fechas, el profesional, y los botones para
cargarlo o renovarlo.

En el padrón, el filtro **Apto médico → Falta el apto** junta las tres formas de
no poder competir (sin ficha, vencido, no apto), que es la pregunta que se hace
de verdad antes de un partido.

Lo único aparte es el botón **Aptos faltantes (PDF)**: baja un solo archivo con
una ficha en blanco por hoja para cada jugador sin apto vigente, con sus datos ya
impresos. Es el papel que se reparte en el entrenamiento para que las familias
lo lleven al médico. Imprimir de a una a doce jugadores es lo que hace que no se
imprima ninguna.

El profesor recibe solo las de sus categorías.

---

## Administración

La caja del club: qué entró y qué salió, mes a mes y en el año. Dentro de
**Comisión**, al lado de Cobranza.

**Los cobros de cuotas no se cargan acá.** Ya existen como pagos en Cobranza y
este módulo los lee. Cargarlos a mano otra vez daría dos cifras para la misma
plata, y a la tercera semana no coincidirían — que es exactamente el problema
que un sistema contable tiene que evitar.

Entonces acá se carga solo lo que no tiene otro lugar:

- **Egresos**: arbitrajes, indumentaria, viajes, insumos médicos, cuota
  federativa, seguro, mantenimiento, profesores.
- **Ingresos que no son cuotas**: rifas, sponsors, subsidios, alquiler de cancha.

La pantalla muestra ingresos, egresos y saldo del período; **de dónde vino la
plata** separando cuotas de lo demás; **en qué se gastó** por rubro con su
porcentaje; y en la vista anual, el mes a mes con el saldo de cada uno — que es
lo que se lleva a la reunión de comisión.

Cada movimiento guarda fecha, rubro, monto, medio de pago, comprobante, a quién
se le pagó o de quién vino, y quién lo cargó.

### Cuenta corriente por evento

Un movimiento puede atarse a un **evento del calendario** —la rifa del 2 de
septiembre, el viaje al regional— y ahí se arma su cuenta: todo lo que salió,
todo lo que entró, y si dio ganancia o pérdida.

**El evento es el del calendario, no uno nuevo.** La rifa ya tiene su fecha
ahí; tener dos fechas para la misma rifa termina con una de las dos mal. Y el
saldo se calcula, no se guarda: un total guardado se desactualiza en cuanto
alguien corrige un gasto.

En la caja hay un bloque **Cuentas por evento** con el saldo de cada uno, y
desde ahí se entra al detalle.

Lo ven la subcomisión y tesorería.

---

## Roles

| Rol | Ve |
|---|---|
| **Subcomisión** | Todo: padrón, datos clínicos, plata, configuración |
| **Tesorería** | Lo económico; padrón en lectura |
| **Profesor/a** | Sus categorías, asistencia, y el **semáforo** del apto médico |

El profesor no ve montos ni datos clínicos. No es paranoia: son datos de salud
de menores, y en clubes chicos donde circula efectivo la separación de accesos
evita conflictos personales reales.

---

## Acceso

Entra con **Google** o con **usuario y contraseña**, los dos conviven.

**El registro está cerrado.** Este es el punto que más se pasa por alto: si el
signup con Google queda abierto, cualquier persona con una cuenta de Google
entra al sistema. Acá la subcomisión da de alta al usuario desde *Staff*, y
recién entonces ese correo puede entrar.

### Configurar Google

1. [Google Cloud Console](https://console.cloud.google.com) → nuevo proyecto
2. *APIs y servicios* → *Pantalla de consentimiento* → tipo **Externo**
3. *Credenciales* → *Crear credenciales* → **ID de cliente de OAuth** → Aplicación web
4. URIs de redireccionamiento autorizados:
   - `http://127.0.0.1:8000/accounts/google/login/callback/`
   - `https://TU-APP.onrender.com/accounts/google/login/callback/`
5. Copiá el ID y el secreto al `.env`

Si los profes tienen correo del club en Google Workspace, andá con Google
directo. Si son cuentas personales de Gmail funciona igual, pero conviene que
la subcomisión tenga usuario y contraseña de respaldo por si alguien pierde
acceso a su cuenta.

---

## Cargar el padrón

Cuando llegue el listado de deportistas va a venir en Excel o en papel. Cargar
ochenta jugadores a mano es lo que hace que un sistema muera antes de arrancar.

**Padrón → Importar CSV**

1. Descargá el modelo y pegá los datos respetando los nombres de las columnas
2. Guardá como CSV desde Excel o Google Sheets
3. Subilo con **Solo simular** tildado — no guarda nada, te muestra qué haría
4. Si el resultado está bien, volvé a subirlo destildando la simulación

Columnas: `apellido, nombre, dni, fecha_nacimiento, telefono, email, direccion,
localidad, categoria, tutor_nombre, tutor_telefono, tutor_vinculo`

Las primeras cuatro son obligatorias. Fechas en `dd/mm/aaaa`.

---

## Fichas médicas

Dos PDF distintos:

- **Ficha en blanco** — con los datos del jugador ya impresos, para que la
  familia la lleve al médico. Es el que más se va a usar.
- **Ficha completa** — con todo lo cargado. Solo subcomisión.

> Antes de cargar datos: pedile a Carina la ficha que ya armó y ajustá los
> campos de `apps/medico/models.py` a ese formulario. Si el sistema imprime
> algo distinto a lo que las familias empezaron a completar, quedan dos
> formatos conviviendo desde el primer día.

**WeasyPrint en Windows** necesita GTK. Si al generar el PDF te da error,
instalá [GTK for Windows](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer/releases).
En Render funciona sin tocar nada. El sistema no se rompe si falta: avisa y
sigue andando.

---

## Subir a Render

1. Subí el repo a GitHub
2. En Render: *New* → *Blueprint* → apuntá al repo (lee `render.yaml`)
3. Cargá `ADMIN_PASSWORD`. Si la dejás vacía, mirá el log del build: ahí queda
   la contraseña generada
4. Opcionales: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` (login con Google) y
   `CLOUDINARY_URL` (archivos subidos). Sin Cloudinary, en Render los archivos
   se pierden en cada deploy
5. Agregá la URL de Render a los URI de redireccionamiento en Google Cloud

`ALLOWED_HOSTS` no hace falta: el sistema toma el dominio de
`RENDER_EXTERNAL_HOSTNAME`, que Render define solo.

`build.sh` corre `migrate` y `arrancar` en cada deploy. `arrancar` es
idempotente, así que no pisa nada de lo que ya haya cargado. Va ahí porque el
plan gratis de Render no da consola para correrlo a mano.

---

## PWA

Con `manifest.json` ya incluido, el profe agrega el sitio a la pantalla de
inicio del celular y le queda con ícono, sin barra del navegador,
indistinguible de una app.

Los íconos ya están en `static/img/`: `escudo.png` (recortado y con fondo
transparente, se usa en la barra lateral y en el ingreso) e `icono-192.png` /
`icono-512.png` para la pantalla de inicio, sobre fondo navy. Van con fondo y
no transparentes porque iOS rellena de negro lo transparente.

---

## Comandos útiles

```bash
python manage.py arrancar --anio 2027    # abrir la temporada siguiente
python manage.py createsuperuser
python manage.py migrate
```

Exportar el padrón a Excel: **Padrón → Exportar**. La subcomisión se renueva
cada dos años y la próxima gente va a querer sacar sus planillas sin depender
de nadie.

### Copia de seguridad

**Administración → Descargar copia de seguridad** (solo la subcomisión) baja un
archivo `copia-caar-voley-AAAA-MM-DD.json` con todos los datos: padrón,
tutores, fichas médicas, inscripciones, asistencia, cuotas, pagos, sorteos,
caja y usuarios. Conviene bajar una por mes y guardarla fuera de la
computadora de una sola persona. Adentro hay datos de salud de menores: no se
comparte.

Para reconstruir todo en una base nueva (por ejemplo, si se perdió la de
Render):

```bash
python manage.py migrate
python manage.py loaddata copia-caar-voley-AAAA-MM-DD.json
```

Los usuarios vuelven con sus mismas contraseñas. No vienen en la copia: los
archivos subidos (fotos y certificados, que están en Cloudinary) ni las claves
de Google, que se vuelven a cargar en las variables de entorno.

### Portal de jugadores

Cada jugador del padrón crea su cuenta en **/portal/crear-cuenta/** con su DNI,
su fecha de nacimiento (tal como están en la ficha) y una contraseña. Después
entra por la pantalla de siempre con su DNI y esa contraseña.

Desde el portal ve sus cuotas y cuántas chances suma en el sorteo si paga hoy,
avisa un pago subiendo el comprobante, baja recibos y el libre deuda, ve el
estado de su apto y manda uno nuevo, y ve sus números del sorteo.

- **Una cuenta de jugador solo entra al portal** (`apps/portal/middleware.py`).
  No ve el padrón, ni otros jugadores, ni datos clínicos.
- **Registro:** DNI + fecha de nacimiento, con intentos fallidos limitados. Si
  alguien creó la cuenta con datos ajenos, en la ficha del jugador está
  **Dar de baja la cuenta** y el jugador se registra de nuevo. Lo mismo si
  perdió la contraseña.
- **Pagos:** el que sube el jugador cuenta al instante, con la fecha del día en
  que lo sube (no se elige: es la que cuenta para el sorteo). Queda marcado como
  "Cargado por el jugador" con el comprobante adjunto. Tesorería los filtra en
  Cobranza (Pagos → Cargados por jugadores) y anula los que no correspondan.
- **Aptos:** el certificado queda pendiente hasta que la subcomisión lo revisa
  desde el Tablero o la ficha, carga los datos y lo aprueba (o lo rechaza con
  un motivo que el jugador ve).
- Comprobantes y certificados se guardan privados (ver `apps/core/almacenamiento.py`).

### Recuperar la contraseña por correo

En la pantalla de entrada, **¿Olvidaste tu contraseña?** manda un link para
elegir una nueva. El link vale 2 horas y sirve una sola vez. Llega al correo
de la cuenta: al crear la cuenta del portal el correo es obligatorio, y las
cuentas que no lo tienen lo cargan desde el portal (Cargar correo).

Para que los mails salgan hay que cargar en Render (Environment) los datos de
una cuenta de envío. Con Gmail:

| Variable | Valor |
|---|---|
| `EMAIL_HOST` | `smtp.gmail.com` |
| `EMAIL_HOST_USER` | la cuenta de Gmail del club |
| `EMAIL_HOST_PASSWORD` | una **contraseña de aplicación** de esa cuenta (Cuenta de Google → Seguridad → Verificación en 2 pasos → Contraseñas de aplicaciones). No la contraseña normal. |
| `DEFAULT_FROM_EMAIL` | `CAAR Vóley <la-cuenta@gmail.com>` |

Mientras `EMAIL_HOST` esté vacío, la pantalla avisa que el envío no está
configurado y que hay que pedirle a la subcomisión que dé de baja la cuenta
para crearla de nuevo. En la compu, los mails se muestran en la terminal.

### Permisos por usuario y registro de actividad

**Staff** (solo lo ve la administradora del sistema, el superusuario) es donde
se crean los usuarios de la comisión y se define qué ve cada uno. Para cada
sección se elige: **No la ve** (no aparece en el menú ni se puede entrar),
**Ve** (mira sin poder cambiar nada) o **Edita**. El rol tilda los permisos
típicos como punto de partida. Los profes, además, ven solo a los jugadores de
sus categorías. El control está centralizado en `apps/usuarios/middleware.py`
y las secciones en `apps/usuarios/permisos.py`.

Al crear un usuario se le pone una **contraseña provisoria**; la primera vez
que entra, la app le pide elegir una propia.

**Actividad** (también solo para la administradora) registra quién hizo qué y
cuándo: cobros, anulaciones, cambios en fichas, descargas de datos sensibles,
ingresos e intentos fallidos. No se puede borrar desde la app.
