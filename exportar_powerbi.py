"""Exporta la base de datos a CSV para abrirla en Power BI (Obtener datos > Texto/CSV)."""
import sqlite3
from pathlib import Path

import pandas as pd

import analisis
import db
from db import RUTA_DB

SALIDA = Path(__file__).parent / "powerbi"
SALIDA.mkdir(exist_ok=True)

con = db.conectar(RUTA_DB)
for tabla in ["paises", "recetas", "ingredientes_receta", "nutricion_ingredientes", "extracciones"]:
    pd.read_sql(f"SELECT * FROM {tabla}", con).to_csv(SALIDA / f"{tabla}.csv", index=False, encoding="utf-8-sig")

# Tabla ya calculada con los ingredientes que definen cada cocina
partes = []
for area in pd.read_sql("SELECT DISTINCT area FROM recetas", con)["area"]:
    d = analisis.ingredientes_distintivos(con, area, top=20)
    if not d.empty:
        partes.append(d.assign(area=area))
if partes:
    pd.concat(partes).to_csv(SALIDA / "ingredientes_distintivos.csv", index=False, encoding="utf-8-sig")
con.close()
print(f"CSV guardados en la carpeta {SALIDA.name}/")
