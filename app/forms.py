"""Formularios (validación en servidor + protección CSRF)."""
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    DateField,
    EmailField,
    HiddenField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    URL,
    DataRequired,
    Email,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

from .catalog import PLAN_CHOICES
from .models import Condolence, Memorial

IMAGE_EXT = ["jpg", "jpeg", "png", "webp", "gif"]


def strip(value):
    return value.strip() if isinstance(value, str) else value


def honeypot_empty(form, field):
    """Campo trampa invisible: si un bot lo rellena, se rechaza."""
    if field.data:
        raise ValidationError("Envío no válido.")


class PasswordStrength:
    def __call__(self, form, field):
        pwd = field.data or ""
        if len(pwd) < 10:
            raise ValidationError("Usa al menos 10 caracteres.")
        if not any(c.isalpha() for c in pwd) or all(c.isalpha() for c in pwd):
            raise ValidationError("Combina letras y números (o símbolos).")
        if pwd.lower() in {"contraseña1", "password123", "1234567890", "qwerty1234"}:
            raise ValidationError("Esa contraseña es demasiado común.")


# ---------------------------------------------------------------- público
class ContactForm(FlaskForm):
    name = StringField("Nombre", filters=[strip], validators=[DataRequired(), Length(max=120)])
    email = EmailField("Correo electrónico", filters=[strip], validators=[DataRequired(), Email(), Length(max=255)])
    phone = StringField("Teléfono / WhatsApp", filters=[strip], validators=[Optional(), Length(max=40)])
    plan = SelectField("Me interesa", choices=PLAN_CHOICES, validate_choice=True)
    message = TextAreaField("Mensaje", filters=[strip], validators=[DataRequired(), Length(min=5, max=3000)])
    website = StringField("Sitio web", validators=[honeypot_empty])
    submit = SubmitField("Enviar mensaje")


class CondolenceForm(FlaskForm):
    author_name = StringField("Tu nombre", filters=[strip], validators=[DataRequired(), Length(max=80)])
    relationship_label = StringField(
        "Relación (opcional)", filters=[strip], validators=[Optional(), Length(max=60)],
        render_kw={"placeholder": "Ej.: nieta, amigo del colegio, vecina"},
    )
    message = TextAreaField("Tu mensaje", filters=[strip], validators=[DataRequired(), Length(min=2, max=2000)])
    website = StringField("Sitio web", validators=[honeypot_empty])
    submit = SubmitField("Publicar mensaje")


class AccessCodeForm(FlaskForm):
    code = PasswordField("Código de acceso", validators=[DataRequired(), Length(max=100)])
    submit = SubmitField("Entrar")


# ---------------------------------------------------------------- cuentas
class RegisterForm(FlaskForm):
    name = StringField("Nombre", filters=[strip], validators=[DataRequired(), Length(max=120)])
    email = EmailField("Correo electrónico", filters=[strip], validators=[DataRequired(), Email(), Length(max=255)])
    password = PasswordField("Contraseña", validators=[DataRequired(), PasswordStrength()])
    confirm = PasswordField("Repite la contraseña", validators=[EqualTo("password", "Las contraseñas no coinciden.")])
    accept = BooleanField("Acepto los términos y la política de privacidad", validators=[DataRequired()])
    website = StringField("Sitio web", validators=[honeypot_empty])
    submit = SubmitField("Crear cuenta")


class LoginForm(FlaskForm):
    email = EmailField("Correo electrónico", filters=[strip], validators=[DataRequired(), Email()])
    password = PasswordField("Contraseña", validators=[DataRequired()])
    remember = BooleanField("Mantener sesión iniciada")
    submit = SubmitField("Ingresar")


class ForgotPasswordForm(FlaskForm):
    email = EmailField("Correo electrónico", filters=[strip], validators=[DataRequired(), Email()])
    submit = SubmitField("Enviar enlace")


class ResetPasswordForm(FlaskForm):
    password = PasswordField("Nueva contraseña", validators=[DataRequired(), PasswordStrength()])
    confirm = PasswordField("Repite la contraseña", validators=[EqualTo("password", "Las contraseñas no coinciden.")])
    submit = SubmitField("Guardar contraseña")


class ChangePasswordForm(FlaskForm):
    current = PasswordField("Contraseña actual", validators=[DataRequired()])
    password = PasswordField("Nueva contraseña", validators=[DataRequired(), PasswordStrength()])
    confirm = PasswordField("Repite la contraseña", validators=[EqualTo("password", "Las contraseñas no coinciden.")])
    submit = SubmitField("Cambiar contraseña")


# ---------------------------------------------------------------- panel
class MemorialForm(FlaskForm):
    kind = SelectField("Homenaje para", choices=list(Memorial.KINDS.items()))
    full_name = StringField("Nombre completo", filters=[strip], validators=[DataRequired(), Length(max=160)])
    birth_date = DateField("Fecha de nacimiento", validators=[Optional()])
    death_date = DateField("Fecha de partida", validators=[Optional()])
    birth_place = StringField("Lugar de nacimiento", filters=[strip], validators=[Optional(), Length(max=160)])
    epitaph = StringField(
        "Frase o epitafio", filters=[strip], validators=[Optional(), Length(max=240)],
        render_kw={"placeholder": "Ej.: Tu luz sigue iluminando nuestro camino"},
    )
    biography = TextAreaField("Biografía", filters=[strip], validators=[Optional(), Length(max=20000)])
    profile_photo = FileField("Foto principal", validators=[FileAllowed(IMAGE_EXT, "Solo imágenes.")])
    theme = SelectField("Estilo de portada", choices=list(Memorial.THEMES.items()))
    visibility = SelectField("Visibilidad", choices=list(Memorial.VISIBILITY.items()))
    access_code = PasswordField(
        "Código de acceso", validators=[Optional(), Length(min=4, max=100)],
        render_kw={"autocomplete": "new-password", "placeholder": "Déjalo vacío para mantener el actual"},
    )
    allow_messages = BooleanField("Permitir mensajes de visitantes", default=True)
    moderate_messages = BooleanField("Revisar los mensajes antes de publicarlos", default=True)
    is_published = BooleanField("Publicado", default=True)
    submit = SubmitField("Guardar")

    def validate_death_date(self, field):
        if field.data and self.birth_date.data and field.data < self.birth_date.data:
            raise ValidationError("La fecha de partida no puede ser anterior al nacimiento.")


class PhotoUploadForm(FlaskForm):
    photos = FileField("Fotos", validators=[FileAllowed(IMAGE_EXT, "Solo imágenes.")], render_kw={"multiple": True})
    submit = SubmitField("Subir fotos")


class PhotoCaptionForm(FlaskForm):
    caption = StringField("Descripción", filters=[strip], validators=[Optional(), Length(max=200)])
    submit = SubmitField("Guardar")


class VideoForm(FlaskForm):
    url = StringField("Enlace de YouTube", filters=[strip], validators=[DataRequired(), URL(message="Pega un enlace válido.")])
    title = StringField("Título (opcional)", filters=[strip], validators=[Optional(), Length(max=160)])
    submit = SubmitField("Agregar video")


class TimelineForm(FlaskForm):
    year = IntegerField("Año", validators=[DataRequired(), NumberRange(1800, 2100)])
    title = StringField("Hito", filters=[strip], validators=[DataRequired(), Length(max=160)])
    description = StringField("Detalle (opcional)", filters=[strip], validators=[Optional(), Length(max=500)])
    submit = SubmitField("Agregar a la línea de vida")


class ModerationForm(FlaskForm):
    action = HiddenField(validators=[DataRequired()])

    def validate_action(self, field):
        if field.data not in set(Condolence.STATUSES) | {"eliminar"}:
            raise ValidationError("Acción no válida.")


class EmptyForm(FlaskForm):
    """Solo CSRF: para botones de acción (borrar, marcar, etc.)."""

    submit = SubmitField("Confirmar")
