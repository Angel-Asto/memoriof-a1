"""Modelos de base de datos de InMemoryOf."""
from __future__ import annotations

import secrets
from datetime import date, datetime, timezone

from flask_login import UserMixin
from sqlalchemy import CheckConstraint, Index, UniqueConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="cliente")
    is_active_account = db.Column(db.Boolean, nullable=False, default=True)
    # Cambia al cambiar la contraseña: invalida sesiones y enlaces de recuperación antiguos.
    session_token = db.Column(db.String(64), nullable=False, default=lambda: secrets.token_hex(16))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    last_login_at = db.Column(db.DateTime)

    memorials = db.relationship("Memorial", back_populates="owner", cascade="all, delete-orphan")

    __table_args__ = (CheckConstraint("role IN ('cliente','admin')", name="ck_users_role"),)

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)
        self.session_token = secrets.token_hex(16)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    def get_id(self) -> str:
        # Incluye el token de sesión: cambiar la contraseña cierra las demás sesiones.
        return f"{self.id}:{self.session_token}"

    @property
    def is_active(self) -> bool:
        return self.is_active_account

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class Memorial(db.Model):
    __tablename__ = "memorials"

    KINDS = {"persona": "Persona", "mascota": "Mascota"}
    VISIBILITY = {
        "publico": "Público (cualquiera con el enlace o QR)",
        "privado": "Privado (requiere código de acceso)",
    }
    THEMES = {"bosque": "Bosque", "cielo": "Cielo", "jardin": "Jardín", "noche": "Noche"}

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    slug = db.Column(db.String(160), nullable=False, unique=True, index=True)
    kind = db.Column(db.String(20), nullable=False, default="persona")
    full_name = db.Column(db.String(160), nullable=False)
    birth_date = db.Column(db.Date)
    death_date = db.Column(db.Date)
    birth_place = db.Column(db.String(160))
    epitaph = db.Column(db.String(240))
    biography = db.Column(db.Text)
    profile_photo = db.Column(db.String(255))
    theme = db.Column(db.String(20), nullable=False, default="bosque")
    visibility = db.Column(db.String(20), nullable=False, default="publico")
    access_code_hash = db.Column(db.String(255))
    moderate_messages = db.Column(db.Boolean, nullable=False, default=True)
    allow_messages = db.Column(db.Boolean, nullable=False, default=True)
    is_published = db.Column(db.Boolean, nullable=False, default=True)
    candles_count = db.Column(db.Integer, nullable=False, default=0)
    flowers_count = db.Column(db.Integer, nullable=False, default=0)
    views_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    owner = db.relationship("User", back_populates="memorials")
    photos = db.relationship(
        "Photo", back_populates="memorial", cascade="all, delete-orphan", order_by="Photo.position, Photo.id"
    )
    videos = db.relationship("Video", back_populates="memorial", cascade="all, delete-orphan", order_by="Video.id")
    timeline = db.relationship(
        "TimelineEvent", back_populates="memorial", cascade="all, delete-orphan", order_by="TimelineEvent.year"
    )
    messages = db.relationship(
        "Condolence", back_populates="memorial", cascade="all, delete-orphan",
        order_by="Condolence.id.desc()", lazy="dynamic",
    )

    __table_args__ = (
        CheckConstraint("kind IN ('persona','mascota')", name="ck_memorial_kind"),
        CheckConstraint("visibility IN ('publico','privado')", name="ck_memorial_visibility"),
        CheckConstraint("candles_count >= 0 AND flowers_count >= 0 AND views_count >= 0", name="ck_memorial_counts"),
        CheckConstraint("visibility <> 'privado' OR access_code_hash IS NOT NULL", name="ck_memorial_private_has_code"),
        Index("ix_memorials_profile_photo", "profile_photo"),
    )

    def set_access_code(self, code: str | None) -> None:
        self.access_code_hash = generate_password_hash(code) if code else None

    def check_access_code(self, code: str) -> bool:
        return bool(self.access_code_hash) and check_password_hash(self.access_code_hash, code)

    @property
    def is_private(self) -> bool:
        return self.visibility == "privado"

    def _count_messages(self, status: str) -> int:
        # Consulta COUNT en vez de cargar todos los mensajes en memoria.
        return (
            db.session.query(db.func.count(Condolence.id))
            .filter(Condolence.memorial_id == self.id, Condolence.status == status)
            .scalar()
        )

    @property
    def pending_count(self) -> int:
        return self._count_messages("pendiente")

    @property
    def approved_count(self) -> int:
        return self._count_messages("aprobado")

    @property
    def age(self) -> int | None:
        if not (self.birth_date and self.death_date):
            return None
        b, d = self.birth_date, self.death_date
        return d.year - b.year - ((d.month, d.day) < (b.month, b.day))

    @property
    def years_label(self) -> str:
        b = self.birth_date.year if self.birth_date else ""
        d = self.death_date.year if self.death_date else ""
        return f"{b} – {d}" if (b or d) else ""


class Photo(db.Model):
    __tablename__ = "photos"

    id = db.Column(db.Integer, primary_key=True)
    memorial_id = db.Column(db.Integer, db.ForeignKey("memorials.id", ondelete="CASCADE"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False, index=True)
    caption = db.Column(db.String(200))
    position = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    memorial = db.relationship("Memorial", back_populates="photos")


class Video(db.Model):
    __tablename__ = "videos"

    id = db.Column(db.Integer, primary_key=True)
    memorial_id = db.Column(db.Integer, db.ForeignKey("memorials.id", ondelete="CASCADE"), nullable=False, index=True)
    youtube_id = db.Column(db.String(20), nullable=False)
    title = db.Column(db.String(160))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    memorial = db.relationship("Memorial", back_populates="videos")


class TimelineEvent(db.Model):
    __tablename__ = "timeline_events"

    id = db.Column(db.Integer, primary_key=True)
    memorial_id = db.Column(db.Integer, db.ForeignKey("memorials.id", ondelete="CASCADE"), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.String(500))

    memorial = db.relationship("Memorial", back_populates="timeline")


class Condolence(db.Model):
    """Mensaje de condolencia / recuerdo dejado por un visitante."""

    __tablename__ = "condolences"

    STATUSES = {"pendiente": "Pendiente", "aprobado": "Aprobado", "oculto": "Oculto"}

    id = db.Column(db.Integer, primary_key=True)
    memorial_id = db.Column(db.Integer, db.ForeignKey("memorials.id", ondelete="CASCADE"), nullable=False)
    author_name = db.Column(db.String(80), nullable=False)
    relationship_label = db.Column(db.String(60))
    message = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pendiente")
    ip_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    memorial = db.relationship("Memorial", back_populates="messages")

    __table_args__ = (
        CheckConstraint("status IN ('pendiente','aprobado','oculto')", name="ck_condolence_status"),
        Index("ix_condolences_memorial_status", "memorial_id", "status"),
    )


class Tribute(db.Model):
    """Registro de velas/flores: una por visitante (hash anónimo) y por día."""

    __tablename__ = "tributes"

    id = db.Column(db.Integer, primary_key=True)
    memorial_id = db.Column(db.Integer, db.ForeignKey("memorials.id", ondelete="CASCADE"), nullable=False)
    kind = db.Column(db.String(10), nullable=False)
    ip_hash = db.Column(db.String(64), nullable=False)
    day = db.Column(db.Date, nullable=False, default=date.today)

    __table_args__ = (
        UniqueConstraint("memorial_id", "kind", "ip_hash", "day", name="uq_tribute_once_per_day"),
        CheckConstraint("kind IN ('vela','flor')", name="ck_tribute_kind"),
    )


class ContactMessage(db.Model):
    __tablename__ = "contact_messages"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(40))
    plan = db.Column(db.String(40))
    message = db.Column(db.Text, nullable=False)
    handled = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
