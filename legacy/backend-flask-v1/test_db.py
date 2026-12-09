import os
from dotenv import load_dotenv

# Ruta absoluta al .env
dotenv_path = os.path.abspath("config/.env")
print("Usando dotenv en:", dotenv_path)

load_dotenv(dotenv_path)

print("DB_HOST:", os.getenv("DB_HOST"))
print("DB_USER:", os.getenv("DB_USER"))
print("DB_PASSWORD:", os.getenv("DB_PASSWORD"))
print("DB_NAME:", os.getenv("DB_NAME"))
print("DB_PORT:", os.getenv("DB_PORT"))
