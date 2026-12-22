# Cocinas del mundo y ¿Qué cocino hoy?

Proyecto de análisis de datos con demo web. Objetivos:

1. **Analizar los ingredientes principales de la comida internacional** (incluyendo **Ecuador**) y los que distinguen a cada país.
2. **Mostrar los ingredientes y las calorías de cada receta internacional**, calculadas a partir de calorías **scrapeadas de la web y guardadas en SQLite** (sin archivos CSV estáticos).
3. **Con los ingredientes que hay en casa, proponer recetas y guiar su preparación paso a paso**, indicando sus calorías.

La demo tiene tres pestañas:

| Pestaña | Qué muestra |
|---|---|
| 🌍 Comida internacional | Ingredientes más usados en el mundo, calorías promedio por país y lo que define a cada cocina (con Ecuador destacado) |
| 📖 Recetas internacionales | Buscador por país, categoría, nombre y calorías; ficha con ingredientes, calorías y pasos |
| 🍳 ¿Qué cocino hoy? | Marcas lo que tienes, te propone recetas y te guía paso a paso, indicando qué te falta y las calorías |

## Cómo funciona

```
main.py
  │
TheMealDB (API) ────────────────────┐
Laylita / RecetasGratis (Ecuador) ──┼─> etl.py ──> cocinas.db (SQLite) ──> app.py (demo web, Streamlit)
calories.info / tabladecalorias ────┤       │                          └──> exportar_powerbi.py (CSV para Power BI)
FatSecret / OpenFoodFacts (kcal) ───┤       └─ calorias.py (lee solo desde nutricion_ingredientes en cocinas.db)
Wikipedia (HTML) ───────────────────┘
```

| Archivo | Qué hace |
|---|---|
| `scraper.py` | Descarga recetas de TheMealDB, scrapea recetas de **Ecuador** (Laylita.com / RecetasGratis.net), scrapea tablas web de calorías (`calories.info`, `tabladecalorias.net`, `FatSecret`, `OpenFoodFacts`) y extrae descripciones de Wikipedia con BeautifulSoup |
| `calorias.py` | Convierte medidas en inglés y español (`"1 cup"`, `"2 tazas"`, `"1 lb"`, `"3 dientes"`) a gramos y calcula las calorías consultando **exclusivamente** `nutricion_ingredientes` en `cocinas.db` |
| `db.py` | Crea y gestiona la base de datos SQLite (`paises`, `recetas`, `ingredientes_receta`, `pasos_receta`, `nutricion_ingredientes`, `traducciones`, `extracciones`) |
| `main.py` | **Punto de entrada.** Ejecuta el scraping una sola vez (o actualiza Ecuador y calorías si faltan) y abre la demo |
| `etl.py` | Proceso ETL completo que guarda recetas, descripciones y calorías scrapeadas en `cocinas.db` |
| `analisis.py` | Ingredientes distintivos (*lift*) de cada país y buscador de recetas |
| `app.py` | Demo web en Streamlit |
| `exportar_powerbi.py` | Exporta las tablas (incluida `nutricion_ingredientes`) a CSV para Power BI |

## Puesta en marcha

```bash
pip install -r requirements.txt
python main.py
```

| Comando | Para qué |
|---|---|
| `python main.py` | Uso normal (completa Ecuador y calorías scrapeadas si faltan y abre la demo) |
| `python etl.py --solo-ecuador-calorias` | Mantiene tus recetas actuales de TheMealDB, agrega Ecuador y recalcula todas las calorías desde la BD scrapeada |
| `python main.py --rehacer` | Borrar la base y repetir todo el scraping desde cero |
| `python main.py --ejemplo` | Probar sin internet con datos de ejemplo |
| `python main.py --puerto 8502` | Usar otro puerto si el 8501 está ocupado |

## Calorías en base de datos

- Ya no se utiliza ningún archivo `tabla_calorias.csv`.
- Todas las calorías por 100 g se obtienen por web scraping (`calories.info`, `tabladecalorias.net`, `FatSecret`, `OpenFoodFacts` y opcionalmente `USDA_API_KEY`) y se almacenan en la tabla `nutricion_ingredientes` de `cocinas.db` con su `fuente` y `fuente_url`.
- Si una receta scrapeada (por ejemplo de Ecuador) publica sus calorías en metadatos `schema.org/Recipe` (`nutrition.calories`), se guardan directamente (`origen_calorias = 'scraping_receta'`); de lo contrario se calculan desde `nutricion_ingredientes` (`origen_calorias = 'scraping_ingredientes'`).

## Power BI

```bash
python exportar_powerbi.py
```

Crea la carpeta `powerbi/` con los CSV (`paises`, `recetas`, `ingredientes_receta`, `nutricion_ingredientes`, `ingredientes_distintivos`, `extracciones`).
