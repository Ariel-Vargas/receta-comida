"""Consultas de análisis que usa la demo (y que puedes mostrar en tu informe)."""
import pandas as pd

from calorias import BASICOS


def ingredientes_por_receta(con) -> pd.DataFrame:
    return pd.read_sql(
        """SELECT DISTINCT i.receta_id, i.nombre_es, i.grupo, r.area, p.pais_es
           FROM ingredientes_receta i JOIN recetas r ON r.id = i.receta_id
           LEFT JOIN paises p ON p.area = r.area""", con)


def ingredientes_distintivos(con, area: str, minimo: int = 2, top: int = 12) -> pd.DataFrame:
    """Ingredientes que definen una cocina.

    lift = (% de recetas del país que lo usan) / (% de recetas de todo el mundo que lo usan)
    Un lift de 3 significa que en ese país aparece 3 veces más que en el promedio.
    """
    df = ingredientes_por_receta(con)
    df = df[~df["grupo"].isin(BASICOS)].drop_duplicates(["receta_id", "nombre_es"])
    total_recetas = df["receta_id"].nunique()
    recetas_pais = df.loc[df["area"] == area, "receta_id"].nunique()
    if recetas_pais == 0:
        return pd.DataFrame()
    global_ = df.groupby("nombre_es")["receta_id"].nunique() / total_recetas
    pais = df[df["area"] == area].groupby("nombre_es")["receta_id"].nunique()
    res = pd.DataFrame({"recetas": pais, "pct_pais": 100 * pais / recetas_pais})
    res["pct_mundo"] = 100 * global_.reindex(res.index)
    res["lift"] = res["pct_pais"] / res["pct_mundo"]
    minimo = min(minimo, recetas_pais)  # países con pocas recetas
    res = res[res["recetas"] >= minimo]
    return (res.sort_values(["lift", "recetas"], ascending=False).head(top)
               .reset_index().rename(columns={"nombre_es": "ingrediente"}))


def ingredientes_mas_usados(con, area: str, top: int = 12) -> pd.DataFrame:
    df = ingredientes_por_receta(con)
    df = df[(df["area"] == area) & ~df["grupo"].isin(BASICOS)]
    n = df["receta_id"].nunique() or 1
    res = df.groupby("nombre_es")["receta_id"].nunique().sort_values(ascending=False).head(top)
    return pd.DataFrame({"ingrediente": res.index, "recetas": res.values,
                         "pct_pais": 100 * res.values / n})


def que_cocino(con, tengo: list, ignorar_basicos=True, max_faltantes=3) -> pd.DataFrame:
    """Ordena las recetas según cuántos de sus ingredientes ya tienes."""
    tengo = {t.lower() for t in tengo}
    if ignorar_basicos:
        tengo |= BASICOS
    ing = pd.read_sql("SELECT receta_id, grupo, nombre_es FROM ingredientes_receta", con)
    filas = []
    for rid, g in ing.groupby("receta_id"):
        grupos = set(g["grupo"])
        faltan = grupos - tengo
        usados = (grupos & tengo) - (BASICOS if ignorar_basicos else set())
        if not usados or len(faltan) > max_faltantes:
            continue
        nombres_faltan = sorted(set(g.loc[g["grupo"].isin(faltan), "nombre_es"]))
        filas.append({"receta_id": rid, "coincidencia": round(100 * len(grupos & tengo) / len(grupos)),
                      "usa": len(usados), "faltan": len(faltan),
                      "lista_faltan": ", ".join(nombres_faltan)})
    if not filas:
        return pd.DataFrame()
    res = pd.DataFrame(filas)
    rec = pd.read_sql("""SELECT r.id AS receta_id, r.nombre, r.categoria, r.imagen,
                                r.kcal_total, r.kcal_porcion, r.pct_estimado, COALESCE(p.pais_es, r.area) AS pais
                         FROM recetas r LEFT JOIN paises p ON p.area = r.area""", con)
    return (res.merge(rec, on="receta_id")
               .sort_values(["faltan", "coincidencia", "usa"], ascending=[True, False, False]))


def resumen_paises(con) -> pd.DataFrame:
    return pd.read_sql(
        """SELECT COALESCE(p.pais_es, r.area) AS pais, r.area, COUNT(*) AS recetas,
                  ROUND(AVG(r.kcal_porcion)) AS kcal_porcion_prom
           FROM recetas r LEFT JOIN paises p ON p.area = r.area
           GROUP BY r.area ORDER BY recetas DESC""", con)
