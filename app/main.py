"""Sitio comercial: portada, contacto, páginas legales, SEO y salud."""
from flask import Blueprint, Response, current_app, flash, redirect, render_template, request, url_for
from sqlalchemy import text

from .catalog import FAQ, PLANS
from .extensions import db, limiter
from .forms import ContactForm
from .models import ContactMessage, Memorial
from .utils import send_email

bp = Blueprint("main", __name__)

DEMO_SLUG = "maria-ines-arenas-rivera-demo"


@bp.route("/")
def index():
    form = ContactForm()
    plan = request.args.get("plan")
    if plan and plan in dict(form.plan.choices):
        form.plan.data = plan
    demo = Memorial.query.filter_by(slug=DEMO_SLUG, is_published=True).first()
    return render_template("main/index.html", form=form, plans=PLANS, faq=FAQ, demo=demo)


@bp.route("/contacto", methods=["POST"])
@limiter.limit("5 per hour; 2 per minute", methods=["POST"])
def contact():
    form = ContactForm()
    if form.validate_on_submit():
        msg = ContactMessage(
            name=form.name.data,
            email=form.email.data.lower(),
            phone=form.phone.data or None,
            plan=form.plan.data or None,
            message=form.message.data,
        )
        db.session.add(msg)
        db.session.commit()
        if current_app.config["CONTACT_EMAIL"]:
            send_email(
                current_app.config["CONTACT_EMAIL"],
                f"Nuevo contacto web: {msg.name}",
                f"Nombre: {msg.name}\nCorreo: {msg.email}\nTeléfono: {msg.phone or '-'}\n"
                f"Plan: {msg.plan or '-'}\n\n{msg.message}",
            )
        flash("¡Gracias! Recibimos tu mensaje y te responderemos muy pronto.", "success")
        return redirect(url_for("main.index", _anchor="contacto"))
    flash("Revisa los datos del formulario de contacto.", "error")
    return render_template("main/index.html", form=form, plans=PLANS, faq=FAQ,
                           demo=Memorial.query.filter_by(slug=DEMO_SLUG).first()), 400


@bp.route("/privacidad")
def privacy():
    return render_template("main/privacidad.html")


@bp.route("/terminos")
def terms():
    return render_template("main/terminos.html")


@bp.route("/robots.txt")
def robots():
    body = "User-agent: *\nDisallow: /panel/\nDisallow: /admin/\nDisallow: /cuenta/\n" \
           f"Sitemap: {url_for('main.sitemap', _external=True)}\n"
    return Response(body, mimetype="text/plain")


@bp.route("/sitemap.xml")
def sitemap():
    urls = [url_for("main.index", _external=True)]
    public = Memorial.query.filter_by(is_published=True, visibility="publico").with_entities(Memorial.slug).all()
    urls += [url_for("memorials.view", slug=s, _external=True) for (s,) in public]
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    xml += [f"<url><loc>{u}</loc></url>" for u in urls]
    xml.append("</urlset>")
    return Response("\n".join(xml), mimetype="application/xml")


@bp.route("/health")
@limiter.exempt
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return {"status": "ok", "db": "ok"}
    except Exception:  # noqa: BLE001 — la salud debe responder siempre
        current_app.logger.exception("Healthcheck: base de datos no disponible")
        return {"status": "error", "db": "down"}, 503
