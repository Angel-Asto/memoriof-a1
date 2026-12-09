"""InMemoryOf — plataforma de homenajes con código QR."""
from __future__ import annotations

import logging
import os
from pathlib import Path

import click
from sqlalchemy import event
from sqlalchemy.engine import Engine
from dotenv import load_dotenv
import secrets
import time

from flask import Flask, g, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix

from .config import BASE_DIR, CONFIGS
from .extensions import csrf, db, limiter, login_manager, migrate

load_dotenv(BASE_DIR / ".env")


def create_app(config_name: str | None = None, overrides: dict | None = None) -> Flask:
    config_name = config_name or os.getenv("FLASK_ENV_NAME") or os.getenv("APP_ENV", "development")
    app = Flask(__name__, instance_path=str(BASE_DIR / "instance"))
    app.config.from_object(CONFIGS[config_name])
    app.config.update(overrides or {})
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    if config_name == "production" and app.config["SECRET_KEY"].startswith("dev-"):
        raise RuntimeError("Define SECRET_KEY en el entorno antes de iniciar en producción.")

    if app.config["BEHIND_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)
    csrf.init_app(app)
    login_manager.init_app(app)
    limiter.init_app(app)

    @limiter.request_filter
    def _skip_static():
        # Archivos estáticos y fotos no cuentan para el límite general.
        return request.endpoint in {"static", "memorials.uploaded_file"}

    from . import models  # noqa: F401  (registra los modelos)
    from .admin import bp as admin_bp
    from .auth import bp as auth_bp
    from .dashboard import bp as dashboard_bp
    from .main import bp as main_bp
    from .memorials import bp as memorials_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(memorials_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(admin_bp)

    _register_template_helpers(app)
    _register_request_logging(app)
    _register_security_headers(app)
    _register_error_handlers(app)
    _register_cli(app)
    return app


@event.listens_for(Engine, "connect")
def _sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite no aplica las claves foráneas (ON DELETE CASCADE) si no se activa."""
    if type(dbapi_connection).__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _register_request_logging(app: Flask) -> None:
    """ID de petición (X-Request-ID) y una línea de log por petición con su duración."""
    access_log = logging.getLogger("inmemoryof.access")

    @app.before_request
    def start_timer():
        incoming = request.headers.get("X-Request-ID", "")
        g.request_id = incoming[:64] if incoming.replace("-", "").isalnum() else secrets.token_hex(8)
        g.started = time.perf_counter()

    @app.after_request
    def log_request(response):
        rid = getattr(g, "request_id", "-")
        response.headers["X-Request-ID"] = rid
        if request.endpoint not in {"static", "memorials.uploaded_file", "main.health"}:
            ms = (time.perf_counter() - getattr(g, "started", time.perf_counter())) * 1000
            access_log.info("rid=%s method=%s path=%s status=%s ms=%.1f", rid, request.method,
                            request.path, response.status_code, ms)
        return response


@login_manager.user_loader
def load_user(user_key: str):
    from .models import User

    try:
        user_id, token = user_key.split(":", 1)
        user = db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None
    if user and user.session_token == token:
        return user
    return None


def _register_template_helpers(app: Flask) -> None:
    from .catalog import clp
    from .utils import fecha_larga, image_url, thumb_url

    app.jinja_env.filters["fecha"] = fecha_larga
    app.jinja_env.filters["clp"] = clp
    app.jinja_env.globals["image_url"] = image_url
    app.jinja_env.globals["thumb_url"] = thumb_url

    static_root = Path(app.static_folder)

    def asset_url(filename: str) -> str:
        """URL de un recurso estático con versión según su fecha: el navegador
        lo guarda en caché pero descarga la versión nueva tras cada cambio."""
        try:
            version = int((static_root / filename).stat().st_mtime)
        except OSError:
            version = 0
        return url_for("static", filename=filename, v=version)

    app.jinja_env.globals["asset_url"] = asset_url

    @app.context_processor
    def inject_site():
        cfg = app.config
        wa = cfg["WHATSAPP_NUMBER"]
        return {
            "site": {
                "name": cfg["SITE_NAME"],
                "email": cfg["CONTACT_EMAIL"],
                "whatsapp": wa,
                "whatsapp_url": f"https://wa.me/{wa}" if wa else "",
                "instagram": cfg["INSTAGRAM_URL"],
                "facebook": cfg["FACEBOOK_URL"],
                "tiktok": cfg["TIKTOK_URL"],
            }
        }


CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: https://i.ytimg.com",
        "frame-src https://www.youtube-nocookie.com",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    ]
)


def _register_security_headers(app: Flask) -> None:
    @app.after_request
    def set_headers(response):
        h = response.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if request.is_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        # Páginas con sesión o privadas: que no queden en cachés compartidas.
        if request.blueprint in {"auth", "dashboard", "admin"}:
            h["Cache-Control"] = "no-store"
        return response


def _register_error_handlers(app: Flask) -> None:
    def render_error(code: int, title: str, text: str):
        return render_template("errors/error.html", code=code, title=title, text=text), code

    @app.errorhandler(400)
    def bad_request(e):
        return render_error(400, "Solicitud no válida", "Revisa los datos e inténtalo de nuevo.")

    @app.errorhandler(CSRFError)
    def csrf_error(e):
        return render_error(400, "La sesión expiró", "Recarga la página e inténtalo nuevamente.")

    @app.errorhandler(403)
    def forbidden(e):
        return render_error(403, "Acceso restringido", "No tienes permiso para ver esta página.")

    @app.errorhandler(404)
    def not_found(e):
        return render_error(404, "Página no encontrada", "El homenaje o la página que buscas no existe o fue movida.")

    @app.errorhandler(413)
    def too_large(e):
        return render_error(413, "Archivo demasiado grande", "Las fotos pueden pesar hasta "
                            f"{app.config['MAX_CONTENT_LENGTH'] // (1024 * 1024)} MB en total por envío.")

    @app.errorhandler(429)
    def too_many(e):
        return render_error(429, "Demasiados intentos", "Espera unos minutos antes de volver a intentarlo.")

    @app.errorhandler(500)
    def server_error(e):
        db.session.rollback()
        return render_error(500, "Algo salió mal", "Ya registramos el problema. Inténtalo de nuevo más tarde.")


def _register_cli(app: Flask) -> None:
    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", prompt=True, default="Administrador")
    @click.password_option()
    def create_admin(email: str, name: str, password: str):
        """Crea (o promueve) un usuario administrador."""
        from .models import User

        email = email.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(email=email, name=name)
            db.session.add(user)
        user.role = "admin"
        user.set_password(password)
        db.session.commit()
        click.echo(f"Administrador listo: {email}")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Crea el homenaje de demostración (María Inés) con sus fotos."""
        from .seed import seed_demo as run

        click.echo(run())
