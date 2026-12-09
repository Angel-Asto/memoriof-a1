"""Panel del cliente: crear y administrar homenajes."""
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from .extensions import db, limiter
from .forms import (
    EmptyForm,
    MemorialForm,
    ModerationForm,
    PhotoCaptionForm,
    PhotoUploadForm,
    TimelineForm,
    VideoForm,
)
from .models import Condolence, Memorial, Photo, TimelineEvent, Video
from .utils import InvalidImage, delete_image, parse_youtube_id, public_memorial_url, save_image, unique_slug

bp = Blueprint("dashboard", __name__, url_prefix="/panel")


@bp.before_request
@login_required
def require_login():
    """Todo el panel exige sesión iniciada."""


def owned_memorial(memorial_id: int) -> Memorial:
    """Devuelve el homenaje solo si pertenece al usuario (o es admin). Evita IDOR."""
    memorial = db.session.get(Memorial, memorial_id)
    if memorial is None:
        abort(404)
    if memorial.owner_id != current_user.id and not current_user.is_admin:
        abort(404)  # 404 en lugar de 403: no revelamos que existe
    return memorial


def _child(model, memorial: Memorial, child_id: int):
    obj = db.session.get(model, child_id)
    if obj is None or obj.memorial_id != memorial.id:
        abort(404)
    return obj


@bp.route("/")
def home():
    memorials = (
        Memorial.query.filter_by(owner_id=current_user.id).order_by(Memorial.created_at.desc()).all()
    )
    return render_template("dashboard/home.html", memorials=memorials, form=EmptyForm())


def _apply_form(form: MemorialForm, memorial: Memorial) -> bool:
    """Copia los datos del formulario al homenaje. Lista blanca de campos (sin asignación masiva)."""
    for field in ("kind", "full_name", "birth_date", "death_date", "birth_place", "epitaph",
                  "biography", "theme", "visibility", "allow_messages", "moderate_messages", "is_published"):
        setattr(memorial, field, getattr(form, field).data)
    for field in ("birth_place", "epitaph", "biography"):
        if not getattr(memorial, field):
            setattr(memorial, field, None)

    if form.access_code.data:
        memorial.set_access_code(form.access_code.data)
    if memorial.visibility == "privado" and not memorial.access_code_hash:
        form.access_code.errors.append("Un homenaje privado necesita un código de acceso.")
        return False

    file = form.profile_photo.data
    if file and getattr(file, "filename", ""):
        try:
            new_name = save_image(file, max_side=900)
        except InvalidImage as exc:
            form.profile_photo.errors.append(str(exc))
            return False
        if memorial.profile_photo not in {p.filename for p in memorial.photos}:
            delete_image(memorial.profile_photo)
        memorial.profile_photo = new_name
    return True


@bp.route("/nuevo", methods=["GET", "POST"])
@limiter.limit("20 per hour", methods=["POST"])
def new():
    form = MemorialForm()
    if request.method == "GET":
        form.kind.data = request.args.get("tipo", "persona") if request.args.get("tipo") in Memorial.KINDS else "persona"
    if form.validate_on_submit():
        memorial = Memorial(owner_id=current_user.id, slug=unique_slug(form.full_name.data))
        if _apply_form(form, memorial):
            db.session.add(memorial)
            db.session.commit()
            flash("Homenaje creado. Ahora agrega fotos, videos y su línea de vida.", "success")
            return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="fotos"))
    return render_template("dashboard/memorial_form.html", form=form, memorial=None)


@bp.route("/<int:memorial_id>", methods=["GET", "POST"])
def edit(memorial_id):
    memorial = owned_memorial(memorial_id)
    form = MemorialForm(obj=memorial)
    if form.validate_on_submit():
        if _apply_form(form, memorial):
            db.session.commit()
            flash("Cambios guardados.", "success")
            return redirect(url_for("dashboard.edit", memorial_id=memorial.id))
        db.session.rollback()
    return render_template(
        "dashboard/memorial_form.html",
        form=form,
        memorial=memorial,
        photo_form=PhotoUploadForm(),
        caption_form=PhotoCaptionForm(),
        video_form=VideoForm(),
        timeline_form=TimelineForm(),
        action_form=EmptyForm(),
        public_url=public_memorial_url(memorial),
    )


@bp.route("/<int:memorial_id>/eliminar", methods=["POST"])
def delete(memorial_id):
    memorial = owned_memorial(memorial_id)
    form = EmptyForm()
    if not form.validate_on_submit():
        abort(400)
    if request.form.get("confirm_name", "").strip() != memorial.full_name:
        flash("Para eliminar escribe el nombre exacto del homenaje.", "error")
        return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="zona-peligro"))
    files = [memorial.profile_photo] + [p.filename for p in memorial.photos]
    db.session.delete(memorial)
    db.session.commit()
    for f in files:
        delete_image(f)
    flash("Homenaje eliminado definitivamente.", "info")
    return redirect(url_for("dashboard.home"))


# ---------------------------------------------------------------- fotos
@bp.route("/<int:memorial_id>/fotos", methods=["POST"])
@limiter.limit("30 per hour")
def upload_photos(memorial_id):
    memorial = owned_memorial(memorial_id)
    form = PhotoUploadForm()
    if not form.validate_on_submit():
        flash("No se pudieron subir las fotos. Usa archivos JPG, PNG, WEBP o GIF.", "error")
        return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="fotos"))

    files = [f for f in request.files.getlist(form.photos.name) if f and f.filename]
    limit = current_app.config["MAX_PHOTOS_PER_MEMORIAL"]
    available = limit - len(memorial.photos)
    if available <= 0:
        flash(f"Alcanzaste el máximo de {limit} fotos.", "error")
        return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="fotos"))

    saved, failed = 0, 0
    next_pos = max((p.position for p in memorial.photos), default=0) + 1
    for file in files[:available]:
        try:
            name = save_image(file)
        except InvalidImage:
            failed += 1
            continue
        db.session.add(Photo(memorial=memorial, filename=name, position=next_pos))
        next_pos += 1
        saved += 1
    db.session.commit()
    if saved:
        flash(f"Se subieron {saved} foto(s).", "success")
    if failed:
        flash(f"{failed} archivo(s) no eran imágenes válidas.", "error")
    if len(files) > available:
        flash(f"Solo se permiten {limit} fotos por homenaje.", "info")
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="fotos"))


@bp.route("/<int:memorial_id>/fotos/<int:photo_id>", methods=["POST"])
def photo_action(memorial_id, photo_id):
    memorial = owned_memorial(memorial_id)
    photo = _child(Photo, memorial, photo_id)
    action = request.form.get("action")
    form = PhotoCaptionForm()
    if not form.validate_on_submit():
        abort(400)
    if action == "caption":
        photo.caption = form.caption.data or None
        flash("Descripción guardada.", "success")
    elif action == "portada":
        # La foto sigue en la galería; la portada anterior se borra si no pertenece a la galería.
        old = memorial.profile_photo
        memorial.profile_photo = photo.filename
        if old and old not in {p.filename for p in memorial.photos}:
            delete_image(old)
        flash("Foto principal actualizada.", "success")
    elif action in {"subir", "bajar"}:
        photos = list(memorial.photos)
        idx = photos.index(photo)
        swap = idx - 1 if action == "subir" else idx + 1
        if 0 <= swap < len(photos):
            photos[idx], photos[swap] = photos[swap], photos[idx]
            for pos, p in enumerate(photos, start=1):
                p.position = pos
    elif action == "eliminar":
        filename = photo.filename
        db.session.delete(photo)
        if memorial.profile_photo != filename:
            delete_image(filename)
        flash("Foto eliminada.", "info")
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="fotos"))


# ---------------------------------------------------------------- videos
@bp.route("/<int:memorial_id>/videos", methods=["POST"])
def add_video(memorial_id):
    memorial = owned_memorial(memorial_id)
    form = VideoForm()
    yt = parse_youtube_id(form.url.data) if form.validate_on_submit() else None
    if not yt:
        flash("Pega un enlace válido de YouTube (youtube.com o youtu.be).", "error")
    elif len(memorial.videos) >= 20:
        flash("Máximo 20 videos por homenaje.", "error")
    else:
        db.session.add(Video(memorial=memorial, youtube_id=yt, title=form.title.data or None))
        db.session.commit()
        flash("Video agregado.", "success")
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="videos"))


@bp.route("/<int:memorial_id>/videos/<int:video_id>/eliminar", methods=["POST"])
def delete_video(memorial_id, video_id):
    memorial = owned_memorial(memorial_id)
    if not EmptyForm().validate_on_submit():
        abort(400)
    db.session.delete(_child(Video, memorial, video_id))
    db.session.commit()
    flash("Video eliminado.", "info")
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="videos"))


# ---------------------------------------------------------------- línea de vida
@bp.route("/<int:memorial_id>/linea-de-vida", methods=["POST"])
def add_event(memorial_id):
    memorial = owned_memorial(memorial_id)
    form = TimelineForm()
    if form.validate_on_submit():
        db.session.add(TimelineEvent(memorial=memorial, year=form.year.data, title=form.title.data,
                                     description=form.description.data or None))
        db.session.commit()
        flash("Hito agregado a la línea de vida.", "success")
    else:
        flash("Revisa el año y el título del hito.", "error")
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="linea"))


@bp.route("/<int:memorial_id>/linea-de-vida/<int:event_id>/eliminar", methods=["POST"])
def delete_event(memorial_id, event_id):
    memorial = owned_memorial(memorial_id)
    if not EmptyForm().validate_on_submit():
        abort(400)
    db.session.delete(_child(TimelineEvent, memorial, event_id))
    db.session.commit()
    return redirect(url_for("dashboard.edit", memorial_id=memorial.id, _anchor="linea"))


# ---------------------------------------------------------------- mensajes
@bp.route("/<int:memorial_id>/mensajes")
def messages(memorial_id):
    memorial = owned_memorial(memorial_id)
    status = request.args.get("estado", "pendiente")
    if status not in Condolence.STATUSES:
        status = "pendiente"
    items = Condolence.query.filter_by(memorial_id=memorial.id, status=status).order_by(Condolence.id.desc()).all()
    counts = {s: Condolence.query.filter_by(memorial_id=memorial.id, status=s).count() for s in Condolence.STATUSES}
    return render_template("dashboard/messages.html", memorial=memorial, items=items, status=status,
                           counts=counts, form=ModerationForm())


@bp.route("/<int:memorial_id>/mensajes/<int:message_id>", methods=["POST"])
def moderate(memorial_id, message_id):
    memorial = owned_memorial(memorial_id)
    msg = _child(Condolence, memorial, message_id)
    form = ModerationForm()
    if not form.validate_on_submit():
        abort(400)
    back = msg.status
    if form.action.data == "eliminar":
        db.session.delete(msg)
    else:
        msg.status = form.action.data
    db.session.commit()
    return redirect(url_for("dashboard.messages", memorial_id=memorial.id, estado=back))


# ---------------------------------------------------------------- QR
@bp.route("/<int:memorial_id>/qr")
def qr(memorial_id):
    memorial = owned_memorial(memorial_id)
    return render_template("dashboard/qr.html", memorial=memorial, public_url=public_memorial_url(memorial))
