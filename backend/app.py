from flask import Flask, render_template, request, redirect
from conexion import get_db_connection
import pymysql
import os

app = Flask(__name__)

# --- Helpers ---
def row_to_dict(cursor, row):
    """""
    Convierte una fila (tuple o dict) a dict usando cursor.description si es necesario.
    """
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    columnas = [col[0] for col in cursor.description]
    return dict(zip(columnas, row))

def rows_to_list(cursor, rows):
    """Convierte fetchall() a lista de dicts, si no vienen como dicts."""
    if not rows:
        return []
    if isinstance(rows[0], dict):
        return rows
    columnas = [col[0] for col in cursor.description]
    return [dict(zip(columnas, r)) for r in rows]

def fix_image_ruta(ruta):
    """Intenta corregir una ruta de imagen si el archivo no existe exactamente en static/imgs/."""
    if not ruta:
        return ruta
    imgs_folder = os.path.join(app.root_path, "static", "imgs")
    # Si la carpeta no existe, devolvemos la ruta original
    if not os.path.isdir(imgs_folder):
        return ruta

    candidate_path = os.path.join(imgs_folder, ruta)
    if os.path.exists(candidate_path):
        return ruta  # está bien

    base = os.path.splitext(ruta)[0]
    # 1) Buscar archivo con mismo base (igual extensión distinta)
    for f in os.listdir(imgs_folder):
        if os.path.splitext(f)[0] == base:
            app.logger.info(f"Auto-corrijo imagen: {ruta} -> {f}")
            return f
    # 2) Buscar case-insensitive
    for f in os.listdir(imgs_folder):
        if os.path.splitext(f)[0].lower() == base.lower():
            app.logger.info(f"Auto-corrijo imagen (case-insensitive): {ruta} -> {f}")
            return f
    # 3) Probar extensiones comunes
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
        candidate = base + ext
        if os.path.exists(os.path.join(imgs_folder, candidate)):
            app.logger.info(f"Auto-corrijo imagen por extensión: {ruta} -> {candidate}")
            return candidate
    # Si no se encuentra, devolvemos la ruta original (la plantilla mostrará defecto si corresponde)
    return ruta

def normalize_homenaje_fields(h):
    """Normaliza nombres de campos frecuentes a los que usa la plantilla."""
    if not h:
        return h
    # Nombre
    if "nombre_completo" not in h and "nombre" in h:
        h["nombre_completo"] = h["nombre"]
    # Biografía
    if "biografia" not in h and "bio" in h:
        h["biografia"] = h["bio"]
    # Foto perfil
    if "foto_perfil" not in h and "foto" in h:
        h["foto_perfil"] = h["foto"]
    # Fechas
    if "fecha_nacimiento" not in h and "fecha_nac" in h:
        h["fecha_nacimiento"] = h["fecha_nac"]
    if "fecha_fallecimiento" not in h:
        if "fecha_defuncion" in h:
            h["fecha_fallecimiento"] = h["fecha_defuncion"]
    # id
    if "id" not in h:
        if "id_homenaje" in h:
            h["id"] = h["id_homenaje"]
        elif "homenaje_id" in h:
            h["id"] = h["homenaje_id"]
    return h

# --- Rutas ---
@app.route("/")
def inicio():
    return mostrar_homenaje(2)

@app.route("/homenaje/<int:id>")
def mostrar_homenaje(id):
    conn = get_db_connection()
    if not conn:
        app.logger.error("No se pudo obtener conexión a la BD (get_db_connection devolvió None).")
        return "Error de conexión a la base de datos", 500

    cursor = None
    try:
        # Intentar crear cursor con DictCursor (si usas pymysql)
        try:
            cursor = conn.cursor(pymysql.cursors.DictCursor)
        except Exception:
            cursor = conn.cursor()

        # Homenaje
        cursor.execute("SELECT * FROM homenajes WHERE id = %s", (id,))
        homenaje_raw = cursor.fetchone()
        homenaje = row_to_dict(cursor, homenaje_raw)
        if not homenaje:
            return "Homenaje no encontrado", 404

        homenaje = normalize_homenaje_fields(homenaje)

        # Fotos
        cursor.execute("SELECT ruta FROM fotos WHERE id_homenaje = %s", (id,))
        fotos_raw = cursor.fetchall()
        fotos = rows_to_list(cursor, fotos_raw)

        # Mensajes (normalizamos nombre_remitente -> nombre para la plantilla)
        cursor.execute("SELECT nombre_remitente, mensaje FROM mensajes_pesame WHERE id_homenaje = %s ORDER BY id DESC", (id,))
        mensajes_raw = cursor.fetchall()
        mensajes = rows_to_list(cursor, mensajes_raw)
        for m in mensajes:
            if "nombre_remitente" in m and "nombre" not in m:
                m["nombre"] = m["nombre_remitente"]

        # Corregir rutas de imagenes (si hay mismatch entre BD y archivos)
        if "foto_perfil" in homenaje:
            original = homenaje.get("foto_perfil")
            fixed = fix_image_ruta(original)
            if fixed != original:
                app.logger.info(f"Foto perfil corregida: {original} -> {fixed}")
            homenaje["foto_perfil"] = fixed
        else:
            app.logger.warning("Columna 'foto_perfil' NO encontrada en 'homenajes'. Columnas: %s", list(homenaje.keys()))

        # Fotos: corregir rutas y avisar las que no existen
        cambios = []
        imgs_folder = os.path.join(app.root_path, "static", "imgs")
        for f in fotos:
            old = f.get("ruta") or ""
            new = fix_image_ruta(old)
            if new != old:
                cambios.append((old, new))
            f["ruta"] = new

        if cambios:
            app.logger.info("Correcciones automáticas en fotos: %s", cambios)

        missing = []
        for f in fotos:
            ruta = f.get("ruta", "")
            if not os.path.exists(os.path.join(imgs_folder, ruta)):
                missing.append(ruta)
        if missing:
            app.logger.warning("Las siguientes fotos no existen en static/imgs/: %s", missing)

        return render_template("homenaje.html", homenaje=homenaje, fotos=fotos, mensajes=mensajes)

    finally:
        try:
            if cursor:
                cursor.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

@app.route("/enviar-pesame", methods=["POST"])
def enviar_pesame():
    nombre = request.form.get("nombre")
    mensaje = request.form.get("mensaje")
    id_homenaje = request.form.get("id_homenaje")

    if not (nombre and mensaje and id_homenaje):
        return "Faltan datos", 400

    conn = get_db_connection()
    if not conn:
        return "Error de conexión", 500

    cursor = None
    try:
        try:
            cursor = conn.cursor(pymysql.cursors.DictCursor)
        except Exception:
            cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO mensajes_pesame (id_homenaje, nombre_remitente, mensaje) VALUES (%s, %s, %s)",
            (id_homenaje, nombre, mensaje)
        )
        conn.commit()
    finally:
        try:
            if cursor:
                cursor.close()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass

    return redirect(f"/homenaje/{id_homenaje}")

if __name__ == "__main__":
    app.run(debug=True)
