"""Datos de demostración: el homenaje de ejemplo que se enlaza desde la portada."""
import secrets
from datetime import date

from .extensions import db
from .main import DEMO_SLUG
from .models import Condolence, Memorial, Photo, TimelineEvent, User

BIO = """María Inés Arenas Rivera nació el 15 de abril de 1923 en un pequeño pueblo rodeado de montañas y naturaleza vibrante. Desde su infancia demostró ser una persona noble, trabajadora y apasionada por su entorno. Creció en el seno de una familia humilde, donde aprendió el valor del esfuerzo y la importancia de la unión familiar.

A lo largo de su vida se destacó por su amor por las tradiciones. Era conocida por sus habilidades culinarias y por preparar recetas ancestrales que heredó de su madre. Su casa siempre estaba llena de aromas deliciosos que reunían a familiares y amigos, convirtiéndola en el corazón de la comunidad.

En 1948 contrajo matrimonio con Arturo Guzmán, un agricultor dedicado y cariñoso, con quien tuvo tres hijos. Juntos compartieron más de 50 años de vida, construyendo un hogar lleno de amor y enseñanzas. Educó a sus hijos con valores de respeto, solidaridad y honestidad, dejando un legado que trascendió generaciones.

Durante los años 60 comenzó a participar activamente en actividades sociales de su localidad, ayudando a personas necesitadas y colaborando con iniciativas para mejorar la calidad de vida de su comunidad. Su espíritu generoso y su calidez humana la convirtieron en un referente para muchos.

En sus momentos libres disfrutaba bordar, leer poesía y cuidar su pequeño jardín lleno de flores. Las historias que contaba a sus nietos eran memorables, llenas de enseñanzas y anécdotas que transmitían sabiduría.

María Inés falleció el 22 de julio de 2013, a los 90 años, dejando un vacío profundo en quienes la conocieron. Su vida fue un ejemplo de bondad, fortaleza y amor incondicional, y su memoria vive en los corazones de sus familiares y amigos."""

PHOTOS = [
    ("ines1.jpg", "Una tarde en familia"),
    ("ines2.jpg", None),
    ("ines3.jpg", None),
    ("ines4.jpg", None),
    ("ines5.jpeg", "Siempre con una sonrisa"),
]

TIMELINE = [
    (1923, "Nace en un pueblo rodeado de montañas", "15 de abril de 1923."),
    (1948, "Se casa con Arturo Guzmán", "Juntos formaron una familia con tres hijos."),
    (1960, "Trabajo comunitario", "Ayuda a familias necesitadas de su localidad."),
    (2013, "Parte a los 90 años", "22 de julio de 2013."),
]


def seed_demo() -> str:
    if Memorial.query.filter_by(slug=DEMO_SLUG).first():
        return "El homenaje de demostración ya existe."

    owner = User.query.filter_by(email="demo@inmemoryof.cl").first()
    if owner is None:
        owner = User(email="demo@inmemoryof.cl", name="Cuenta demo", is_active_account=False)
        owner.set_password(secrets.token_urlsafe(32))  # nadie puede iniciar sesión con ella
        db.session.add(owner)
        db.session.flush()

    m = Memorial(
        owner_id=owner.id,
        slug=DEMO_SLUG,
        kind="persona",
        full_name="María Inés Arenas Rivera",
        birth_date=date(1923, 4, 15),
        death_date=date(2013, 7, 22),
        birth_place="Chile",
        epitaph="Siempre será recordada como una mujer extraordinaria, cuya presencia iluminó la vida de todos.",
        biography=BIO,
        profile_photo="static:img/demo/inesperfil.jpg",
        theme="bosque",
        visibility="publico",
        moderate_messages=True,
        candles_count=128,
        flowers_count=47,
    )
    db.session.add(m)
    for pos, (fname, caption) in enumerate(PHOTOS, start=1):
        db.session.add(Photo(memorial=m, filename=f"static:img/demo/{fname}", caption=caption, position=pos))
    for year, title, desc in TIMELINE:
        db.session.add(TimelineEvent(memorial=m, year=year, title=title, description=desc))
    db.session.add(Condolence(
        memorial=m, author_name="Ejemplo de mensaje", relationship_label="Demostración",
        message="Así se verán los mensajes que familiares y amigos dejan en el libro de condolencias.",
        status="aprobado",
    ))
    db.session.commit()
    return f"Homenaje de demostración creado en /m/{DEMO_SLUG}"
