"""Catálogo de planes y productos que se muestran en la web.

Edita este archivo para cambiar precios o descripciones (precios en CLP).
"""

PLANS = [
    {
        "id": "digital",
        "name": "Homenaje Digital",
        "price": 19990,
        "period": "pago único",
        "highlight": False,
        "features": [
            "Página de homenaje para siempre",
            "Biografía, línea de vida y galería de fotos",
            "Videos de YouTube",
            "Libro de condolencias moderado",
            "Código QR descargable (PNG y SVG)",
        ],
    },
    {
        "id": "placa-acero",
        "name": "Placa QR de Acero",
        "price": 39990,
        "period": "incluye homenaje digital",
        "highlight": True,
        "features": [
            "Todo lo del Homenaje Digital",
            "Placa de acero inoxidable grabada con láser",
            "Resistente a la intemperie y al sol",
            "Adhesivo industrial para lápidas y nichos",
            "Envío a todo Chile",
        ],
    },
    {
        "id": "placa-madera",
        "name": "Recuerdo QR en Madera",
        "price": 29990,
        "period": "incluye homenaje digital",
        "highlight": False,
        "features": [
            "Todo lo del Homenaje Digital",
            "Placa de madera nativa grabada",
            "Ideal para hogar, urnas y mascotas",
            "Personalizada con nombre y fechas",
            "Envío a todo Chile",
        ],
    },
]

PLAN_CHOICES = [("", "Aún no lo sé")] + [(p["id"], p["name"]) for p in PLANS] + [("empresa", "Funerarias / empresas")]

FAQ = [
    ("¿Qué es InMemoryOf?",
     "Es una página web en memoria de un ser querido o mascota, a la que se accede escaneando un código QR "
     "instalado en la lápida, el nicho, la urna o en casa."),
    ("¿Cuánto tiempo dura el homenaje?",
     "Es un pago único: el homenaje permanece publicado y puedes editarlo cuando quieras desde tu panel."),
    ("¿Puedo hacerlo privado?",
     "Sí. Puedes protegerlo con un código de acceso que solo compartes con familia y amigos."),
    ("¿Quién puede escribir mensajes?",
     "Cualquier visitante puede dejar un mensaje, pero tú decides si se publican: puedes aprobar, ocultar o borrar cada uno."),
    ("¿El QR deja de funcionar si cambio las fotos?",
     "No. El QR apunta siempre a la misma dirección; puedes actualizar el contenido sin cambiar la placa."),
    ("¿Hacen homenajes para mascotas?",
     "Sí, tenemos un formato especial para recordar a quienes nos acompañaron en cuatro patas."),
]


def plan_by_id(plan_id: str):
    return next((p for p in PLANS if p["id"] == plan_id), None)


def clp(value: int) -> str:
    return "$" + f"{value:,}".replace(",", ".")
