"""Proceso completo: extrae, transforma y guarda todo en cocinas.db (sin archivos CSV).
Normalmente lo llama main.py automáticamente.

Uso directo (opcional):
    python etl.py                         # TheMealDB + Ecuador + scraping de calorías + Wikipedia
    python etl.py --traducir              # además traduce pasos e ingredientes al español
    python etl.py --sin-wiki              # omite descripciones de Wikipedia
    python etl.py --solo-ecuador-calorias # mantiene recetas actuales, agrega Ecuador y recalcula calorías scrapeadas
    python etl.py --ejemplo               # datos de ejemplo, sin internet
"""
import argparse
import json
from datetime import datetime
from pathlib import Path

import calorias
import db
import scraper

PORCIONES_POR_DEFECTO = 4  # TheMealDB no indica porciones
MAX_SCRAPE_INDIVIDUAL = 25  # límite de búsquedas individuales por ejecución para no saturar


def cargar_recetas_ejemplo():
    ruta = Path(__file__).parent / "datos_ejemplo" / "recetas_ejemplo.json"
    return json.loads(ruta.read_text(encoding="utf-8"))


def poblar_nutricion_desde_web(con, forzar: bool = False):
    """Scrapea las calorías por 100 g desde la web y las guarda en cocinas.db."""
    actual = con.execute("SELECT COUNT(*) FROM nutricion_ingredientes").fetchone()[0]
    if actual > 0 and not forzar:
        print(f"Nutrición en BD ya disponible ({actual} ingredientes scrapeados).")
        return
    registros = scraper.scrapear_calorias_web()
    if forzar and len(registros) > 1000:
        # Quitar las filas anteriores de estas fuentes para no conservar valores obsoletos
        con.execute("DELETE FROM nutricion_ingredientes WHERE fuente IN ('calories.info', 'tabladecalorias.net')")
    guardados = db.guardar_nutricion(con, registros)
    print(f"Guardados {guardados} ingredientes con calorías scrapeadas en nutricion_ingredientes.")


def completar_faltantes_desde_web(con, ingredientes_unicos: set[str], tabla: dict):
    """Para los ingredientes de las recetas que no coincidieron con las tablas principales,
    scrapea sus calorías individualmente y las guarda en nutricion_ingredientes (caché en BD)."""
    faltantes = sorted(
        n for n in ingredientes_unicos
        if calorias.buscar_ingrediente(n, tabla)[0] is None
    )
    if not faltantes:
        return tabla

    lote = faltantes[:MAX_SCRAPE_INDIVIDUAL]
    print(f"Scrapeando calorías individuales para {len(lote)} ingredientes faltantes (de {len(faltantes)})...")
    nuevos = []
    for idx, nombre in enumerate(lote, 1):
        reg = scraper.scrapear_caloria_ingrediente(nombre)
        if reg:
            nuevos.append(reg)
            print(f"  [{idx}/{len(lote)}] {nombre} -> {reg['kcal_100g']} kcal/100g ({reg['fuente']})")
    if nuevos:
        db.guardar_nutricion(con, nuevos)
        print(f"Se agregaron {len(nuevos)} ingredientes nuevos a nutricion_ingredientes.")
    return db.cargar_nutricion(con)


def guardar_receta(con, m: dict, tabla: dict, ahora: str):
    """Calcula calorías desde nutricion_ingredientes (SQLite) y guarda receta, ingredientes y pasos."""
    rid = int(m["idMeal"])
    filas = []
    for orden, nombre, medida in scraper.ingredientes_de(m):
        est = calorias.estimar(nombre, medida, tabla)
        filas.append((
            rid, orden, nombre, medida, est["nombre_es"], est["grupo"],
            est["gramos_est"], est["kcal_est"], est["encontrado"],
        ))

    porciones = m.get("_porciones") or PORCIONES_POR_DEFECTO
    kcal_porcion_scrapeada = m.get("_kcal_porcion_scrapeada")
    kcal_ing_total = sum(f[7] or 0 for f in filas)
    pct = 100 * sum(f[8] for f in filas) / len(filas) if filas else 0

    if kcal_porcion_scrapeada and kcal_porcion_scrapeada >= 40:
        kcal_porcion = round(kcal_porcion_scrapeada)
        kcal_total = round(kcal_porcion_scrapeada * porciones)
        origen_calorias = "scraping_receta"
    else:
        kcal_total = round(kcal_ing_total)
        kcal_porcion = round(kcal_ing_total / porciones)
        origen_calorias = "scraping_ingredientes"

    con.execute(
        """INSERT OR REPLACE INTO recetas
               (id, nombre, area, categoria, instrucciones, imagen, youtube, fuente,
                porciones, kcal_total, kcal_porcion, pct_estimado, actualizado, origen_calorias)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            rid, m.get("strMeal"), m["_pais"], m.get("strCategory"),
            m.get("strInstructions"), m.get("strMealThumb"), m.get("strYoutube"),
            m.get("strSource"), porciones, kcal_total, kcal_porcion,
            round(pct, 1), ahora, origen_calorias,
        ),
    )
    con.execute("DELETE FROM ingredientes_receta WHERE receta_id = ?", (rid,))
    con.executemany("INSERT INTO ingredientes_receta VALUES (?,?,?,?,?,?,?,?,?)", filas)

    con.execute("DELETE FROM pasos_receta WHERE receta_id = ?", (rid,))
    if m.get("_pasos_es"):
        con.executemany(
            "INSERT INTO pasos_receta (receta_id, paso, texto_en, texto_es) VALUES (?,?,?,?)",
            [(rid, n, t, t) for n, t in enumerate(m["_pasos_es"], 1)],
        )
    else:
        con.executemany(
            "INSERT INTO pasos_receta (receta_id, paso, texto_en) VALUES (?,?,?)",
            [(rid, n, t) for n, t in enumerate(scraper.dividir_pasos(m.get("strInstructions")), 1)],
        )


def borrar_recetas_de(con, area: str):
    """Elimina las recetas de un país (con sus ingredientes y pasos) antes de reemplazarlas."""
    for tabla_hija in ("ingredientes_receta", "pasos_receta"):
        con.execute(
            f"DELETE FROM {tabla_hija} WHERE receta_id IN (SELECT id FROM recetas WHERE area = ?)", (area,)
        )
    con.execute("DELETE FROM recetas WHERE area = ?", (area,))


def recalcular_recetas_existentes(con, tabla: dict, ahora: str):
    """Recalcula calorías de recetas ya almacenadas en cocinas.db usando nutricion_ingredientes."""
    recetas_bd = con.execute(
        "SELECT id, porciones, origen_calorias, kcal_porcion FROM recetas"
    ).fetchall()
    for rid, porciones, origen_cal, kcal_porc_actual in recetas_bd:
        porciones = porciones or PORCIONES_POR_DEFECTO
        ings = con.execute(
            """SELECT orden, ingrediente_original, medida
               FROM ingredientes_receta WHERE receta_id = ? ORDER BY orden""",
            (rid,),
        ).fetchall()
        filas = []
        for orden, nombre, medida in ings:
            est = calorias.estimar(nombre, medida, tabla)
            filas.append((
                rid, orden, nombre, medida, est["nombre_es"], est["grupo"],
                est["gramos_est"], est["kcal_est"], est["encontrado"],
            ))
        con.execute("DELETE FROM ingredientes_receta WHERE receta_id = ?", (rid,))
        con.executemany("INSERT INTO ingredientes_receta VALUES (?,?,?,?,?,?,?,?,?)", filas)

        kcal_ing_total = sum(f[7] or 0 for f in filas)
        pct = 100 * sum(f[8] for f in filas) / len(filas) if filas else 0
        if origen_cal == "scraping_receta" and kcal_porc_actual and kcal_porc_actual > 0:
            kcal_porcion = round(kcal_porc_actual)
            kcal_total = round(kcal_porc_actual * porciones)
            nuevo_origen = "scraping_receta"
        else:
            kcal_total = round(kcal_ing_total)
            kcal_porcion = round(kcal_ing_total / porciones)
            nuevo_origen = "scraping_ingredientes"

        con.execute(
            """UPDATE recetas
               SET kcal_total = ?, kcal_porcion = ?, pct_estimado = ?,
                   actualizado = ?, origen_calorias = ?
               WHERE id = ?""",
            (kcal_total, kcal_porcion, round(pct, 1), ahora, nuevo_origen, rid),
        )


def traducir_pendientes(con):
    """Traduce pasos e ingredientes sin nombre en español usando caché en SQLite."""
    pendientes = [r[0] for r in con.execute(
        """SELECT DISTINCT t FROM (
               SELECT texto_en AS t FROM pasos_receta WHERE texto_es IS NULL
               UNION SELECT ingrediente_original FROM ingredientes_receta WHERE encontrado = 0)
           WHERE t IS NOT NULL AND t NOT IN (SELECT texto_en FROM traducciones)"""
    )]
    if not pendientes:
        return
    print(f"Traduciendo {len(pendientes)} textos al español...")
    for original, traducido in zip(pendientes, scraper.traducir(pendientes)):
        if traducido:
            con.execute("INSERT OR REPLACE INTO traducciones VALUES (?,?)", (original, traducido))
    con.commit()


def aplicar_traducciones(con):
    con.execute(
        """UPDATE pasos_receta SET texto_es = COALESCE(
               texto_es,
               (SELECT texto_es FROM traducciones t WHERE t.texto_en = pasos_receta.texto_en)
           )"""
    )
    con.execute(
        """UPDATE ingredientes_receta SET
               nombre_es = COALESCE((SELECT texto_es FROM traducciones t
                         WHERE t.texto_en = ingredientes_receta.ingrediente_original), nombre_es),
               grupo = LOWER(COALESCE((SELECT texto_es FROM traducciones t
                         WHERE t.texto_en = ingredientes_receta.ingrediente_original), grupo))
           WHERE encontrado = 0"""
    )


def poblar_paises(con, areas: list[str], ejemplo: bool, sin_wiki: bool):
    print(f"Actualizando {len(areas)} países...")
    for n, area in enumerate(areas, 1):
        pais_es = scraper.pais_en_espanol(area)
        existente = con.execute(
            "SELECT descripcion FROM paises WHERE area = ?", (area,)
        ).fetchone()
        tiene_desc = bool(existente and existente[0])
        desc, url = (None, None)
        if area != "Unknown" and not ejemplo and not sin_wiki and not tiene_desc:
            desc, url = scraper.descripcion_wikipedia(pais_es)
            print(f"  [{n}/{len(areas)}] Wikipedia {pais_es}: {'ok' if desc else 'sin artículo'}")
        con.execute(
            """INSERT INTO paises (area, pais_es, descripcion, fuente_url) VALUES (?,?,?,?)
               ON CONFLICT(area) DO UPDATE SET
                   pais_es    = excluded.pais_es,
                   descripcion = COALESCE(excluded.descripcion, paises.descripcion),
                   fuente_url  = COALESCE(excluded.fuente_url, paises.fuente_url)""",
            (area, pais_es, desc, url),
        )
        con.commit()


def main(argv=None):
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--ejemplo", action="store_true", help="usar datos de ejemplo sin internet")
    ap.add_argument("--sin-wiki", action="store_true", help="no extraer descripciones de Wikipedia")
    ap.add_argument("--traducir", action="store_true", help="traducir pasos e ingredientes al español")
    ap.add_argument("--limite-ecuador", type=int, default=25, help="máximo de recetas ecuatorianas a scrapear")
    ap.add_argument(
        "--solo-ecuador-calorias",
        action="store_true",
        help="mantiene las recetas ya descargadas de TheMealDB, agrega Ecuador y recalcula calorías scrapeadas",
    )
    ap.add_argument(
        "--actualizar-calorias",
        action="store_true",
        help="vuelve a scrapear las tablas web de calorías aunque ya existan en la BD",
    )
    args = ap.parse_args(argv)

    con = db.conectar()
    ahora = datetime.now().isoformat(timespec="seconds")

    if args.ejemplo:
        datos_ej = cargar_recetas_ejemplo()
        recetas = datos_ej["meals"]
        for m in recetas:
            m["_pais"] = scraper.pais_de(m, {})
        # Guardar nutrición de ejemplo dentro de SQLite (nunca desde CSV)
        nut_ej = datos_ej.get("nutricion_ejemplo") or []
        for reg in nut_ej:
            reg.setdefault("actualizado", ahora)
            reg.setdefault("fuente", "ejemplo")
        db.guardar_nutricion(con, nut_ej)
        tabla = db.cargar_nutricion(con)
        areas = sorted({m["_pais"] for m in recetas})
        poblar_paises(con, areas, ejemplo=True, sin_wiki=True)
        for m in recetas:
            guardar_receta(con, m, tabla, ahora)
        trad = datos_ej.get("traducciones", {})
        con.executemany("INSERT OR REPLACE INTO traducciones VALUES (?,?)", trad.items())
        aplicar_traducciones(con)
        con.execute(
            "INSERT INTO extracciones (fecha, recetas, paises, origen) VALUES (?,?,?,?)",
            (ahora, len(recetas), len(areas), "ejemplo"),
        )
        con.commit()
        con.close()
        print(f"Listo (ejemplo). Base guardada en {db.RUTA_DB.name}")
        return

    # 1. Scrapear tablas web de calorías -> SQLite (nutricion_ingredientes)
    poblar_nutricion_desde_web(con, forzar=args.actualizar_calorias)
    tabla = db.cargar_nutricion(con)
    if not tabla:
        con.close()
        raise RuntimeError(
            "No se pudieron obtener calorías por web scraping (sin conexión o fuentes inaccesibles). "
            "No se modificaron las recetas existentes."
        )

    # 2. Obtener recetas (TheMealDB + Ecuador)
    recetas_nuevas = []
    if not args.solo_ecuador_calorias:
        print("Descargando recetas internacionales de TheMealDB...")
        recetas_mundo = scraper.recetas_themealdb()
        gentilicios = scraper.gentilicios_themealdb()
        for m in recetas_mundo:
            m["_pais"] = scraper.pais_de(m, gentilicios)
        recetas_nuevas.extend(recetas_mundo)

    recetas_ec = scraper.recetas_ecuador(limite=args.limite_ecuador)
    actuales_ec = con.execute("SELECT COUNT(*) FROM recetas WHERE area = 'Ecuador'").fetchone()[0]
    if len(recetas_ec) < min(args.limite_ecuador, actuales_ec):
        print(f"Solo se obtuvieron {len(recetas_ec)} recetas de Ecuador: se conservan las {actuales_ec} actuales.")
        recetas_ec = []
    recetas_nuevas.extend(recetas_ec)

    # 3. Completar con scraping individual cualquier ingrediente faltante en nutricion_ingredientes
    ing_unicos = {
        nombre for m in recetas_nuevas for _, nombre, _ in scraper.ingredientes_de(m)
    }
    if args.solo_ecuador_calorias:
        ing_unicos.update(
            r[0] for r in con.execute("SELECT DISTINCT ingrediente_original FROM ingredientes_receta").fetchall()
            if r[0]
        )
    tabla = completar_faltantes_desde_web(con, ing_unicos, tabla)

    # 4. Guardar recetas y recalcular si estamos en modo incremental
    areas_nuevas = {m["_pais"] for m in recetas_nuevas}
    if args.solo_ecuador_calorias:
        areas_existentes = {r[0] for r in con.execute("SELECT DISTINCT area FROM recetas").fetchall()}
        areas = sorted(areas_existentes | areas_nuevas)
    else:
        areas = sorted(areas_nuevas)

    poblar_paises(con, areas, ejemplo=False, sin_wiki=args.sin_wiki)

    if recetas_ec:
        borrar_recetas_de(con, "Ecuador")

    if args.solo_ecuador_calorias:
        if recetas_ec:
            # Reemplaza recetas anteriores de Ecuador por las recién scrapeadas
            con.execute("DELETE FROM ingredientes_receta WHERE receta_id IN (SELECT id FROM recetas WHERE area = 'Ecuador')")
            con.execute("DELETE FROM pasos_receta WHERE receta_id IN (SELECT id FROM recetas WHERE area = 'Ecuador')")
            con.execute("DELETE FROM recetas WHERE area = 'Ecuador'")
        print("Recalculando calorías de las recetas existentes usando nutricion_ingredientes (BD)...")
        recalcular_recetas_existentes(con, tabla, ahora)

    print(f"Guardando {len(recetas_nuevas)} recetas con calorías desde la base de datos...")
    for m in recetas_nuevas:
        guardar_receta(con, m, tabla, ahora)

    if args.traducir:
        traducir_pendientes(con)
    aplicar_traducciones(con)

    total_recetas = con.execute("SELECT COUNT(*) FROM recetas").fetchone()[0]
    total_paises = con.execute("SELECT COUNT(DISTINCT area) FROM recetas").fetchone()[0]
    total_nut = con.execute("SELECT COUNT(*) FROM nutricion_ingredientes").fetchone()[0]

    con.execute(
        "INSERT INTO extracciones (fecha, recetas, paises, origen) VALUES (?,?,?,?)",
        (ahora, total_recetas, total_paises, "TheMealDB+Ecuador+CaloriasWeb"),
    )
    con.commit()

    sin_dato = con.execute(
        """SELECT ingrediente_original, COUNT(*) c FROM ingredientes_receta
           WHERE encontrado = 0 GROUP BY 1 ORDER BY c DESC LIMIT 10"""
    ).fetchall()
    con.close()

    print(f"Listo. Base guardada en {db.RUTA_DB.name}: {total_recetas} recetas, {total_paises} países, "
          f"{total_nut} ingredientes con calorías en BD.")
    if sin_dato:
        print("Ingredientes aún sin coincidencia calórica:")
        for nombre, c in sin_dato:
            print(f"  {nombre}: {c} recetas")


if __name__ == "__main__":
    main()
