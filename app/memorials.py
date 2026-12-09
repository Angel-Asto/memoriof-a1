"""Páginas públicas de homenaje: ver, condolencias, velas/flores, QR."""
from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_login import current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from .extensions import db, limiter
from .forms import AccessCodeForm, CondolenceForm
from .models import Condolence, Memorial, Photo, Tribute
from .utils import ip_hash, make_qr, original_name, public_memorial_url, upload_dir, visitor_hash

bp = Blueprint("memorials", __name__)


def _get_memorial(slug: str) -> Memorial:
    memorial = Memorial.query.filter_by(slug=slug).first_or_404()
    if not memorial.is_published and not _can_manage(memorial):
        abort(404)
    return memorial


def _can_manage(memorial: Memorial) -> bool:
    return current_user.is_authenticated and (current_user.id == memorial.owner_id or current_user.is_admin)


def _has_access(memorial: Memorial) -> bool:
    if not memorial.is_private or _can_manage(memorial):
        return True
    return memorial.id in session.get("unlocked", [])


@bp.route("/m/<slug>")
def view(slug):
    memorial = _get_memorial(slug)
    if not _has_access(memorial):
        return render_template("memorial/locked.html", memorial=memorial, form=AccessCodeForm())

    if not _can_manage(memorial) and not _is_bot():
        Memorial.query.filter_by(id=memorial.id).update({Memorial.views_count: Memorial.views_count + 1})
        db.session.commit()

    # Solo mensajes aprobados, paginados: un homenaje popular puede tener miles.
    page = min(max(request.args.get("pagina", 1, type=int), 1), 50)
    approved = Condolence.query.filter_by(memorial_id=memorial.id, status="aprobado")
    total = approved.count()
    messages = (approved.order_by(Condolence.id.desc())
                .limit(MESSAGES_PER_PAGE * page).all())

    return render_template(
        "memorial/view.html",
        memorial=memorial,
        form=CondolenceForm(),
        share_url=public_memorial_url(memorial),
        can_manage=_can_manage(memorial),
        messages=messages,
        messages_total=total,
        next_page=page + 1 if len(messages) < total else None,
    )


MESSAGES_PER_PAGE = 30
_BOT_MARKERS = ("bot", "crawl", "spider", "slurp", "facebookexternalhit", "whatsapp", "preview")


def _is_bot() -> bool:
    ua = (request.user_agent.string or "").lower()
    return not ua or any(marker in ua for marker in _BOT_MARKERS)


@bp.route("/m/<slug>/acceso", methods=["POST"])
@limiter.limit("10 per 15 minutes")
def unlock(slug):
    memorial = _get_memorial(slug)
    form = AccessCodeForm()
    if form.validate_on_submit() and memorial.check_access_code(form.code.data):
        unlocked = set(session.get("unlocked", []))
        unlocked.add(memorial.id)
        session["unlocked"] = list(unlocked)
        session.permanent = True
        return redirect(url_for("memorials.view", slug=slug))
    flash("Código incorrecto.", "error")
    return render_template("memorial/locked.html", memorial=memorial, form=form), 403


@bp.route("/m/<slug>/mensaje", methods=["POST"])
@limiter.limit("6 per minute; 100 per day")
def post_message(slug):
    memorial = _get_memorial(slug)
    if not _has_access(memorial):
        abort(403)
    if not memorial.allow_messages:
        abort(403)
    form = CondolenceForm()
    if not form.validate_on_submit():
        flash("No se pudo publicar el mensaje: revisa tu nombre y el texto.", "error")
        return redirect(url_for("memorials.view", slug=slug, _anchor="mensajes"))

    status = "pendiente" if memorial.moderate_messages and not _can_manage(memorial) else "aprobado"
    db.session.add(
        Condolence(
            memorial=memorial,
            author_name=form.author_name.data,
            relationship_label=form.relationship_label.data or None,
            message=form.message.data,
            status=status,
            ip_hash=ip_hash(),
        )
    )
    db.session.commit()
    if status == "pendiente":
        flash("Gracias por tu mensaje. La familia lo revisará antes de publicarlo.", "success")
    else:
        flash("Gracias por tu mensaje.", "success")
    return redirect(url_for("memorials.view", slug=slug, _anchor="mensajes"))


@bp.route("/m/<slug>/tributo/<kind>", methods=["POST"])
@limiter.limit("60 per hour")
def tribute(slug, kind):
    """Encender una vela o dejar una flor (una por día y por visitante)."""
    if kind not in {"vela", "flor"}:
        abort(404)
    memorial = _get_memorial(slug)
    if not _has_access(memorial):
        abort(403)

    column = Memorial.candles_count if kind == "vela" else Memorial.flowers_count
    added = False
    try:
        db.session.add(Tribute(memorial_id=memorial.id, kind=kind, ip_hash=visitor_hash()))
        Memorial.query.filter_by(id=memorial.id).update({column: column + 1})
        db.session.commit()
        added = True
    except IntegrityError:
        db.session.rollback()

    db.session.refresh(memorial)
    count = memorial.candles_count if kind == "vela" else memorial.flowers_count
    if request.accept_mimetypes.best == "application/json" or request.is_json:
        return {"ok": True, "added": added, "count": count}
    if added:
        flash("Encendiste una vela 🕯️" if kind == "vela" else "Dejaste una flor 🌹", "success")
    else:
        flash("Ya dejaste tu tributo hoy. ¡Gracias por recordar!", "info")
    return redirect(url_for("memorials.view", slug=slug))


@bp.route("/m/<slug>/qr.<fmt>")
def qr(slug, fmt):
    if fmt not in {"png", "svg"}:
        abort(404)
    memorial = _get_memorial(slug)
    data = make_qr(public_memorial_url(memorial), fmt)
    mimetype = "image/svg+xml" if fmt == "svg" else "image/png"
    headers = {"Cache-Control": "public, max-age=86400"}
    if request.args.get("descargar"):
        headers["Content-Disposition"] = f'attachment; filename="qr-{memorial.slug}.{fmt}"'
    return Response(data, mimetype=mimetype, headers=headers)


@bp.route("/media/<path:filename>")
def uploaded_file(filename):
    """Sirve fotos subidas respetando la privacidad del homenaje al que pertenecen."""
    if "/" in filename or "\\" in filename or not filename.endswith(".webp"):
        abort(404)
    original = original_name(filename)
    memorial = (
        Memorial.query.join(Photo, isouter=True)
        .filter(or_(Photo.filename == original, Memorial.profile_photo == original))
        .first()
    )
    if memorial is None:
        abort(404)
    if (not memorial.is_published and not _can_manage(memorial)) or not _has_access(memorial):
        abort(404)
    public = memorial.is_published and not memorial.is_private
    response = send_from_directory(upload_dir(), filename, max_age=60 * 60 * 24 * 30 if public else 0)
    response.headers["Cache-Control"] = "public, max-age=2592000, immutable" if public else "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.route("/homenaje/<int:legacy_id>")
def legacy_redirect(legacy_id):
    """Compatibilidad con los QR antiguos (/homenaje/<id>) del prototipo."""
    if not current_app.config.get("LEGACY_ID_REDIRECTS", True):
        abort(404)
    memorial = db.session.get(Memorial, legacy_id)
    if memorial is None or memorial.is_private:
        abort(404)
    return redirect(url_for("memorials.view", slug=memorial.slug), code=301)
