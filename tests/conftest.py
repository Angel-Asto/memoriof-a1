import io
import shutil
import tempfile

import pytest
from flask import g
from PIL import Image

from app import create_app
from app.extensions import db as _db
from app.models import User


@pytest.fixture()
def app():
    upload = tempfile.mkdtemp()
    app = create_app("testing")
    app.config["UPLOAD_FOLDER"] = upload

    # En tests el contexto de app se comparte entre peticiones: limpiamos el
    # usuario cacheado para que cada cliente de prueba tenga su propia sesión.
    @app.before_request
    def _reset_login_cache():
        g.pop("_login_user", None)
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()
    shutil.rmtree(upload, ignore_errors=True)


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def db(app):
    return _db


def make_user(email="ana@example.com", password="clave-segura-123", role="cliente", name="Ana"):
    user = User(email=email, name=name, role=role)
    user.set_password(password)
    _db.session.add(user)
    _db.session.commit()
    return user


def login(client, email="ana@example.com", password="clave-segura-123"):
    return client.post("/cuenta/ingresar", data={"email": email, "password": password}, follow_redirects=True)


def image_bytes(fmt="JPEG", size=(40, 30)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 120, 80)).save(buf, fmt)
    buf.seek(0)
    return buf
