# Tablero de tareas — InMemoryOf

Leyenda de prioridad: 🔴 alta (bloquea el lanzamiento) · 🟡 media · 🟢 baja / crecimiento.

## ✅ Hecho (rama `mejoras-plataforma`, diciembre 2026)

- [x] Reconstruir el backend con Flask + SQLAlchemy + migraciones (SQLite en desarrollo, MySQL en producción).
- [x] Eliminar del repositorio la contraseña de la base de datos (`config/.env`) y agregar `.gitignore`.
- [x] Quitar `debug=True` fijo; configuración por entorno con `.env.example`.
- [x] Cuentas de cliente: registro, ingreso, salir, recuperación y cambio de contraseña.
- [x] Panel del cliente: crear/editar/eliminar homenajes, fotos múltiples, videos, línea de vida, moderación de mensajes.
- [x] Página de homenaje rediseñada: portada, biografía, línea de vida, galería con visor, videos, velas y flores, mensajes.
- [x] Homenajes privados con código de acceso.
- [x] Generación de código QR (PNG y SVG para grabado).
- [x] Portada comercial: cómo funciona, planes, ejemplo, preguntas frecuentes, contacto guardado en BD.
- [x] Panel de administración con métricas, contactos, clientes y homenajes.
- [x] Seguridad: CSRF, límites de intentos, anti-bots, CSP, control de propiedad, fotos sin GPS, contraseñas con hash.
- [x] Corregir bug de `script.js` (buscaba `#message-form` que no existía y rompía la página).
- [x] Redirección de URLs antiguas `/homenaje/<id>` a la nueva dirección (sirve para QR ya impresos si se importan los datos antiguos conservando sus IDs).
- [x] 21 pruebas automáticas + integración continua en GitHub Actions + Dockerfile.

## 🔴 Antes de lanzar

- [ ] **Definir precios reales** en `app/catalog.py` (los actuales son de referencia: $19.990 / $39.990 / $29.990).
- [ ] **Completar contacto** en `.env`: `CONTACT_EMAIL`, `WHATSAPP_NUMBER`, `INSTAGRAM_URL`, `FACEBOOK_URL`, `TIKTOK_URL`.
- [ ] **Comprar dominio** (ej. `inmemoryof.cl` en NIC Chile) y fijar `PUBLIC_BASE_URL` — los QR impresos dependen de él.
- [ ] **Elegir hosting** (Render, Railway o un VPS) con HTTPS, base de datos gestionada y respaldos diarios.
- [ ] **Configurar correo** (`MAIL_*`, p. ej. Zoho Mail, Brevo o Google Workspace) para recuperar contraseñas.
- [ ] Crear el administrador en producción: `flask --app wsgi create-admin`.
- [ ] **Revisión legal** de las páginas de privacidad y términos (Ley 19.628 y Ley del Consumidor).
- [ ] Pedir permiso a la familia de María Inés para usar su homenaje como ejemplo público (o reemplazarlo).
- [ ] Rotar la contraseña de MySQL que estuvo publicada en GitHub (`config/.env`) si se usó en algún servidor.

## 🟡 Siguiente etapa (ventas)

- [ ] Pagos en línea con **Mercado Pago o Flow** (Webpay) y activación automática del homenaje al pagar.
- [ ] Carrito / pedido de placas: dirección de despacho, estado del pedido (en producción, enviado, entregado).
- [ ] Proveedor de **placas de acero y madera grabadas con láser**: costos, tiempos y fotos reales del producto.
- [ ] Reemplazar las imágenes de portada por fotos propias de placas instaladas.
- [ ] Aviso por correo al dueño cuando llega un mensaje nuevo para revisar.
- [ ] Analítica respetuosa de la privacidad (Plausible o Umami) para medir visitas y conversiones.
- [ ] Convenios con funerarias, cementerios y veterinarias (plan "empresa" con varios homenajes por cuenta).

## 🟢 Mejoras futuras

- [ ] Coadministradores: invitar a otros familiares a editar el homenaje.
- [ ] Música de fondo opcional y álbumes de fotos por etapa de vida.
- [ ] Recordatorios de aniversario (cumpleaños y fecha de partida) por correo a la familia.
- [ ] Versión en inglés.
- [ ] Almacenamiento de fotos en la nube (S3 / Cloudflare R2) cuando crezca el volumen.
- [ ] Verificación de correo al registrarse y autenticación en dos pasos para administradores.
- [ ] Exportar el homenaje a PDF para imprimir.
