from pathlib import Path

from app import create_app
from app.models import Condolence, ContactMessage, Memorial, Photo
from app.seed import seed_demo
from app.utils import parse_youtube_id

from .conftest import image_bytes, login, make_user


def create_memorial(client, **extra):
    data = {"kind": "persona", "full_name": "José Pérez", "theme": "bosque", "visibility": "publico",
            "allow_messages": "y", "moderate_messages": "y", "is_published": "y"}
    data.update(extra)
    return client.post("/panel/nuevo", data=data, content_type="multipart/form-data", follow_redirects=True)


# ---------------------------------------------------------------- sitio público
def test_portada_y_paginas_publicas(client, app):
    seed_demo()
    r = client.get("/")
    assert r.status_code == 200
    assert "Recordar es una forma de volver a encontrarnos" in r.text
    assert "María Inés Arenas Rivera" in r.text
    for url in ("/privacidad", "/terminos", "/robots.txt", "/sitemap.xml", "/health"):
        assert client.get(url).status_code == 200


def test_cabeceras_de_seguridad(client):
    r = client.get("/")
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_formulario_contacto_guarda_y_bloquea_bots(client, app):
    ok = {"name": "Luis", "email": "luis@example.com", "plan": "placa-acero", "message": "Quiero una placa"}
    assert client.post("/contacto", data=ok, follow_redirects=True).status_code == 200
    assert ContactMessage.query.count() == 1
    bot = dict(ok, website="http://spam.example")
    assert client.post("/contacto", data=bot).status_code == 400
    assert ContactMessage.query.count() == 1


def test_csrf_activo_fuera_de_tests():
    app = create_app("development")
    assert app.config.get("WTF_CSRF_ENABLED", True) is True


# ---------------------------------------------------------------- cuentas
def test_registro_login_logout(client, app):
    r = client.post("/cuenta/registro", data={
        "name": "Ana", "email": "Ana@Example.com", "password": "clave-segura-123",
        "confirm": "clave-segura-123", "accept": "y"}, follow_redirects=True)
    assert "Mis homenajes" in r.text
    client.post("/cuenta/salir")
    assert client.get("/panel/").status_code == 302
    assert "Mis homenajes" in login(client, "ana@example.com").text


def test_contrasena_debil_rechazada(client):
    r = client.post("/cuenta/registro", data={
        "name": "Ana", "email": "a@example.com", "password": "12345678", "confirm": "12345678", "accept": "y"})
    assert "al menos 10" in r.text or "Combina" in r.text


def test_login_incorrecto_no_revela_si_existe(client, app):
    make_user()
    r1 = login(client, "ana@example.com", "mala-clave-000")
    r2 = login(client, "nadie@example.com", "mala-clave-000")
    assert "Correo o contraseña incorrectos" in r1.text and "Correo o contraseña incorrectos" in r2.text


def test_redireccion_abierta_bloqueada(client, app):
    make_user()
    r = client.post("/cuenta/ingresar?next=https://malo.example", data={
        "email": "ana@example.com", "password": "clave-segura-123"})
    assert r.headers["Location"].endswith("/panel/")


def test_cambio_de_contrasena_invalida_otras_sesiones(app):
    make_user()
    c1, c2 = app.test_client(), app.test_client()
    login(c1)
    login(c2)
    c1.post("/cuenta/seguridad", data={"current": "clave-segura-123", "password": "otra-clave-456",
                                       "confirm": "otra-clave-456"})
    assert c1.get("/panel/").status_code == 200
    assert c2.get("/panel/").status_code == 302


# ---------------------------------------------------------------- homenajes
def test_crear_homenaje_y_verlo(client, app):
    make_user()
    login(client)
    r = create_memorial(client, biography="Primer párrafo.\n\nSegundo párrafo.")
    assert "Homenaje creado" in r.text
    m = Memorial.query.one()
    assert m.slug.startswith("jose-perez-")
    page = client.get(f"/m/{m.slug}")
    assert page.status_code == 200 and "Segundo párrafo." in page.text


def test_idor_otro_usuario_no_puede_editar(client, app):
    make_user()
    make_user(email="otro@example.com", name="Otro")
    login(client)
    create_memorial(client)
    m = Memorial.query.one()
    client.post("/cuenta/salir")
    login(client, "otro@example.com")
    assert client.get(f"/panel/{m.id}").status_code == 404
    assert client.post(f"/panel/{m.id}/eliminar", data={"confirm_name": m.full_name}).status_code == 404
    assert Memorial.query.count() == 1


def test_homenaje_privado_requiere_codigo(client, app):
    make_user()
    login(client)
    create_memorial(client, visibility="privado", access_code="familia2024")
    m = Memorial.query.one()
    visitor = app.test_client()
    r = visitor.get(f"/m/{m.slug}")
    assert "Homenaje privado" in r.text and "José Pérez" not in r.text
    assert visitor.post(f"/m/{m.slug}/acceso", data={"code": "malo"}).status_code == 403
    visitor.post(f"/m/{m.slug}/acceso", data={"code": "familia2024"})
    assert "José Pérez" in visitor.get(f"/m/{m.slug}").text


def test_privado_sin_codigo_no_se_guarda(client, app):
    make_user()
    login(client)
    r = create_memorial(client, visibility="privado")
    assert "necesita un código" in r.text
    assert Memorial.query.count() == 0


def test_mensajes_moderados_y_xss_escapado(client, app):
    make_user()
    login(client)
    create_memorial(client)
    m = Memorial.query.one()
    visitor = app.test_client()
    visitor.post(f"/m/{m.slug}/mensaje", data={"author_name": "<script>alert(1)</script>", "message": "Hola"})
    msg = Condolence.query.one()
    assert msg.status == "pendiente"
    assert "<script>alert(1)</script>" not in visitor.get(f"/m/{m.slug}").text
    client.post(f"/panel/{m.id}/mensajes/{msg.id}", data={"action": "aprobado"})
    page = visitor.get(f"/m/{m.slug}").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_vela_una_vez_por_dia(client, app):
    seed_demo()
    m = Memorial.query.one()
    before = m.candles_count
    r1 = client.post(f"/m/{m.slug}/tributo/vela", headers={"Accept": "application/json"}).get_json()
    r2 = client.post(f"/m/{m.slug}/tributo/vela", headers={"Accept": "application/json"}).get_json()
    assert r1["added"] is True and r2["added"] is False
    assert r2["count"] == before + 1


def test_qr_png_y_svg(client, app):
    seed_demo()
    slug = Memorial.query.one().slug
    png = client.get(f"/m/{slug}/qr.png")
    assert png.status_code == 200 and png.data[:4] == b"\x89PNG"
    assert client.get(f"/m/{slug}/qr.svg").mimetype == "image/svg+xml"


# ---------------------------------------------------------------- fotos
def test_subida_de_fotos_valida_y_limpia(client, app):
    make_user()
    login(client)
    create_memorial(client)
    m = Memorial.query.one()
    data = {"photos": [(image_bytes(), "a.jpg"), (image_bytes("PNG"), "b.png")]}
    client.post(f"/panel/{m.id}/fotos", data=data, content_type="multipart/form-data")
    photos = Photo.query.all()
    assert len(photos) == 2
    assert all(p.filename.endswith(".webp") for p in photos)
    assert Path(app.config["UPLOAD_FOLDER"], photos[0].filename).exists()
    assert client.get(f"/media/{photos[0].filename}").status_code == 200


def test_archivo_falso_rechazado(client, app):
    make_user()
    login(client)
    create_memorial(client)
    m = Memorial.query.one()
    import io
    fake = (io.BytesIO(b"<?php echo 'hack'; ?>"), "foto.jpg")
    client.post(f"/panel/{m.id}/fotos", data={"photos": [fake]}, content_type="multipart/form-data")
    assert Photo.query.count() == 0


def test_media_no_permite_rutas(client):
    assert client.get("/media/..%2f..%2fapp%2fconfig.py").status_code == 404
    assert client.get("/media/config.py").status_code == 404


def test_admin_solo_para_admins(client, app):
    make_user()
    login(client)
    assert client.get("/admin/").status_code == 404
    make_user(email="jefe@example.com", role="admin", name="Jefe")
    client.post("/cuenta/salir")
    login(client, "jefe@example.com")
    assert client.get("/admin/").status_code == 200


def test_youtube_parser():
    assert parse_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://youtu.be/dQw4w9WgXcQ?t=3") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://evil.example/watch?v=dQw4w9WgXcQ") is None
    assert parse_youtube_id("javascript:alert(1)") is None


# ---------------------------------------------------------------- auditoría (dic. 2026)
def _memorial_with_photo(client, **extra):
    make_user()
    login(client)
    create_memorial(client, **extra)
    m = Memorial.query.one()
    client.post(f"/panel/{m.id}/fotos", data={"photos": [(image_bytes(size=(1200, 900)), "a.jpg")]},
                content_type="multipart/form-data")
    return m, Photo.query.one()


def test_se_genera_miniatura(client, app):
    m, photo = _memorial_with_photo(client)
    thumb = Path(app.config["UPLOAD_FOLDER"], photo.filename.replace(".webp", "_t.webp"))
    assert thumb.exists()
    assert "_t.webp" in client.get(f"/m/{m.slug}").text


def test_fotos_de_homenaje_privado_protegidas(client, app):
    m, photo = _memorial_with_photo(client, visibility="privado", access_code="familia2024")
    assert client.get(f"/media/{photo.filename}").status_code == 200  # el dueño sí
    visitor = app.test_client()
    assert visitor.get(f"/media/{photo.filename}").status_code == 404
    assert visitor.get(f"/media/{photo.filename.replace('.webp', '_t.webp')}").status_code == 404
    visitor.post(f"/m/{m.slug}/acceso", data={"code": "familia2024"})
    r = visitor.get(f"/media/{photo.filename}")
    assert r.status_code == 200 and "no-store" in r.headers["Cache-Control"]


def test_media_huerfana_no_se_sirve(client, app):
    Path(app.config["UPLOAD_FOLDER"], "deadbeef.webp").write_bytes(b"x")
    assert client.get("/media/deadbeef.webp").status_code == 404


def test_mensajes_publicos_paginados(client, app, db):
    seed_demo()
    m = Memorial.query.one()
    for i in range(45):
        db.session.add(Condolence(memorial=m, author_name=f"Persona {i}", message="Hola", status="aprobado"))
    db.session.add(Condolence(memorial=m, author_name="Oculto", message="no", status="oculto"))
    db.session.commit()
    page = client.get(f"/m/{m.slug}").text
    assert page.count('class="msg"') == 30 and "Ver más mensajes" in page and "Oculto" not in page
    assert client.get(f"/m/{m.slug}?pagina=2").text.count('class="msg"') == 46


def test_borrar_homenaje_borra_sus_mensajes(client, app, db):
    make_user()
    login(client)
    create_memorial(client)
    m = Memorial.query.one()
    app.test_client().post(f"/m/{m.slug}/mensaje", data={"author_name": "A", "message": "Hola"})
    client.post(f"/panel/{m.id}/eliminar", data={"confirm_name": m.full_name})
    assert Memorial.query.count() == 0 and Condolence.query.count() == 0


def test_request_id_en_respuesta(client):
    assert len(client.get("/").headers["X-Request-ID"]) >= 8


def test_migraciones_no_borran_datos(tmp_path):
    """Recorrer las migraciones (bajar y subir) debe conservar fotos y mensajes."""
    from flask_migrate import downgrade, upgrade

    from app.extensions import db as _db

    uri = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    application = create_app("testing", {"SQLALCHEMY_DATABASE_URI": uri})
    with application.app_context():
        upgrade()
        seed_demo()
        photos, msgs = Photo.query.count(), Condolence.query.count()
        assert photos and msgs
        downgrade(revision="ea5da3a25d54")
        upgrade()
        _db.session.expire_all()
        assert Photo.query.count() == photos and Condolence.query.count() == msgs
