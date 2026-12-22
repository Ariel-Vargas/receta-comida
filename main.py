"""Punto de entrada del proyecto.

    python main.py

1. Si todavía no hay datos completos (TheMealDB + Ecuador + calorías scrapeadas en BD),
   ejecuta UNA VEZ el web scraping y guarda todo en cocinas.db.
2. Si los datos ya existen, se salta el scraping.
3. Abre la demo (frontend) en tu navegador: http://localhost:8501

Opciones:
    python main.py --ejemplo   # usa datos de ejemplo, sin internet (para probar)
    python main.py --rehacer   # borra la base y vuelve a hacer todo el scraping
"""
import argparse
import sqlite3
import subprocess
import sys
from pathlib import Path

import etl
from db import RUTA_DB

CARPETA = Path(__file__).parent
ORIGEN_REAL = "TheMealDB+Ecuador+CaloriasWeb"


def estado_de_los_datos():
    """Devuelve (origen, tiene_ecuador, tiene_nutricion) de la BD actual."""
    if not RUTA_DB.exists():
        return None, False, False
    try:
        with sqlite3.connect(RUTA_DB) as con:
            fila = con.execute(
                "SELECT origen FROM extracciones WHERE recetas > 0 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            origen = fila[0] if fila else None
            ecuador = con.execute(
                "SELECT COUNT(*) FROM recetas WHERE area = 'Ecuador'"
            ).fetchone()[0] > 0
            tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            nut = (
                con.execute("SELECT COUNT(*) FROM nutricion_ingredientes").fetchone()[0] > 0
                if "nutricion_ingredientes" in tablas else False
            )
        return origen, ecuador, nut
    except sqlite3.Error:
        return None, False, False


def main():
    ap = argparse.ArgumentParser(description="Cocinas del mundo: scraping (una vez) + demo web")
    ap.add_argument("--ejemplo", action="store_true", help="usar datos de ejemplo, sin internet")
    ap.add_argument("--rehacer", action="store_true", help="volver a hacer el scraping desde cero")
    ap.add_argument("--puerto", default="8501", help="puerto de la demo (por defecto 8501)")
    args = ap.parse_args()

    queremos = "ejemplo" if args.ejemplo else ORIGEN_REAL
    origen, tiene_ecuador, tiene_nutricion = estado_de_los_datos()
    datos_completos = (
        origen == queremos
        and tiene_nutricion
        and (args.ejemplo or tiene_ecuador)
    )

    if args.rehacer or not datos_completos:
        # Si ya había recetas reales de TheMealDB y solo falta Ecuador + calorías scrapeadas,
        # actualizamos sin perderlas (a menos que pidan --rehacer o --ejemplo).
        puede_actualizar = (
            not args.rehacer
            and not args.ejemplo
            and origen in ("TheMealDB", ORIGEN_REAL)
            and RUTA_DB.exists()
        )
        print("=" * 60)
        print("PASO 1/2 · Web scraping (recetas, Ecuador y calorías -> cocinas.db)")
        print("=" * 60)
        try:
            if args.ejemplo:
                if RUTA_DB.exists():
                    RUTA_DB.unlink()
                etl.main(["--ejemplo"])
            elif puede_actualizar:
                etl.main(["--solo-ecuador-calorias"])
            else:
                if RUTA_DB.exists():
                    RUTA_DB.unlink()
                etl.main(["--traducir"])
        except Exception as e:  # noqa: BLE001
            if not puede_actualizar and RUTA_DB.exists():
                RUTA_DB.unlink()
            sys.exit(
                f"\nEl scraping falló: {e}\n"
                "Revisa tu conexión a internet y vuelve a ejecutar: python main.py"
            )
    else:
        print(f"PASO 1/2 · Los datos ya existen en {RUTA_DB.name}: se omite el scraping.")
        print("          (Para repetirlo: python main.py --rehacer)")

    print("=" * 60)
    print(f"PASO 2/2 · Abriendo la demo en http://localhost:{args.puerto}")
    print("          Para detenerla presiona Ctrl + C")
    print("=" * 60)
    try:
        subprocess.run(
            [
                sys.executable, "-m", "streamlit", "run", str(CARPETA / "app.py"),
                "--server.port", args.puerto, "--browser.gatherUsageStats", "false",
            ],
            cwd=CARPETA,
            check=False,
        )
    except KeyboardInterrupt:
        print("\nDemo detenida.")


if __name__ == "__main__":
    main()
