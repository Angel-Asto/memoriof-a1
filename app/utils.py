"""Utilidades compartidas: imágenes, slugs, QR, correo, fechas."""
from __future__ import annotations

import hashlib
import io
import re
import secrets
import smtplib
import threading
import time
import unicodedata
import uuid
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import qrcode
import qrcode.image.svg
from flask import current_app, request, url_for
from PIL import Image, ImageOps, UnidentifiedImageError

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP", "GIF", "MPO"}
THUMB_SIDE = 640
THUMB_SUFFIX = "_t.webp"


# ---------------------------------------------------------------- texto / slugs
def slugify(text: str, max_len: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:max_len].strip("-") or "homenaje"


def unique_slug(full_name: str) -> str:
    """Slug legible + sufijo aleatorio: no se pueden adivinar ni enumerar las URLs."""
    from .models import Memorial

    base = slugify(full_name, 60)
    while True:
        candidate = f"{base}-{secrets.token_hex(3)}"
        if not Memorial.query.filter_by(slug=candidate).first():
            return candidate


def fecha_larga(value) -> str:
    if not value:
        return ""
    return f"{value.day} de {MESES[value.month - 1]} de {value.year}"


# ---------------------------------------------------------------- privacidad
def client_ip() -> str:
    return request.remote_addr or "0.0.0.0"


def ip_hash() -> str:
    """Hash de la IP con la SECRET_KEY: sirve para anti-spam sin guardar la IP real."""
    secret = current_app.config["SECRET_KEY"].encode()
    return hashlib.sha256(secret + client_ip().encode()).hexdigest()


def visitor_hash() -> str:
    """Identificador anónimo del visitante (cookie de sesión firmada).

    Se usa para "una vela por persona al día" sin depender de la IP: en un funeral
    muchas personas comparten la misma red (wifi o datos móviles).
    """
    from flask import session

    vid = session.get("vid")
    if not vid:
        vid = secrets.token_hex(16)
        session["vid"] = vid
        session.permanent = True
    secret = current_app.config["SECRET_KEY"].encode()
    return hashlib.sha256(secret + b"visitor:" + vid.encode()).hexdigest()


def is_safe_next(target: str | None) -> bool:
    """Evita redirecciones abiertas en el parámetro ?next=."""
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/") and not target.startswith("//")


# ---------------------------------------------------------------- imágenes
class InvalidImage(ValueError):
    pass


def upload_dir() -> Path:
    path = Path(current_app.config["UPLOAD_FOLDER"])
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_image(file_storage, max_side: int | None = None) -> str:
    """Valida, normaliza y guarda una imagen subida.

    - Verifica que realmente sea una imagen (no se confía en la extensión).
    - Corrige la orientación y elimina metadatos EXIF (incluida la ubicación GPS).
    - Redimensiona y re-codifica a WEBP con un nombre aleatorio.
    """
    max_side = max_side or current_app.config["IMAGE_MAX_SIDE"]
    try:
        Image.MAX_IMAGE_PIXELS = 50_000_000  # protección contra "bombas" de descompresión
        img = Image.open(file_storage.stream)
        if img.format not in ALLOWED_IMAGE_FORMATS:
            raise InvalidImage("Formato no permitido. Usa JPG, PNG, WEBP o GIF.")
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise InvalidImage("El archivo no es una imagen válida.") from exc

    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
    img.thumbnail((max_side, max_side))

    stem = uuid.uuid4().hex
    filename = f"{stem}.webp"
    img.save(upload_dir() / filename, "WEBP", quality=85, method=4)
    # Miniatura para galerías y tarjetas: evita descargar 1800 px para mostrar 200 px.
    thumb = img.copy()
    thumb.thumbnail((THUMB_SIDE, THUMB_SIDE))
    thumb.save(upload_dir() / f"{stem}{THUMB_SUFFIX}", "WEBP", quality=80, method=4)
    return filename


def delete_image(filename: str | None) -> None:
    if not filename or "/" in filename or "\\" in filename or filename.startswith("static:"):
        return
    for name in (filename, thumb_name(filename)):
        try:
            (upload_dir() / name).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning("No se pudo borrar la imagen %s", name)


def thumb_name(filename: str) -> str:
    return filename.removesuffix(".webp") + THUMB_SUFFIX


def original_name(filename: str) -> str:
    """Nombre de la imagen original a partir de su miniatura (o de sí misma)."""
    if filename.endswith(THUMB_SUFFIX):
        return filename.removesuffix(THUMB_SUFFIX) + ".webp"
    return filename


def image_url(filename: str | None, default: str = "img/vela.svg") -> str:
    if not filename:
        return url_for("static", filename=default)
    if filename.startswith("static:"):
        return url_for("static", filename=filename.removeprefix("static:"))
    return url_for("memorials.uploaded_file", filename=filename)


def thumb_url(filename: str | None, default: str = "img/vela.svg") -> str:
    """URL de la miniatura; si no existe (fotos antiguas o de demo) usa la original."""
    if not filename or filename.startswith("static:"):
        return image_url(filename, default)
    if (upload_dir() / thumb_name(filename)).exists():
        return url_for("memorials.uploaded_file", filename=thumb_name(filename))
    return image_url(filename, default)


# ---------------------------------------------------------------- videos
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def parse_youtube_id(url: str) -> str | None:
    url = (url or "").strip()
    if _YT_ID.match(url):
        return url
    try:
        parsed = urlparse(url)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    candidate = None
    if host == "youtu.be":
        candidate = parsed.path.lstrip("/").split("/")[0]
    elif host in {"youtube.com", "youtube-nocookie.com", "music.youtube.com"}:
        if parsed.path == "/watch":
            candidate = parse_qs(parsed.query).get("v", [None])[0]
        else:
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in {"embed", "shorts", "live", "v"}:
                candidate = parts[1]
    return candidate if candidate and _YT_ID.match(candidate) else None


# ---------------------------------------------------------------- QR
def public_memorial_url(memorial) -> str:
    base = current_app.config.get("PUBLIC_BASE_URL")
    path = url_for("memorials.view", slug=memorial.slug)
    if base:
        return base + path
    return url_for("memorials.view", slug=memorial.slug, _external=True)


def make_qr(data: str, kind: str = "png") -> bytes:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=12, border=4)
    qr.add_data(data)
    qr.make(fit=True)
    buffer = io.BytesIO()
    if kind == "svg":
        qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).save(buffer)
    else:
        qr.make_image(fill_color="#1f1a17", back_color="white").save(buffer)
    return buffer.getvalue()


# ---------------------------------------------------------------- correo
def send_email(to: str, subject: str, body: str) -> bool:
    """Envía un correo en segundo plano para no bloquear la petición del usuario.

    Devuelve False si el correo no está configurado (se escribe en el log).
    """
    cfg = current_app.config
    if not cfg.get("MAIL_SERVER"):
        current_app.logger.warning("Correo no configurado. Para: %s | %s\n%s", to, subject, body)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.get("MAIL_FROM") or cfg.get("MAIL_USERNAME")
    msg["To"] = to
    msg.set_content(body)
    app = current_app._get_current_object()
    if cfg.get("TESTING"):
        _deliver(app, msg)
    else:
        threading.Thread(target=_deliver, args=(app, msg), daemon=True, name="mail").start()
    return True


def _deliver(app, msg: EmailMessage, attempts: int = 3) -> None:
    cfg = app.config
    for attempt in range(1, attempts + 1):
        try:
            with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=15) as smtp:
                if cfg.get("MAIL_USE_TLS"):
                    smtp.starttls()
                if cfg.get("MAIL_USERNAME"):
                    smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                smtp.send_message(msg)
            return
        except smtplib.SMTPAuthenticationError:
            app.logger.exception("Credenciales SMTP inválidas; no se reintenta (para: %s)", msg["To"])
            return
        except (smtplib.SMTPException, OSError):
            app.logger.warning("Fallo al enviar correo a %s (intento %s/%s)", msg["To"], attempt, attempts)
            if attempt < attempts:
                time.sleep(2 ** attempt)
    app.logger.error("No se pudo enviar el correo a %s tras %s intentos", msg["To"], attempts)
