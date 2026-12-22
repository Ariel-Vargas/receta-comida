"""Demo web: comida internacional (incluyendo Ecuador), calorías scrapeadas en BD y ¿Qué cocino hoy?

Ejecutar:  streamlit run app.py
"""
import sqlite3

import altair as alt
import pandas as pd
import streamlit as st

import analisis
import db
from calorias import BASICOS
from db import RUTA_DB

st.set_page_config(page_title="Cocinas del mundo", page_icon="🍲", layout="wide")
NARANJA, AZUL = "#E07A3F", "#3F7FBF"
CATEGORIAS = {
    "Beef": "Res", "Breakfast": "Desayuno", "Chicken": "Pollo", "Dessert": "Postre",
    "Goat": "Cabra", "Lamb": "Cordero", "Miscellaneous": "Varios", "Pasta": "Pasta",
    "Pork": "Cerdo", "Seafood": "Pescados y mariscos", "Side": "Acompañante",
    "Starter": "Entrada", "Vegan": "Vegano", "Vegetarian": "Vegetariano",
}

if not RUTA_DB.exists():
    st.error("No existe la base de datos. Inicia el proyecto con:  `python main.py`")
    st.stop()

# Asegura que el esquema (nutricion_ingredientes y origen_calorias) exista
db.conectar(RUTA_DB).close()


def conexion():
    return sqlite3.connect(RUTA_DB, check_same_thread=False)


@st.cache_data
def cargar(consulta: str, params: tuple = ()):
    with conexion() as con:
        return pd.read_sql(consulta, con, params=params)


@st.cache_data
def distintivos(area):
    with conexion() as con:
        return analisis.ingredientes_distintivos(con, area)


@st.cache_data
def mas_usados(area):
    with conexion() as con:
        return analisis.ingredientes_mas_usados(con, area)


@st.cache_data
def buscar(tengo, ignorar, max_faltan):
    with conexion() as con:
        return analisis.que_cocino(con, list(tengo), ignorar, max_faltan)


def cat_es(c):
    return CATEGORIAS.get(c, c or "")


def miniatura_imagen(url: str) -> str:
    if not url:
        return ""
    if "themealdb.com" in url and not url.endswith("/preview"):
        return url + "/preview"
    return url


def barras(df, x, y, titulo, formato=",.0f", color=NARANJA, tooltip=None):
    if df.empty:
        st.info("Sin datos suficientes.")
        return
    graf = (alt.Chart(df, title=titulo).mark_bar(cornerRadiusEnd=3, color=color)
            .encode(x=alt.X(f"{x}:Q", title=None, axis=alt.Axis(format=formato)),
                    y=alt.Y(f"{y}:N", sort="-x", title=None),
                    tooltip=tooltip or [y, alt.Tooltip(x, format=formato)])
            .properties(height=28 * len(df) + 50))
    st.altair_chart(graf, width="stretch")


# ---------- Ficha de receta (se usa en las pestañas 2 y 3) ----------
def ficha_receta(receta_id: int, prefijo: str, tengo=None):
    r = cargar("""SELECT r.*, COALESCE(p.pais_es, r.area) AS pais FROM recetas r
                  LEFT JOIN paises p ON p.area = r.area WHERE r.id = ?""", (receta_id,)).iloc[0]
    ing = cargar("""SELECT nombre_es AS ingrediente, grupo, medida, gramos_est AS gramos,
                           kcal_est AS kcal, encontrado
                    FROM ingredientes_receta WHERE receta_id = ? ORDER BY orden""", (receta_id,))
    pasos = cargar("""SELECT paso, COALESCE(texto_es, texto_en) AS texto, texto_es IS NOT NULL AS es
                      FROM pasos_receta WHERE receta_id = ? ORDER BY paso""", (receta_id,))

    st.markdown(f"## {r['nombre']}")
    st.caption(f"{r['pais']} · {cat_es(r['categoria'])}")

    izq, der = st.columns([1, 2], gap="large")
    with izq:
        if r["imagen"]:
            st.image(r["imagen"], width="stretch")
        porciones_base = int(r["porciones"] or 4)
        porciones = st.number_input("Porciones", 1, 16, min(max(porciones_base, 1), 16), key=f"{prefijo}-porc")
        a, b = st.columns(2)
        a.metric("kcal por porción", f"{r['kcal_total'] / porciones:,.0f}")
        b.metric("kcal de la receta", f"{r['kcal_total']:,.0f}")
        if r.get("origen_calorias") == "scraping_receta":
            st.caption(
                f"Calorías scrapeadas directamente de la receta ({porciones_base} porciones originales). "
                f"Desglose por ingrediente calculado desde BD ({r['pct_estimado']:.0f} % cubiertos)."
            )
        else:
            st.caption(
                f"Calculado con el {r['pct_estimado']:.0f} % de ingredientes usando calorías scrapeadas "
                f"en `nutricion_ingredientes` ({porciones_base} porciones base)."
            )
        if r["fuente"]:
            st.markdown(f"[🔗 Ver receta original]({r['fuente']})")
        if r["youtube"]:
            st.markdown(f"[▶ Ver video de la receta]({r['youtube']})")

    with der:
        st.markdown("#### Ingredientes")
        tabla = ing.copy()
        tabla["kcal por porción"] = tabla["kcal"] / porciones
        columnas = ["ingrediente", "medida", "gramos", "kcal por porción"]
        if tengo is not None:
            tengo_total = set(tengo) | BASICOS
            tabla.insert(0, "¿Lo tienes?", tabla["grupo"].map(lambda g: "✅" if g in tengo_total else "🛒 falta"))
            columnas = ["¿Lo tienes?"] + columnas
        st.dataframe(tabla[columnas], hide_index=True, width="stretch",
                     column_config={"gramos": st.column_config.NumberColumn(format="%.0f g"),
                                    "kcal por porción": st.column_config.NumberColumn(format="%.0f")})
        aporte = tabla.dropna(subset=["kcal"]).sort_values("kcal", ascending=False).head(8)
        barras(aporte, "kcal por porción", "ingrediente", "¿De dónde vienen las calorías? (kcal por porción)",
               color=AZUL)

    st.markdown("#### Preparación paso a paso")
    if pasos.empty:
        st.info("La fuente no trae instrucciones para esta receta.")
    else:
        if not pasos["es"].all():
            st.caption("Algunos pasos quedaron en inglés porque no se tradujeron durante la extracción.")
        hechos = 0
        for _, p in pasos.iterrows():
            if st.checkbox(f"**Paso {p['paso']}.** {p['texto']}", key=f"{prefijo}-paso-{p['paso']}"):
                hechos += 1
        st.progress(hechos / len(pasos), text=f"{hechos} de {len(pasos)} pasos completados")
        if hechos == len(pasos):
            st.success(f"¡Listo! Buen provecho: unas {r['kcal_total'] / porciones:,.0f} kcal por porción.")


# ---------- Barra lateral ----------
resumen = cargar("SELECT COUNT(*) recetas, COUNT(DISTINCT area) paises FROM recetas").iloc[0]
with st.sidebar:
    st.header("🍲 Cocinas del mundo")
    st.metric("Recetas", int(resumen["recetas"]))
    st.metric("Países", int(resumen["paises"]))

tab1, tab2, tab3 = st.tabs([
    "🌍 Comida internacional",
    "📖 Recetas internacionales",
    "🍳 ¿Qué cocino hoy?",
])

# ---------- 1. Análisis de la comida internacional ----------
with tab1:
    st.subheader("Los ingredientes principales de la comida internacional")
    c1, c2 = st.columns(2)
    with c1:
        top = cargar("""SELECT nombre_es AS ingrediente, COUNT(DISTINCT receta_id) recetas
                        FROM ingredientes_receta WHERE grupo NOT IN ('sal','agua','pimienta')
                        GROUP BY nombre_es ORDER BY recetas DESC LIMIT 15""")
        total = int(resumen["recetas"]) or 1
        barras(top.assign(pct=100 * top["recetas"] / total), "pct", "ingrediente",
               "Ingredientes más usados en el mundo (% de recetas)")
    with c2:
        pan = cargar("""SELECT COALESCE(p.pais_es, r.area) AS pais, COUNT(*) recetas,
                               ROUND(AVG(r.kcal_porcion)) kcal
                        FROM recetas r LEFT JOIN paises p ON p.area = r.area
                        WHERE r.area <> 'Unknown' GROUP BY r.area""")
        barras(pan, "kcal", "pais", "Calorías promedio por porción, por país", color=AZUL,
               tooltip=["pais", "kcal", "recetas"])

    st.divider()
    st.subheader("La cocina de cada país")
    paises = cargar("""SELECT r.area, COALESCE(p.pais_es, r.area) AS pais, COUNT(*) n,
                              p.descripcion, p.fuente_url, ROUND(AVG(r.kcal_porcion)) kcal
                       FROM recetas r LEFT JOIN paises p ON p.area = r.area
                       WHERE r.area <> 'Unknown' GROUP BY r.area ORDER BY pais""")
    lista_paises = paises["pais"].tolist()
    idx_default = lista_paises.index("Ecuador") if "Ecuador" in lista_paises else 0
    nombre = st.selectbox(
        "Elige un país",
        lista_paises,
        index=idx_default,
        format_func=lambda p: f"{p} ({int(paises.loc[paises.pais == p, 'n'].iloc[0])} recetas)",
    )
    fila = paises[paises["pais"] == nombre].iloc[0]
    dist = distintivos(fila["area"])
    if fila["descripcion"]:
        st.write(fila["descripcion"])
        st.caption(f"Fuente: [Wikipedia]({fila['fuente_url']})")
    m1, m2, m3 = st.columns(3)
    m1.metric("Recetas", int(fila["n"]))
    m2.metric("kcal promedio por porción", f"{fila['kcal']:,.0f}")
    m3.metric("Ingrediente más característico", dist["ingrediente"].iloc[0] if not dist.empty else "—")
    c1, c2 = st.columns(2)
    with c1:
        barras(dist, "lift", "ingrediente", "Ingredientes que la definen (× el promedio mundial)", ".1f",
               tooltip=["ingrediente", alt.Tooltip("lift", format=".1f"), "recetas"])
    with c2:
        barras(mas_usados(fila["area"]), "pct_pais", "ingrediente", "Ingredientes más usados (% de recetas)",
               tooltip=["ingrediente", alt.Tooltip("pct_pais", format=".0f"), "recetas"])

# ---------- 2. Explorador de recetas internacionales ----------
with tab2:
    st.subheader("Explora cualquier receta y sus calorías")
    todas = cargar("""SELECT r.id, r.nombre, COALESCE(p.pais_es, r.area) AS pais, r.categoria,
                             r.kcal_porcion, r.imagen, r.origen_calorias
                      FROM recetas r LEFT JOIN paises p ON p.area = r.area ORDER BY r.nombre""")
    todas["categoria_es"] = todas["categoria"].map(cat_es)
    f1, f2, f3, f4 = st.columns([1, 1, 1, 1])
    sel_pais = f1.multiselect("País", sorted(todas["pais"].unique()), placeholder="Todos")
    sel_cat = f2.multiselect("Categoría", sorted(todas["categoria_es"].unique()), placeholder="Todas")
    texto = f3.text_input("Buscar por nombre", placeholder="ej. encebollado, curry, taco...")
    tope_max = int(max(todas["kcal_porcion"].max(), 2500)) if not todas.empty else 2500
    tope = f4.slider("Máximo de kcal por porción", 100, tope_max, tope_max, step=50)
    vista = todas[todas["kcal_porcion"] <= tope]
    if sel_pais:
        vista = vista[vista["pais"].isin(sel_pais)]
    if sel_cat:
        vista = vista[vista["categoria_es"].isin(sel_cat)]
    if texto:
        vista = vista[vista["nombre"].str.contains(texto, case=False, na=False)]

    st.caption(f"{len(vista)} recetas")
    st.dataframe(vista[["nombre", "pais", "categoria_es", "kcal_porcion"]], hide_index=True,
                 width="stretch", height=260,
                 column_config={"nombre": "Receta", "pais": "País", "categoria_es": "Categoría",
                                "kcal_porcion": st.column_config.ProgressColumn(
                                    "kcal por porción", format="%.0f", min_value=0,
                                    max_value=float(max(todas["kcal_porcion"].max(), 1)))})
    if not vista.empty:
        elegida = st.selectbox("Abrir receta", vista["nombre"], key="exp-sel")
        st.divider()
        rid = int(vista.loc[vista["nombre"] == elegida, "id"].iloc[0])
        ficha_receta(rid, prefijo=f"exp-{rid}")

# ---------- 3. ¿Qué cocino hoy? ----------
with tab3:
    st.subheader("Marca lo que tienes en casa")
    opciones = cargar("""SELECT grupo, COUNT(DISTINCT receta_id) n FROM ingredientes_receta
                         GROUP BY grupo ORDER BY n DESC""")
    opciones = opciones[~opciones["grupo"].isin(BASICOS)]
    sugeridos = [g for g in ["pollo", "arroz", "cebolla", "ajo", "tomate"] if g in set(opciones["grupo"])]
    tengo = st.multiselect("Ingredientes que tengo", opciones["grupo"], default=sugeridos,
                           placeholder="Escribe: pollo, arroz, yuca, plátano verde...")
    f1, f2, f3 = st.columns(3)
    ignorar = f1.toggle("Ya tengo sal, pimienta, aceite y agua", value=True)
    max_faltan = f2.slider("Máximo de ingredientes que me faltan", 0, 10, 5)
    max_kcal = f3.slider("Máximo de kcal por porción", 100, 2500, 2500, step=50, key="qc-kcal")

    if not tengo:
        st.info("Elige al menos un ingrediente.")
    else:
        res = buscar(tuple(sorted(tengo)), ignorar, max_faltan)
        if not res.empty:
            res = res[res["kcal_porcion"] <= max_kcal]
        if res.empty:
            st.warning("No encontré recetas. Prueba agregando ingredientes o permitiendo que falten más.")
        else:
            st.success(f"Puedes preparar {len(res)} recetas. Arriba, las que usan más de lo que ya tienes.")
            mostrar = res.head(8)
            cols = st.columns(4)
            for i, (_, r) in enumerate(mostrar.iterrows()):
                with cols[i % 4].container(border=True):
                    if r["imagen"]:
                        st.image(miniatura_imagen(r["imagen"]), width="stretch")
                    st.markdown(f"**{r['nombre']}**  \n{r['pais']} · {r['kcal_porcion']:,.0f} kcal/porción")
                    st.progress(int(r["coincidencia"]) / 100, text=f"Tienes el {r['coincidencia']} %")
                    st.caption("✅ No te falta nada" if r["faltan"] == 0 else f"🛒 Falta: {r['lista_faltan']}")
            elegida = st.selectbox("Elige una receta para cocinarla paso a paso", res["nombre"], key="qc-sel")
            st.divider()
            rid = int(res.loc[res["nombre"] == elegida, "receta_id"].iloc[0])
            ficha_receta(rid, prefijo=f"qc-{rid}", tengo=tengo)
