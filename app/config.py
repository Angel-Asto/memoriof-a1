"""Configuración de la aplicación.

Todo lo sensible se lee de variables de entorno (archivo `.env` en desarrollo).
Nunca subas el archivo `.env` al repositorio: usa `.env.example` como plantilla.
"""
import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-solo-para-desarrollo-cambiar")

    # Base de datos: SQLite por defecto; en producción usa MySQL/MariaDB o PostgreSQL:
    #   DATABASE_URL=mysql+pymysql://usuario:clave@host:3306/inmemoryof?charset=utf8mb4
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'instance' / 'inmemoryof.db').as_posix()}"
    )
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Archivos subidos (fotos). Fuera de /static para controlar el acceso.
    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", str(BASE_DIR / "instance" / "uploads"))
    MAX_CONTENT_LENGTH = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024
    MAX_PHOTOS_PER_MEMORIAL = int(os.getenv("MAX_PHOTOS_PER_MEMORIAL", "60"))
    IMAGE_MAX_SIDE = 1800

    # Sesiones y cookies
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    REMEMBER_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_DURATION = timedelta(days=30)
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Caché del navegador para /static (CSS y JS llevan versión automática en la URL)
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(days=7)

    # CSRF
    WTF_CSRF_TIME_LIMIT = 60 * 60 * 8

    # Límite de peticiones (anti-spam / fuerza bruta)
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_DEFAULT = "3000 per hour"
    RATELIMIT_HEADERS_ENABLED = True

    # Datos públicos del negocio
    SITE_NAME = os.getenv("SITE_NAME", "InMemoryOf")
    PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "")
    WHATSAPP_NUMBER = os.getenv("WHATSAPP_NUMBER", "")  # formato internacional sin "+", ej. 56912345678
    INSTAGRAM_URL = os.getenv("INSTAGRAM_URL", "")
    FACEBOOK_URL = os.getenv("FACEBOOK_URL", "")
    TIKTOK_URL = os.getenv("TIKTOK_URL", "")

    # Correo (recuperación de contraseña y avisos). Si no se configura, los
    # correos se escriben en el log del servidor.
    MAIL_SERVER = os.getenv("MAIL_SERVER", "")
    MAIL_PORT = int(os.getenv("MAIL_PORT", "587"))
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_USE_TLS = _bool("MAIL_USE_TLS", True)
    MAIL_FROM = os.getenv("MAIL_FROM", "")

    # Detrás de un proxy (Nginx, Render, Railway...) para obtener la IP real
    BEHIND_PROXY = _bool("BEHIND_PROXY", False)

    TESTING = False
    DEBUG = False


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    SESSION_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)
    REMEMBER_COOKIE_SECURE = _bool("SESSION_COOKIE_SECURE", True)
    PREFERRED_URL_SCHEME = "https"


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
