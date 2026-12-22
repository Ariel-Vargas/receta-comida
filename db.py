"""Base de datos SQLite del proyecto (un solo archivo: cocinas.db)."""
import sqlite3
from pathlib import Path

RUTA_DB = Path(__file__).parent / "cocinas.db"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS paises (
    area         TEXT PRIMARY KEY,   -- nombre/área del país, ej. 'Ecuador', 'Mexico'
    pais_es      TEXT,
    descripcion  TEXT,               -- primer párrafo de Wikipedia (scraping)
    fuente_url   TEXT
);
CREATE TABLE IF NOT EXISTS recetas (
    id              INTEGER PRIMARY KEY,
    nombre          TEXT,
    area            TEXT REFERENCES paises(area),
    categoria       TEXT,
    instrucciones   TEXT,
    imagen          TEXT,
    youtube         TEXT,
    fuente          TEXT,
    porciones       INTEGER,
    kcal_total      REAL,
    kcal_porcion    REAL,
    pct_estimado    REAL,            -- % de ingredientes con calorías encontradas en BD
    actualizado     TEXT,
    origen_calorias TEXT             -- 'scraping_receta' o 'scraping_ingredientes'
);
CREATE TABLE IF NOT EXISTS ingredientes_receta (
    receta_id            INTEGER REFERENCES recetas(id),
    orden                INTEGER,
    ingrediente_original TEXT,
    medida               TEXT,
    nombre_es            TEXT,
    grupo                TEXT,       -- familia del ingrediente, ej. 'pollo', 'queso'
    gramos_est           REAL,
    kcal_est             REAL,
    encontrado           INTEGER,
    PRIMARY KEY (receta_id, orden)
);
CREATE TABLE IF NOT EXISTS pasos_receta (
    receta_id  INTEGER REFERENCES recetas(id),
    paso       INTEGER,
    texto_en   TEXT,                 -- texto original de la fuente
    texto_es   TEXT,                 -- texto en español (original o traducido)
    PRIMARY KEY (receta_id, paso)
);
CREATE TABLE IF NOT EXISTS traducciones (
    texto_en  TEXT PRIMARY KEY,      -- caché: no se vuelve a traducir lo ya traducido
    texto_es  TEXT
);
CREATE TABLE IF NOT EXISTS nutricion_ingredientes (
    clave       TEXT PRIMARY KEY,    -- ingrediente normalizado (sin tildes, minúsculas)
    nombre_es   TEXT,                -- nombre legible
    grupo       TEXT,                -- familia para "¿Qué cocino hoy?"
    kcal_100g   REAL NOT NULL,       -- calorías por 100 g obtenidas por web scraping
    g_unidad    REAL,                -- peso aproximado de 1 unidad (opcional)
    fuente      TEXT,                -- ej. 'calories.info', 'tabladecalorias.net', 'FatSecret'
    fuente_url  TEXT,                -- URL exacta de la fuente scrapeada
    actualizado TEXT
);
CREATE TABLE IF NOT EXISTS extracciones (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    fecha    TEXT,
    recetas  INTEGER,
    paises   INTEGER,
    origen   TEXT
);
CREATE INDEX IF NOT EXISTS idx_ing_grupo ON ingredientes_receta(grupo);
CREATE INDEX IF NOT EXISTS idx_rec_area ON recetas(area);
CREATE INDEX IF NOT EXISTS idx_nut_grupo ON nutricion_ingredientes(grupo);
"""


def conectar(ruta=RUTA_DB):
    con = sqlite3.connect(ruta)
    con.executescript(ESQUEMA)
    # Migración segura si ya existía cocinas.db sin la columna origen_calorias
    columnas = {fila[1] for fila in con.execute("PRAGMA table_info(recetas)").fetchall()}
    if "origen_calorias" not in columnas:
        con.execute("ALTER TABLE recetas ADD COLUMN origen_calorias TEXT")
        con.commit()
    return con


def cargar_nutricion(con) -> dict:
    """Lee toda la tabla nutricion_ingredientes directamente desde SQLite."""
    filas = con.execute(
        """SELECT clave, nombre_es, grupo, kcal_100g, g_unidad, fuente, fuente_url
           FROM nutricion_ingredientes
           WHERE kcal_100g IS NOT NULL"""
    ).fetchall()
    return {
        clave: {
            "nombre_es": nombre_es,
            "grupo": grupo,
            "kcal_100g": float(kcal_100g),
            "g_unidad": float(g_unidad) if g_unidad is not None else None,
            "fuente": fuente,
            "fuente_url": fuente_url,
        }
        for clave, nombre_es, grupo, kcal_100g, g_unidad, fuente, fuente_url in filas
    }


def guardar_nutricion(con, registros):
    """Inserta o actualiza ingredientes con calorías scrapeadas en SQLite."""
    filas = [
        (
            r["clave"],
            r.get("nombre_es") or r["clave"],
            r.get("grupo") or r["clave"],
            float(r["kcal_100g"]),
            r.get("g_unidad"),
            r.get("fuente"),
            r.get("fuente_url"),
            r.get("actualizado"),
        )
        for r in registros
        if r.get("clave") and r.get("kcal_100g") is not None
    ]
    if not filas:
        return 0
    con.executemany(
        """INSERT INTO nutricion_ingredientes
               (clave, nombre_es, grupo, kcal_100g, g_unidad, fuente, fuente_url, actualizado)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(clave) DO UPDATE SET
               nombre_es   = COALESCE(excluded.nombre_es, nutricion_ingredientes.nombre_es),
               grupo       = COALESCE(excluded.grupo, nutricion_ingredientes.grupo),
               kcal_100g   = excluded.kcal_100g,
               g_unidad    = COALESCE(excluded.g_unidad, nutricion_ingredientes.g_unidad),
               fuente      = COALESCE(excluded.fuente, nutricion_ingredientes.fuente),
               fuente_url  = COALESCE(excluded.fuente_url, nutricion_ingredientes.fuente_url),
               actualizado = excluded.actualizado""",
        filas,
    )
    con.commit()
    return len(filas)
