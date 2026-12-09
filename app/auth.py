"""Registro, inicio de sesión y recuperación de contraseña."""
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, limiter
from .forms import ChangePasswordForm, ForgotPasswordForm, LoginForm, RegisterForm, ResetPasswordForm
from .models import User, utcnow
from .utils import is_safe_next, send_email

bp = Blueprint("auth", __name__, url_prefix="/cuenta")

RESET_MAX_AGE = 60 * 60  # 1 hora
# Hash ficticio para igualar tiempos cuando el correo no existe (evita enumerar usuarios).
_DUMMY_HASH = generate_password_hash("contraseña-ficticia-para-tiempos")


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="password-reset")


@bp.route("/registro", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.home"))
    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.lower()
        if User.query.filter_by(email=email).first():
            form.email.errors.append("Ya existe una cuenta con ese correo. ¿Quieres iniciar sesión?")
        else:
            user = User(email=email, name=form.name.data)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()
            login_user(user)
            flash(f"¡Bienvenido/a, {user.name}! Ya puedes crear tu primer homenaje.", "success")
            return redirect(url_for("dashboard.home"))
    return render_template("auth/register.html", form=form)


@bp.route("/ingresar", methods=["GET", "POST"])
@limiter.limit("10 per 15 minutes", methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.home"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user:
            valid = user.check_password(form.password.data)
        else:
            check_password_hash(_DUMMY_HASH, form.password.data)
            valid = False
        if user and valid and user.is_active:
            login_user(user, remember=form.remember.data)
            user.last_login_at = utcnow()
            db.session.commit()
            next_url = request.args.get("next")
            return redirect(next_url if is_safe_next(next_url) else url_for("dashboard.home"))
        current_app.logger.info("Intento de ingreso fallido para %s", form.email.data[:80])
        flash("Correo o contraseña incorrectos.", "error")
    return render_template("auth/login.html", form=form)


@bp.route("/salir", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Cerraste sesión.", "info")
    return redirect(url_for("main.index"))


@bp.route("/recuperar", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def forgot():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data.lower()).first()
        if user and user.is_active:
            token = _serializer().dumps({"uid": user.id, "t": user.session_token})
            link = url_for("auth.reset", token=token, _external=True)
            send_email(
                user.email,
                "Recupera tu contraseña de InMemoryOf",
                f"Hola {user.name},\n\nPara crear una nueva contraseña abre este enlace (válido por 1 hora):\n"
                f"{link}\n\nSi no lo solicitaste, ignora este correo.",
            )
        # Misma respuesta exista o no la cuenta.
        flash("Si el correo está registrado, te enviamos un enlace para recuperar tu contraseña.", "info")
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot.html", form=form)


@bp.route("/restablecer/<token>", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def reset(token):
    try:
        data = _serializer().loads(token, max_age=RESET_MAX_AGE)
    except (SignatureExpired, BadSignature):
        flash("El enlace no es válido o expiró. Solicita uno nuevo.", "error")
        return redirect(url_for("auth.forgot"))
    user = db.session.get(User, data.get("uid"))
    # El token deja de servir tras usarse, porque set_password cambia session_token.
    if not user or user.session_token != data.get("t"):
        flash("El enlace ya fue usado o no es válido.", "error")
        return redirect(url_for("auth.forgot"))
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        db.session.commit()
        flash("Contraseña actualizada. Ya puedes ingresar.", "success")
        return redirect(url_for("auth.login"))
    return render_template("auth/reset.html", form=form)


@bp.route("/seguridad", methods=["GET", "POST"])
@login_required
def account():
    form = ChangePasswordForm()
    if form.validate_on_submit():
        if not current_user.check_password(form.current.data):
            form.current.errors.append("La contraseña actual no es correcta.")
        else:
            current_user.set_password(form.password.data)
            db.session.commit()
            login_user(current_user)  # renueva la sesión con el nuevo token
            flash("Contraseña cambiada. Se cerraron las sesiones en otros dispositivos.", "success")
            return redirect(url_for("dashboard.home"))
    return render_template("auth/account.html", form=form)
