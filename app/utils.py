"""Utilidades compartidas: imágenes, slugs, QR, correo, fechas."""
from __future__ import annotations

import hashlib
import io
import re
import secrets
import smtplib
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

    filename = f"{uuid.uuid4().hex}.webp"
    img.save(upload_dir() / filename, "WEBP", quality=85, method=4)
    return filename


def delete_image(filename: str | None) -> None:
    if not filename or "/" in filename or "\\" in filename:
        return
    path = upload_dir() / filename
    try:
        path.unlink(missing_ok=True)
    except OSError:
        current_app.logger.warning("No se pudo borrar la imagen %s", filename)


def image_url(filename: str | None, default: str = "img/vela.svg") -> str:
    if not filename:
        return url_for("static", filename=default)
    if filename.startswith("static:"):
        return url_for("static", filename=filename.removeprefix("static:"))
    return url_for("memorials.uploaded_file", filename=filename)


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
    cfg = current_app.config
    if not cfg.get("MAIL_SERVER"):
        current_app.logger.warning("Correo no configurado. Para: %s | %s\n%s", to, subject, body)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.get("MAIL_FROM") or cfg.get("MAIL_USERNAME")
    msg["To"] = to
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"], timeout=15) as smtp:
            if cfg.get("MAIL_USE_TLS"):
                smtp.starttls()
            if cfg.get("MAIL_USERNAME"):
                smtp.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
            smtp.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError):
        current_app.logger.exception("Fallo al enviar correo a %s", to)
        return False
