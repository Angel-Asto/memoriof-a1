# InMemoryOf — Homenajes con código QR

Plataforma web para crear páginas en memoria de personas y mascotas. Cada homenaje tiene su
código QR para lápidas, nichos o urnas: quien lo escanea conoce su historia, ve fotos y videos,
enciende una vela y deja un mensaje a la familia.

## Funcionalidades

**Sitio comercial**
- Portada con propuesta de valor, "cómo funciona", planes con precios, preguntas frecuentes y un homenaje de ejemplo.
- Formulario de contacto guardado en la base de datos (con aviso opcional por correo) y botón de WhatsApp.
- Páginas de privacidad y términos, `sitemap.xml`, `robots.txt` y etiquetas Open Graph para compartir.

**Homenajes** (`/m/<slug>`)
- Portada con foto, fechas y epitafio; cuatro estilos de portada (bosque, cielo, jardín, noche).
- Biografía, línea de vida, galería con visor a pantalla completa (teclado y gestos) y videos de YouTube.
- Velas y flores virtuales (una por visitante al día), libro de condolencias moderado.
- Homenajes privados protegidos con código de acceso.
- Código QR en PNG y SVG (vectorial, para grabado láser). Botones para compartir.

**Panel del cliente** (`/panel`)
- Crear, editar y eliminar homenajes; subir varias fotos a la vez, ordenarlas, describirlas y elegir la principal.
- Moderar mensajes (publicar, ocultar, eliminar). Estadísticas de visitas, velas, flores y mensajes.
- Cambio y recuperación de contraseña por correo.

**Administración** (`/admin`)
- Métricas del negocio, solicitudes de contacto (marcar como atendidas), clientes y homenajes.

## Seguridad

- Contraseñas con hash (scrypt); política de contraseña mínima; cambiarla cierra las demás sesiones.
- Protección CSRF en todos los formularios y acciones.
- Límite de intentos (login, registro, mensajes, contacto, velas) contra fuerza bruta y spam, más campo trampa anti-bots.
- Control de propiedad en cada acción del panel (evita que un usuario edite homenajes ajenos).
- Cabeceras de seguridad: CSP estricta sin scripts en línea, `X-Frame-Options`, `nosniff`, HSTS bajo HTTPS, etc.
- Fotos verificadas por contenido (no por extensión), re-codificadas a WEBP con nombre aleatorio y **sin metadatos EXIF/GPS**.
- URLs de homenaje no adivinables; no se guardan IPs de visitantes (solo un hash).
- Sin redirecciones abiertas; mensajes de error que no revelan si un correo está registrado.
- Secretos solo por variables de entorno; `SECRET_KEY` obligatoria en producción.

## Puesta en marcha (desarrollo)

Requisitos: Python 3.11 o superior.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
flask --app wsgi db upgrade
flask --app wsgi seed-demo
python run.py
```

Abre http://localhost:5000. Para crear tu usuario administrador:

```powershell
flask --app wsgi create-admin
```

Pruebas automáticas:

```powershell
pytest -q
```

## Base de datos

Por defecto usa SQLite (`instance/inmemoryof.db`). Para MySQL/MariaDB define en `.env`:

```
DATABASE_URL=mysql+pymysql://usuario:clave@host:3306/inmemoryof?charset=utf8mb4
```

y ejecuta `flask --app wsgi db upgrade`. Los cambios de esquema se gestionan con migraciones
(`flask --app wsgi db migrate -m "descripción"`), nunca a mano.

Tablas: `users`, `memorials`, `photos`, `videos`, `timeline_events`, `condolences`, `tributes`, `contact_messages`.

## Producción

```powershell
docker build -t inmemoryof .
docker run -p 8000:8000 --env-file .env -v inmemoryof-data:/app/instance inmemoryof
```

Checklist mínimo:
1. `APP_ENV=production`, `SECRET_KEY` aleatoria, `PUBLIC_BASE_URL` con tu dominio (los QR dependen de él).
2. Servir detrás de HTTPS (`BEHIND_PROXY=true` si hay Nginx, Render, Railway, etc.).
3. Base de datos gestionada con respaldos diarios y volumen persistente para `instance/uploads`.
4. Configurar el correo (`MAIL_*`) para la recuperación de contraseñas.
5. Si corres varios procesos, usa Redis para `RATELIMIT_STORAGE_URI`.

## Video tutorial

[`docs/video/inmemoryof-tutorial.mp4`](docs/video/inmemoryof-tutorial.mp4): recorrido narrado de 2:28 min, en
19 pasos, desde la portada hasta la moderación de mensajes. El guion está en [`docs/video/guion.md`](docs/video/guion.md).

Para regenerarlo después de cambiar el diseño (usa Microsoft Edge y la voz en español de Windows):

```powershell
pip install -r requirements-dev.txt
python tools/make_video.py
```

**Reel para TikTok / Instagram** — [`docs/video/inmemoryof-reel.mp4`](docs/video/inmemoryof-reel.mp4): vertical
1080x1920, 34 s, voz neuronal dinámica y subtítulos palabra por palabra.

```powershell
python tools/make_reel.py                                  # voz por defecto: es-MX-JorgeNeural
python tools/make_reel.py --voz es-CL-LorenzoNeural        # voz chilena
python tools/make_reel.py --voz es-MX-DaliaNeural --velocidad +25%
```

El guion está al inicio de `tools/make_reel.py` (lista `SCRIPT`). La voz usa el servicio de lectura en voz alta
de Microsoft Edge (necesita internet).

**Reel emotivo** — [`docs/video/inmemoryof-reel-emotivo.mp4`](docs/video/inmemoryof-reel-emotivo.mp4): vertical, 61 s,
voz solemne, música original de piano (compuesta con código, libre de derechos) y fotos que pasan de blanco y negro
a color. Guion en la lista `SCRIPT` de `tools/make_reel_emotivo.py`.

```powershell
python tools/make_reel_emotivo.py
python tools/make_reel_emotivo.py --voz es-CL-LorenzoNeural --velocidad -6% --tono -4Hz
```

`tools/make_og_image.py` regenera la imagen que aparece al compartir el sitio en WhatsApp o Facebook.

## Estructura

```
app/
  __init__.py      fábrica de la app, cabeceras de seguridad, errores, comandos CLI
  config.py        configuración por entorno
  models.py        modelos de base de datos
  forms.py         formularios y validaciones
  main.py          portada, contacto, legales, SEO, /health
  memorials.py     páginas públicas de homenaje, velas, mensajes, QR, fotos
  auth.py          registro, ingreso, recuperación de contraseña
  dashboard.py     panel del cliente
  admin.py         panel de administración
  catalog.py       planes, precios y preguntas frecuentes (editable)
  templates/ static/
migrations/        migraciones de base de datos (Alembic)
tests/             pruebas automáticas
tools/             generadores del video tutorial y de la imagen para redes
docs/video/        video tutorial, guion y portada
legacy/            versiones anteriores (prototipo estático y backend v1), solo como referencia
TAREAS.md          tablero de tareas del emprendimiento
```
