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
| 2 | Padrón de alumnas + ficha individual | Listo |
| 3 | Temporadas y categorías | Listo |
| 4 | Fichas médicas + PDF descargable | Listo |
| 13 | Soporte institucional (vencimientos) | Adelantado |
| 5 | Cuotas y pagos | Siguiente |
| 6 | Asistencia | Siguiente |

El módulo 13 se adelantó a propósito: el seguro de la actividad está vencido y
la competencia arranca el segundo fin de semana de agosto. Un apto médico
vencido es un problema; la actividad con menores y el seguro caído es otra
escala de problema.

---

## Cómo está armado

```
Alumno ──┬── FichaMedica          datos de la persona
         ├── Tutor
         └── Inscripcion          alumna + temporada + categoría
                  ├── Cuota            (módulo 5)
                  ├── Asistencia       (módulo 6)
                  └── Convocatoria     (módulo 9)
```

**Por qué existe `Inscripcion` en el medio.** Una chica puede jugar en Sub-17 y
sumar en Mayores.

- **Cuota** → el arancel depende de la categoría. Si en marzo estaba en Sub-15
  y en julio pasó a Sub-17, el monto cambió. Colgada de `Alumno` a secas, no hay
  forma de saber qué arancel correspondía cada mes.
- **Asistencia** → faltó el martes, ¿a Sub-17 o a Mayores? Sin `Inscripcion`
  esa pregunta no tiene respuesta.
- **Convocatoria** → es al plantel de una categoría, no a la persona.

El año que viene se crea la Temporada 2027, se reinscribe a las chicas, y todo
2026 queda intacto y consultable.

En la pantalla nada de esto se nota: se entra a la ficha de la alumna y se ve
todo junto.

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
entra al sistema. Acá la subcomisión da de alta al usuario desde *Equipo*, y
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
ochenta chicas a mano es lo que hace que un sistema muera antes de arrancar.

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

- **Ficha en blanco** — con los datos de la alumna ya impresos, para que la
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
