"""Panel de administración del negocio."""
from functools import wraps

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from .extensions import db
from .forms import EmptyForm
from .models import Condolence, ContactMessage, Memorial, User

bp = Blueprint("admin", __name__, url_prefix="/admin")


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(404)
        return view(*args, **kwargs)

    return wrapper


@bp.route("/")
@admin_required
def home():
    stats = {
        "usuarios": User.query.count(),
        "homenajes": Memorial.query.count(),
        "mensajes": Condolence.query.count(),
        "contactos_pendientes": ContactMessage.query.filter_by(handled=False).count(),
        "visitas": db.session.query(func.coalesce(func.sum(Memorial.views_count), 0)).scalar(),
        "velas": db.session.query(func.coalesce(func.sum(Memorial.candles_count), 0)).scalar(),
    }
    contacts = ContactMessage.query.order_by(ContactMessage.handled, ContactMessage.created_at.desc()).limit(50).all()
    memorials = Memorial.query.options(selectinload(Memorial.owner)).order_by(Memorial.created_at.desc()).limit(50).all()
    users = User.query.options(selectinload(User.memorials)).order_by(User.created_at.desc()).limit(50).all()
    return render_template("admin/home.html", stats=stats, contacts=contacts, memorials=memorials,
                           users=users, form=EmptyForm())


@bp.route("/contactos/<int:contact_id>/toggle", methods=["POST"])
@admin_required
def toggle_contact(contact_id):
    if not EmptyForm().validate_on_submit():
        abort(400)
    msg = db.session.get(ContactMessage, contact_id) or abort(404)
    msg.handled = not msg.handled
    db.session.commit()
    return redirect(url_for("admin.home", _anchor="contactos"))


@bp.route("/usuarios/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user(user_id):
    if not EmptyForm().validate_on_submit():
        abort(400)
    user = db.session.get(User, user_id) or abort(404)
    if user.id == current_user.id:
        flash("No puedes desactivar tu propia cuenta.", "error")
    else:
        user.is_active_account = not user.is_active_account
        db.session.commit()
        flash(f"Cuenta {'activada' if user.is_active_account else 'desactivada'}: {user.email}", "info")
    return redirect(url_for("admin.home", _anchor="usuarios"))


@bp.route("/homenajes/<int:memorial_id>/publicacion", methods=["POST"])
@admin_required
def toggle_memorial(memorial_id):
    if not EmptyForm().validate_on_submit():
        abort(400)
    memorial = db.session.get(Memorial, memorial_id) or abort(404)
    memorial.is_published = not memorial.is_published
    db.session.commit()
    flash(f"Homenaje {'publicado' if memorial.is_published else 'despublicado'}.", "info")
    return redirect(request.referrer if request.referrer and request.referrer.startswith(request.host_url)
                    else url_for("admin.home"))
