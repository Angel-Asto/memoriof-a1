import pymysql
import os
from dotenv import load_dotenv

# Cargar las variables del archivo .env desde la carpeta config
dotenv_path = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", ".env")
)
load_dotenv(dotenv_path)

def get_db_connection():
    try:
        return pymysql.connect(
            host=os.getenv("DB_HOST"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),   # 🔹 se toma del .env
            database=os.getenv("DB_NAME"),       # mejor "database" en lugar de "db"
            port=int(os.getenv("DB_PORT", 3306)),
            cursorclass=pymysql.cursors.DictCursor  # 🔹 devuelve dict en vez de tupla
        )
    except Exception as e:
        print("❌ Error al conectar con la base de datos:", e)
        return None
