"""Extracción de datos reales por API y web scraping:
  1. Recetas internacionales de TheMealDB (API pública en JSON).
  2. Recetas de Ecuador por web scraping HTML + JSON-LD (Laylita.com y RecetasGratis.net).
  3. Calorías por 100 g por web scraping HTML (calories.info, tabladecalorias.net, FatSecret)
     y Open Food Facts / USDA opcional, guardadas directamente en cocinas.db.
  4. Descripción de cada cocina desde Wikipedia en español (web scraping del HTML).
"""
from datetime import datetime
import json
import os
import re
import string
import time
from itertools import zip_longest
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

import calorias

CABECERAS = {"User-Agent": "ProyectoUniversitario-CocinasDelMundo/2.0 (uso educativo)"}
CABECERAS_WEB = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-EC,es;q=0.9,en;q=0.8",
}
MEALDB = "https://www.themealdb.com/api/json/v1/1"  # "1" es la clave pública de prueba
PAUSA = 0.5  # segundos entre consultas, para no saturar los servidores
PAUSA_RECETAS = 2.0  # Laylita limita las consultas seguidas (error 429)

# Nombres de países en español (evita depender de pycountry/babel)
NOMBRES_ES = {
    "Afghanistan": "Afganistán", "Albania": "Albania", "Algeria": "Argelia",
    "Andorra": "Andorra", "Angola": "Angola", "Antigua and Barbuda": "Antigua y Barbuda",
    "Argentina": "Argentina", "Armenia": "Armenia", "Aruba": "Aruba",
    "Australia": "Australia", "Austria": "Austria", "Azerbaijan": "Azerbaiyán",
    "Bahamas": "Bahamas", "Bangladesh": "Bangladés", "Barbados": "Barbados",
    "Belgium": "Bélgica", "Bolivia": "Bolivia", "Botswana": "Botsuana",
    "Brazil": "Brasil", "Bulgaria": "Bulgaria", "Cambodia": "Camboya",
    "Canada": "Canadá", "Cape Verde": "Cabo Verde", "Cayman Islands": "Islas Caimán",
    "Chile": "Chile", "China": "China", "Colombia": "Colombia",
    "Costa Rica": "Costa Rica", "Croatia": "Croacia", "Cuba": "Cuba",
    "Czechia": "República Checa", "Denmark": "Dinamarca", "Dominica": "Dominica",
    "DR Congo": "República Democrática del Congo", "Ecuador": "Ecuador",
    "Egypt": "Egipto", "Estonia": "Estonia", "France": "Francia",
    "Germany": "Alemania", "Greece": "Grecia", "Hong Kong": "Hong Kong",
    "Hungary": "Hungría", "India": "India", "Indonesia": "Indonesia",
    "Iran": "Irán", "Ireland": "Irlanda", "Italy": "Italia",
    "Ivory Coast": "Costa de Marfil", "Jamaica": "Jamaica", "Japan": "Japón",
    "Kenya": "Kenia", "Kosovo": "Kosovo", "Laos": "Laos", "Lebanon": "Líbano",
    "Malaysia": "Malasia", "Mexico": "México", "Morocco": "Marruecos",
    "Netherlands": "Países Bajos", "New Zealand": "Nueva Zelanda", "Norway": "Noruega",
    "Palestine": "Palestina", "Peru": "Perú", "Philippines": "Filipinas",
    "Poland": "Polonia", "Portugal": "Portugal",
    "Republic of the Congo": "República del Congo", "Romania": "Rumania",
    "Russia": "Rusia", "Saudi Arabia": "Arabia Saudita", "Slovakia": "Eslovaquia",
    "South Korea": "Corea del Sur", "Spain": "España", "Sweden": "Suecia",
    "Switzerland": "Suiza", "Syria": "Siria", "Thailand": "Tailandia",
    "Tunisia": "Túnez", "Turkey": "Turquía", "Ukraine": "Ucrania",
    "United Kingdom": "Reino Unido", "United States": "Estados Unidos",
    "Uruguay": "Uruguay", "Venezuela": "Venezuela", "Vietnam": "Vietnam",
    "Unknown": "Sin país",
}

# Categorías de respaldo para calories.info (EN) y tabladecalorias.net (ES)
CATEGORIAS_CALORIES_INFO = [
    "/food/fruits", "/food/vegetables-legumes", "/food/potatoes-products",
    "/food/meat", "/food/beef-veal", "/food/pork", "/food/poultry",
    "/food/fish-seafood", "/food/milk-dairy-products", "/food/cheese", "/food/yogurt",
    "/food/oils-fats", "/food/baking-ingredients", "/food/cereal-products",
    "/food/pasta-noodles", "/food/rice", "/food/nuts-seeds", "/food/herbs-spices",
    "/food/sauces-dressings", "/food/spreads", "/food/sweets-candy",
    "/food/alcoholic-beverages", "/food/drinks", "/food/mushrooms",
]

CATEGORIAS_TABLADECALORIAS = [
    "/alimento/frutas", "/alimento/verduras", "/alimento/patatas-y-productos-de-patata",
    "/alimento/carne-de-res", "/alimento/carne-de-cerdo", "/alimento/pollo-y-pavo",
    "/alimento/pescados-y-mariscos", "/alimento/leche-y-productos-lacteos",
    "/alimento/queso", "/alimento/yogur", "/alimento/aceite-y-grasas",
    "/alimento/harina-granos-y-productos-de-hornear", "/alimento/arroz-y-productos-de-arroz",
    "/alimento/pasta-y-fideos", "/alimento/frutos-secos-y-semillas",
    "/alimento/salsas-y-aderezos", "/alimento/cafe-hierbas-especias-y-te",
    "/alimento/champinones-y-setas", "/alimento/pan-y-productos-de-panaderia",
    "/alimento/bebidas-alcoholicas",
]


def pais_en_espanol(pais_en: str) -> str:
    """Nombre del país en español."""
    if pais_en in NOMBRES_ES:
        return NOMBRES_ES[pais_en]
    try:
        import pycountry
        from babel import Locale
        codigo = pycountry.countries.lookup(pais_en).alpha_2
        return Locale("es").territories.get(codigo, pais_en)
    except (LookupError, ImportError):
        return pais_en


def _get_json(url, params=None, headers=None, timeout=20):
    r = requests.get(url, params=params, headers=headers or CABECERAS, timeout=timeout)
    r.raise_for_status()
    time.sleep(PAUSA)
    return r.json()


def _get_html(url, params=None, headers=None, timeout=20, pausa=PAUSA):
    r = requests.get(url, params=params, headers=headers or CABECERAS_WEB, timeout=timeout)
    if r.status_code == 429:  # el sitio pide ir más despacio: esperar y reintentar una sola vez
        espera = r.headers.get("Retry-After", "")
        time.sleep(min(int(espera), 90) if espera.isdigit() else 45)
        r = requests.get(url, params=params, headers=headers or CABECERAS_WEB, timeout=timeout)
    r.raise_for_status()
    if "charset" not in r.headers.get("Content-Type", "").lower():
        r.encoding = "utf-8"  # sin charset, requests supone ISO-8859-1 y rompe las tildes
    if pausa:
        time.sleep(pausa)
    return r


# ==============================================================================
# 1. RECETAS INTERNACIONALES (TheMealDB)
# ==============================================================================
def recetas_themealdb():
    """Descarga todas las recetas buscando por cada letra inicial (a-z)."""
    recetas = {}
    for letra in string.ascii_lowercase:
        datos = _get_json(f"{MEALDB}/search.php", {"f": letra})
        for meal in datos.get("meals") or []:
            recetas[meal["idMeal"]] = meal
        print(f"  letra {letra}: {len(recetas)} recetas acumuladas")
    return list(recetas.values())


def gentilicios_themealdb():
    """Lista oficial de TheMealDB: gentilicio (strArea) -> país (strCountry)."""
    datos = _get_json(f"{MEALDB}/list.php", {"a": "list"})
    mapa = {}
    for fila in datos.get("meals") or []:
        if fila.get("strArea") and fila.get("strCountry"):
            mapa.setdefault(fila["strArea"], fila["strCountry"])
            mapa.setdefault(fila["strCountry"], fila["strCountry"])
    return mapa


def pais_de(meal: dict, gentilicios: dict) -> str:
    """País de una receta. TheMealDB lo trae en strCountry; en recetas antiguas solo
    en strArea, a veces como gentilicio ('Mexican') y a veces como país ('Venezuela')."""
    if meal.get("_pais"):
        return meal["_pais"]
    if meal.get("strCountry"):
        return meal["strCountry"].strip()
    area = (meal.get("strArea") or "").strip()
    return gentilicios.get(area, area) or "Unknown"


def ingredientes_de(meal: dict):
    """Extrae pares (orden, nombre, medida). Soporta tanto TheMealDB como recetas scrapeadas."""
    if meal.get("_ingredientes"):
        for i, (nombre, medida) in enumerate(meal["_ingredientes"], 1):
            if nombre:
                yield i, nombre.strip(), (medida or "").strip()
        return
    for i in range(1, 21):
        nombre = (meal.get(f"strIngredient{i}") or "").strip()
        if nombre:
            yield i, nombre, (meal.get(f"strMeasure{i}") or "").strip()


# ==============================================================================
# 2. WEB SCRAPING DE RECETAS DE ECUADOR (Laylita.com + RecetasGratis.net)
# ==============================================================================
def _extraer_jsonld_receta(soup: BeautifulSoup):
    """Busca un objeto Schema.org @type=Recipe dentro de los bloques JSON-LD del HTML."""
    for script in soup.select('script[type="application/ld+json"]'):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        pila = data if isinstance(data, list) else [data]
        while pila:
            item = pila.pop(0)
            if isinstance(item, list):
                pila.extend(item)
                continue
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                pila.extend(item["@graph"])
            tipo = item.get("@type")
            tipos = tipo if isinstance(tipo, list) else [tipo]
            if any(str(t).lower() == "recipe" for t in tipos if t):
                return item
    return None


def _parsear_numero_texto(valor):
    if valor is None:
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, list) and valor:
        return _parsear_numero_texto(valor[0])
    m = re.search(r"(\d+(?:[.,]\d+)?)", str(valor))
    return float(m.group(1).replace(",", ".")) if m else None


def _parsear_calorias(valor):
    """Lee calorías con separador de miles: '1.407.5 kcal' -> 1407.5, '1.450 kcal' -> 1450."""
    if valor is None or isinstance(valor, (int, float)):
        return None if valor is None else float(valor)
    m = re.search(r"\d+(?:[.,]\d+)*", str(valor))
    if not m:
        return None
    partes = re.split(r"[.,]", m.group(0))
    # El último grupo es decimal salvo que tenga 3 cifras (entonces es separador de miles)
    if len(partes) > 1 and len(partes[-1]) != 3:
        return float("".join(partes[:-1]) + "." + partes[-1])
    return float("".join(partes))


def _extraer_imagen(img):
    if not img:
        return None
    if isinstance(img, str):
        return img
    if isinstance(img, list) and img:
        return _extraer_imagen(img[0])
    if isinstance(img, dict):
        return img.get("url") or img.get("@id")
    return None


def _extraer_pasos_jsonld(instrucciones) -> list[str]:
    pasos = []
    if not instrucciones:
        return pasos
    if isinstance(instrucciones, str):
        return dividir_pasos(instrucciones)
    if isinstance(instrucciones, list):
        for item in instrucciones:
            if isinstance(item, str):
                t = item.strip()
                if len(t) > 3:
                    pasos.append(t)
            elif isinstance(item, dict):
                if item.get("itemListElement"):
                    pasos.extend(_extraer_pasos_jsonld(item["itemListElement"]))
                elif item.get("text"):
                    t = BeautifulSoup(str(item["text"]), "html.parser").get_text(" ", strip=True)
                    if len(t) > 3:
                        pasos.append(t)
    return pasos


def _mapear_categoria_ec(cat_raw, nombre: str) -> str:
    texto = calorias.normalizar(f"{cat_raw or ''} {nombre or ''}")
    if any(k in texto for k in ("postre", "dulce", "torta", "pastel", "colada morada", "espumilla", "higo", "quimbolito", "helado", "dessert")):
        return "Dessert"
    if any(k in texto for k in ("desayuno", "bolon", "tigrillo", "breakfast", "pan de yuca", "humita")):
        return "Breakfast"
    if any(k in texto for k in ("ceviche", "cebiche", "encebollado", "encocado", "camaron", "pescado", "albacora", "corvina", "concha", "cangrejo", "viche", "biche", "cazuela de mariscos", "corviche", "seafood")):
        return "Seafood"
    if any(k in texto for k in ("pollo", "gallina", "chicken")):
        return "Chicken"
    if any(k in texto for k in ("chancho", "cerdo", "fritada", "hornado", "chuleta", "pork")):
        return "Pork"
    if any(k in texto for k in ("res", "guatita", "carne", "lomo", "costilla", "seco de carne", "beef")):
        return "Beef"
    if any(k in texto for k in ("chivo", "cabra", "goat")):
        return "Goat"
    if any(k in texto for k in ("llapingacho", "locro", "mote pillo", "menestra", "patacon", "empanada", "vegetar", "ensalada", "sopa de queso", "fanesca")):
        return "Vegetarian"
    if any(k in texto for k in ("salsa", "aji", "encurtido", "acompan")):
        return "Side"
    return "Miscellaneous"


def scrapear_calorias_receta(url: str):
    """Intenta scrapear (kcal_porcion, porciones) del JSON-LD de una receta."""
    if not url:
        return None, None
    try:
        r = _get_html(url, timeout=12, pausa=0.3)
        soup = BeautifulSoup(r.text, "html.parser")
        ld = _extraer_jsonld_receta(soup)
        if not ld:
            return None, None
        nut = ld.get("nutrition") or {}
        kcal = _parsear_calorias(nut.get("calories") if isinstance(nut, dict) else None)
        porc = _parsear_numero_texto(ld.get("recipeYield"))
        return kcal, (int(round(porc)) if porc and 1 <= porc <= 24 else None)
    except requests.RequestException:
        return None, None


def _parsear_pagina_receta_ecuador(url: str, receta_id: int):
    """Descarga y extrae una receta ecuatoriana completa desde HTML + JSON-LD."""
    try:
        r = _get_html(url, timeout=18, pausa=PAUSA_RECETAS)
    except requests.RequestException as e:
        if e.response is not None and e.response.status_code == 429:
            raise  # sitio saturado: recetas_ecuador() detiene el recorrido
        print(f"  No se pudo abrir {url}: {e}")
        return None

    soup = BeautifulSoup(r.text, "html.parser")
    ld = _extraer_jsonld_receta(soup)

    nombre = None
    imagen = None
    cat_raw = None
    ingredientes_raw = []
    pasos_es = []
    porciones = None
    kcal_porcion = None
    youtube = None

    if ld:
        nombre = (ld.get("name") or "").strip()
        imagen = _extraer_imagen(ld.get("image"))
        cat_raw = ld.get("recipeCategory")
        if isinstance(cat_raw, list):
            cat_raw = " ".join(str(x) for x in cat_raw)
        ingredientes_raw = [str(x).strip() for x in (ld.get("recipeIngredient") or []) if str(x).strip()]
        pasos_es = _extraer_pasos_jsonld(ld.get("recipeInstructions"))
        porc = _parsear_numero_texto(ld.get("recipeYield"))
        if porc and 1 <= porc <= 30:
            porciones = int(round(porc))
        nut = ld.get("nutrition") or {}
        if isinstance(nut, dict):
            kcal_porcion = _parsear_calorias(nut.get("calories"))
        video = ld.get("video")
        if isinstance(video, dict):
            youtube = video.get("contentUrl") or video.get("embedUrl")

    # Respaldo HTML con BeautifulSoup si algún campo no estaba en JSON-LD
    if not nombre and soup.find("h1"):
        nombre = soup.find("h1").get_text(" ", strip=True)
    if not imagen:
        og = soup.select_one('meta[property="og:image"]')
        if og and og.get("content"):
            imagen = og["content"]
    if not ingredientes_raw:
        nodos = soup.select(".wprm-recipe-ingredient, .ingredientes li, .recipe-ingredients li")
        ingredientes_raw = [n.get_text(" ", strip=True) for n in nodos if len(n.get_text(strip=True)) > 2]
    if not pasos_es:
        nodos = soup.select(".wprm-recipe-instruction-text, .apartado p, .recipe-instructions li")
        pasos_es = [n.get_text(" ", strip=True) for n in nodos if len(n.get_text(strip=True)) > 15]
    if kcal_porcion is None:
        nut_el = soup.select_one(".wprm-nutrition-label-text-nutrition-container-calories .wprm-nutrition-label-text-nutrition-value")
        if nut_el:
            kcal_porcion = _parsear_calorias(nut_el.get_text())
    if not youtube:
        yt = soup.select_one('iframe[src*="youtube.com"], a[href*="youtube.com/watch"]')
        if yt:
            youtube = yt.get("src") or yt.get("href")

    if not nombre or len(ingredientes_raw) < 2:
        return None

    # Separar cada línea en (ingrediente, medida)
    ingredientes = []
    for linea in ingredientes_raw:
        medida, ing = calorias.separar_medida_ingrediente(linea)
        if ing:
            ingredientes.append((ing, medida))

    if len(ingredientes) < 2:
        return None

    return {
        "idMeal": str(receta_id),
        "strMeal": nombre,
        "strArea": "Ecuador",
        "strCountry": "Ecuador",
        "_pais": "Ecuador",
        "strCategory": _mapear_categoria_ec(cat_raw, nombre),
        "strInstructions": "\n".join(pasos_es),
        "strMealThumb": imagen,
        "strYoutube": youtube,
        "strSource": r.url,
        "_ingredientes": ingredientes,
        "_pasos_es": pasos_es,
        "_porciones": porciones,
        "_kcal_porcion_scrapeada": kcal_porcion,
    }


def _enlaces_laylita_ecuador() -> list[str]:
    """Enlaces a recetas de Laylita: índice ecuatoriano -> categorías -> recetas.
    Intercala las categorías para obtener variedad (sopas, ceviches, postres...)."""
    base = "https://www.laylita.com/recetas/"
    indice = base + "recetas-ecuatorianas/"

    def enlaces_de(url):
        r = _get_html(url, timeout=18, pausa=0.6)
        soup = BeautifulSoup(r.text, "html.parser")
        contenido = soup.select_one(".entry-content") or soup
        hrefs = (urljoin(r.url, a["href"]).split("#")[0].split("?")[0].rstrip("/") + "/"
                 for a in contenido.select("a[href]"))
        return list(dict.fromkeys(h for h in hrefs if h.startswith(base)))

    def slug(url):
        return url.rstrip("/").split("/")[-1]

    try:
        categorias = [u for u in enlaces_de(indice)
                      if re.search(r"ecuatorian[oa]s", slug(u)) and u != indice]
    except requests.RequestException as e:
        print(f"  Laylita no disponible: {e}")
        return []

    por_categoria = []
    for categoria in categorias:
        try:
            # Las recetas se enlazan con fecha: /recetas/2008/02/16/encebollado-de-pescado/
            por_categoria.append([u for u in enlaces_de(categoria)
                                  if re.search(r"/recetas/\d{4}/\d{2}/\d{2}/[^/]+/$", u)])
        except requests.RequestException as e:
            print(f"  Categoría no disponible {categoria}: {e}")

    unicos = {}  # una misma receta puede estar en varias categorías
    for grupo in zip_longest(*por_categoria):
        for url in grupo:
            if url:
                unicos.setdefault(slug(url), url)
    return list(unicos.values())


def _enlaces_recetasgratis_ecuador(max_paginas=2) -> list[str]:
    enlaces = []
    vistos = set()
    for pagina in range(1, max_paginas + 1):
        url = f"https://www.recetasgratis.net/Recetas-de-Cocina-ecuatoriana-listado_receta-13_{pagina}.html"
        try:
            r = _get_html(url, timeout=18, pausa=0.6)
        except requests.RequestException as e:
            print(f"  RecetasGratis página {pagina} no disponible: {e}")
            break
        soup = BeautifulSoup(r.text, "html.parser")
        # El sitio puede redirigir a otro listado (ej. mariscos): solo aceptar cocina ecuatoriana
        titulo = soup.title.get_text() if soup.title else ""
        if "ecuator" not in titulo.lower():
            print(f"  RecetasGratis no devolvió cocina ecuatoriana ({titulo.strip()!r}): se omite")
            break
        for a in soup.select("a.titulo[href], a[href*='/receta-de-']"):
            href = urljoin(r.url, a["href"]).split("#")[0].split("?")[0]
            if "/receta-de-" in href and href not in vistos:
                vistos.add(href)
                enlaces.append(href)
    return enlaces


def recetas_ecuador(limite: int = 25) -> list[dict]:
    """Web scraping real de recetas típicas de Ecuador (Laylita.com + RecetasGratis.net)."""
    print("Scrapeando recetas de Ecuador (Laylita.com / RecetasGratis.net)...")
    enlaces = _enlaces_laylita_ecuador()
    if len(enlaces) < limite:
        enlaces.extend(u for u in _enlaces_recetasgratis_ecuador(max_paginas=2) if u not in enlaces)

    recetas = []
    nombres_vistos = set()
    next_id = 900001
    for url in enlaces:
        if len(recetas) >= limite:
            break
        try:
            receta = _parsear_pagina_receta_ecuador(url, next_id)
        except requests.RequestException:
            print("  El sitio limitó las consultas (429): se detiene aquí. Vuelve a intentarlo más tarde.")
            break
        if not receta:
            continue
        clave_nombre = calorias.normalizar(receta["strMeal"])
        if clave_nombre in nombres_vistos:
            continue
        nombres_vistos.add(clave_nombre)
        recetas.append(receta)
        next_id += 1
        kcal_txt = f"{receta['_kcal_porcion_scrapeada']:.0f} kcal scrapeadas" if receta["_kcal_porcion_scrapeada"] else "calorías por ingredientes"
        print(f"  [Ecuador {len(recetas)}/{limite}] {receta['strMeal']} ({len(receta['_ingredientes'])} ing., {kcal_txt})")
    return recetas


# ==============================================================================
# 3. WEB SCRAPING DE CALORÍAS DE INGREDIENTES (kcal/100g -> SQLite)
# ==============================================================================
def _extraer_filas_tabla_calorias(soup: BeautifulSoup, url: str, fuente: str, ahora: str) -> list[dict]:
    """Parsea tablas HTML de calories.info y tabladecalorias.net -> registros para SQLite.

    Cada fila es: alimento | 100 g | kcal | ración | kcal de la ración. Solo sirve el primer
    par (por 100 g); el último es la ración completa y NO debe guardarse como kcal/100 g."""
    registros = []
    for tabla in soup.select("table"):
        for tr in tabla.select("tr"):
            celdas = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(celdas) < 3 or len(celdas[0]) < 2:
                continue
            if not re.fullmatch(r"100\s*(?:g|ml)", celdas[1], re.I) or not re.search(r"\d\s*k?cal\b", celdas[2], re.I):
                continue
            kcal = _parsear_calorias(celdas[2])
            if kcal is None or kcal > 950:
                continue
            nombre_raw = celdas[0]
            clave = calorias.normalizar(nombre_raw)
            if not clave:
                continue
            nombre_es, grupo = calorias.inferir_grupo(nombre_raw)
            registros.append({
                "clave": clave,
                "nombre_es": nombre_es,
                "grupo": grupo,
                "kcal_100g": round(kcal, 1),
                "g_unidad": calorias.peso_unidad_aprox(nombre_raw),
                "fuente": fuente,
                "fuente_url": url,
                "actualizado": ahora,
            })
    return registros


def _descubrir_categorias(url_base: str, prefijo: str, respaldo: list[str]) -> list[str]:
    urls = []
    vistos = set()
    try:
        r = _get_html(url_base, timeout=15, pausa=0.4)
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.select(f'a[href*="{prefijo}"]'):
            href = urljoin(url_base, a["href"]).split("#")[0].split("?")[0].rstrip("/")
            if href.startswith(url_base.rstrip("/") + prefijo) and href not in vistos:
                vistos.add(href)
                urls.append(href)
    except requests.RequestException as e:
        print(f"  No se pudo listar categorías en {url_base}: {e}")

    for ruta in respaldo:
        href = urljoin(url_base, ruta).rstrip("/")
        if href not in vistos:
            vistos.add(href)
            urls.append(href)
    return urls


def scrapear_calorias_web() -> list[dict]:
    """Web scraping real de tablas de calorías (kcal/100g) desde calories.info y tabladecalorias.net."""
    ahora = datetime.now().isoformat(timespec="seconds")
    acumulado = {}

    fuentes = [
        ("calories.info", "https://www.calories.info", "/food/", CATEGORIAS_CALORIES_INFO),
        ("tabladecalorias.net", "https://www.tabladecalorias.net", "/alimento/", CATEGORIAS_TABLADECALORIAS),
    ]

    for nombre_fuente, base, prefijo, respaldo in fuentes:
        print(f"Scrapeando tabla de calorías desde {nombre_fuente}...")
        categorias = _descubrir_categorias(base, prefijo, respaldo)
        nuevos_fuente = 0
        for url in categorias:
            try:
                r = _get_html(url, timeout=15, pausa=0.35)
                soup = BeautifulSoup(r.text, "html.parser")
                filas = _extraer_filas_tabla_calorias(soup, r.url, nombre_fuente, ahora)
                for f in filas:
                    if f["clave"] not in acumulado:
                        acumulado[f["clave"]] = f
                        nuevos_fuente += 1
            except requests.RequestException:
                continue
        print(f"  {nombre_fuente}: {nuevos_fuente} ingredientes scrapeados")

    return list(acumulado.values())


def _scrapear_fatsecret(nombre: str, ahora: str):
    """Web scraping puntual en FatSecret para un ingrediente faltante."""
    try:
        url = f"https://www.fatsecret.com/calories-nutrition/search?q={quote(nombre)}"
        r = _get_html(url, timeout=12, pausa=0.4)
        soup = BeautifulSoup(r.text, "html.parser")
        for bloque in soup.select(".smallText.greyText.greyLink, .searchResult"):
            txt = bloque.get_text(" ", strip=True)
            m = re.search(r"Per\s+100\s*g\s*-\s*Calories:\s*(\d+(?:\.\d+)?)\s*kcal", txt, re.I)
            if m:
                kcal = float(m.group(1))
                if 0 <= kcal <= 950:
                    nombre_es, grupo = calorias.inferir_grupo(nombre)
                    return {
                        "clave": calorias.normalizar(nombre),
                        "nombre_es": nombre_es,
                        "grupo": grupo,
                        "kcal_100g": round(kcal, 1),
                        "g_unidad": calorias.peso_unidad_aprox(nombre),
                        "fuente": "FatSecret",
                        "fuente_url": r.url,
                        "actualizado": ahora,
                    }
    except requests.RequestException:
        pass
    return None


def _buscar_openfoodfacts(nombre: str, ahora: str):
    """Consulta pública a Open Food Facts (sin API key) como respaldo nutricional."""
    try:
        datos = _get_json(
            "https://world.openfoodfacts.org/cgi/search.pl",
            params={"search_terms": nombre, "search_simple": 1, "action": "process", "json": 1, "page_size": 3},
            headers=CABECERAS,
            timeout=12,
        )
        for prod in datos.get("products") or []:
            nut = prod.get("nutriments") or {}
            kcal = nut.get("energy-kcal_100g")
            if kcal is not None:
                kcal = float(kcal)
                if 0 <= kcal <= 950:
                    nombre_es, grupo = calorias.inferir_grupo(nombre)
                    return {
                        "clave": calorias.normalizar(nombre),
                        "nombre_es": nombre_es,
                        "grupo": grupo,
                        "kcal_100g": round(kcal, 1),
                        "g_unidad": calorias.peso_unidad_aprox(nombre),
                        "fuente": "OpenFoodFacts",
                        "fuente_url": prod.get("url") or "https://world.openfoodfacts.org/",
                        "actualizado": ahora,
                    }
    except (requests.RequestException, ValueError, TypeError):
        pass
    return None


def kcal_usda(nombre: str):
    """Opcional: busca kcal/100 g en USDA si existe la variable USDA_API_KEY."""
    clave = os.environ.get("USDA_API_KEY")
    if not clave:
        return None
    try:
        datos = _get_json(
            "https://api.nal.usda.gov/fdc/v1/foods/search",
            {"api_key": clave, "query": nombre, "pageSize": 1, "dataType": "Foundation,SR Legacy"},
        )
        for alimento in datos.get("foods", [])[:1]:
            for n in alimento.get("foodNutrients", []):
                if n.get("nutrientName") == "Energy" and n.get("unitName") == "KCAL":
                    return float(n["value"])
    except requests.RequestException as e:
        print(f"  USDA falló para {nombre}: {e}")
    return None


def scrapear_caloria_ingrediente(nombre: str):
    """Busca y scrapea kcal/100g para un ingrediente faltante (FatSecret -> OpenFoodFacts -> USDA)."""
    ahora = datetime.now().isoformat(timespec="seconds")
    limpio = calorias.limpiar_nombre_ingrediente(nombre) or nombre.strip()
    if not limpio:
        return None

    reg = _scrapear_fatsecret(limpio, ahora)
    if reg:
        reg["clave"] = calorias.normalizar(nombre)
        return reg

    reg = _buscar_openfoodfacts(limpio, ahora)
    if reg:
        reg["clave"] = calorias.normalizar(nombre)
        return reg

    kcal = kcal_usda(limpio)
    if kcal is not None:
        nombre_es, grupo = calorias.inferir_grupo(nombre)
        return {
            "clave": calorias.normalizar(nombre),
            "nombre_es": nombre_es,
            "grupo": grupo,
            "kcal_100g": round(kcal, 1),
            "g_unidad": calorias.peso_unidad_aprox(nombre),
            "fuente": "USDA",
            "fuente_url": "https://fdc.nal.usda.gov/",
            "actualizado": ahora,
        }
    return None


# ==============================================================================
# 4. WEB SCRAPING DE WIKIPEDIA EN ESPAÑOL
# ==============================================================================
def descripcion_wikipedia(pais_es: str):
    """Web scraping de Wikipedia en español: busca 'Gastronomía de <país>'
    y extrae el primer párrafo del artículo. Devuelve (texto, url) o (None, None)."""
    try:
        # 1. Intentar artículo directo primero (más rápido y preciso, ej. Gastronomía_de_Ecuador)
        directo = f"https://es.wikipedia.org/wiki/Gastronom%C3%ADa_de_{quote(pais_es.replace(' ', '_'))}"
        r = requests.get(directo, headers=CABECERAS, timeout=20)
        time.sleep(0.5)
        if r.status_code != 200:
            r = requests.get(
                "https://es.wikipedia.org/w/index.php",
                headers=CABECERAS,
                timeout=20,
                params={"search": f"Gastronomía de {pais_es}", "title": "Especial:Buscar", "go": "Ir", "ns0": 1},
            )
            time.sleep(0.8)

        soup = BeautifulSoup(r.text, "html.parser")
        if "Especial:Buscar" in r.url:
            enlace = next(
                (a for a in soup.select(".mw-search-result-heading a")
                 if re.search(r"gastronom|cocina", a.get_text(), re.I)),
                None,
            )
            if not enlace:
                return None, None
            r = requests.get("https://es.wikipedia.org" + enlace["href"], headers=CABECERAS, timeout=20)
            time.sleep(0.8)
            soup = BeautifulSoup(r.text, "html.parser")

        if r.status_code != 200:
            return None, None
        for sup in soup.select("sup"):
            sup.decompose()
        for p in soup.select("div.mw-parser-output p"):
            texto = p.get_text(" ", strip=True)
            if len(texto) > 80:
                return re.sub(r"\s+([,.;:)])", r"\1", texto), r.url
    except requests.RequestException as e:
        print(f"  No se pudo leer Wikipedia para {pais_es}: {e}")
    return None, None


# ==============================================================================
# 5. PASOS Y TRADUCCIÓN
# ==============================================================================
def dividir_pasos(instrucciones: str):
    """Convierte el texto de instrucciones en una lista de pasos numerables."""
    texto = (instrucciones or "").replace("\r", "\n")
    lineas = []
    for linea in texto.split("\n"):
        linea = re.sub(r"^\s*(step|paso)\s*\d+\s*[:.)-]?\s*", "", linea.strip(), flags=re.I)
        linea = re.sub(r"^\s*\d+\s*[.)-]\s*", "", linea)
        if len(linea) > 3 and not re.fullmatch(r"[\d\W]+", linea):
            lineas.append(linea)
    if len(lineas) <= 1 and lineas:
        oraciones = re.split(r"(?<=[.!?])\s+", lineas[0])
        lineas = [" ".join(oraciones[i:i + 2]) for i in range(0, len(oraciones), 2)]
    return lineas


def traducir(textos, destino="es", limite=4500):
    """Traduce una lista de textos del inglés en bloques (pocas consultas).
    Devuelve una lista del mismo tamaño; si algo falla, deja None."""
    from deep_translator import GoogleTranslator
    traductor = GoogleTranslator(source="en", target=destino)
    salida = [None] * len(textos)
    bloque, indices = [], []

    def enviar():
        if not bloque:
            return
        try:
            resultado = traductor.translate("\n".join(bloque)).split("\n")
            if len(resultado) == len(bloque):
                for i, t in zip(indices, resultado):
                    salida[i] = t.strip()
            else:
                for i, t in zip(indices, bloque):
                    salida[i] = traductor.translate(t)
        except Exception as e:  # noqa: BLE001
            print(f"  No se pudo traducir un bloque: {e}")
        time.sleep(PAUSA)
        bloque.clear()
        indices.clear()

    for i, t in enumerate(textos):
        t = t.replace("\n", " ")
        if sum(len(x) + 1 for x in bloque) + len(t) > limite:
            enviar()
        bloque.append(t)
        indices.append(i)
    enviar()
    return salida
