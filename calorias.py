"""Cálculo de calorías usando EXCLUSIVAMENTE la tabla nutricion_ingredientes de cocinas.db.

No usa ningún archivo CSV estático: las calorías por 100 g provienen del web scraping
almacenado en SQLite. Este módulo solo convierte medidas (en inglés o español) a gramos
aproximados, agrupa familias de ingredientes para "¿Qué cocino hoy?" y cruza contra la BD.
"""
import re
import unicodedata

import db

# Gramos aproximados por unidad de medida (inglés y español)
UNIDADES = {
    # Peso / volumen métrico
    "g": 1, "gr": 1, "grs": 1, "gram": 1, "grams": 1, "gramo": 1, "gramos": 1,
    "kg": 1000, "kilo": 1000, "kilos": 1000, "kilogramo": 1000, "kilogramos": 1000,
    "mg": 0.001,
    "ml": 1, "mililitro": 1, "mililitros": 1,
    "l": 1000, "lt": 1000, "lts": 1000, "litre": 1000, "liter": 1000, "litres": 1000,
    "litro": 1000, "litros": 1000, "cl": 10, "dl": 100,
    # Peso / volumen imperial y culinario (inglés)
    "oz": 28.35, "ounce": 28.35, "ounces": 28.35, "onza": 28.35, "onzas": 28.35,
    "lb": 453.6, "lbs": 453.6, "pound": 453.6, "pounds": 453.6, "libra": 453.6, "libras": 453.6,
    "cup": 240, "cups": 240, "taza": 240, "tazas": 240,
    "tbsp": 15, "tbs": 15, "tblsp": 15, "tbls": 15, "tablespoon": 15, "tablespoons": 15,
    "cda": 15, "cdas": 15, "cucharada": 15, "cucharadas": 15,
    "tsp": 5, "teaspoon": 5, "teaspoons": 5,
    "cdta": 5, "cdtas": 5, "cucharadita": 5, "cucharaditas": 5,
    "pinch": 0.5, "dash": 0.5, "pizca": 0.5, "pizcas": 0.5,
    "sprig": 2, "sprigs": 2, "rama": 2, "ramas": 2, "ramita": 2, "ramitas": 2,
    "slice": 30, "slices": 30, "rebanada": 30, "rebanadas": 30, "rodaja": 25, "rodajas": 25,
    "can": 400, "cans": 400, "tin": 400, "tins": 400, "lata": 400, "latas": 400,
    "handful": 30, "punado": 30, "punados": 30,
    "bunch": 50, "manojo": 50, "manojos": 50, "atado": 50, "atados": 50,
    "stick": 113, "knob": 15, "chorro": 15, "chorrito": 8,
    "packet": 250, "package": 250, "pack": 250, "paquete": 250, "paquetes": 250,
    "fillet": 150, "fillets": 150, "filete": 150, "filetes": 150,
    "leaf": 0.5, "leaves": 0.5, "hoja": 0.5, "hojas": 0.5,
    "pod": 0.3, "pods": 0.3,
    "clove": 5, "cloves": 5, "diente": 5, "dientes": 5,
    "tallo": 25, "tallos": 25, "trozo": 50, "trozos": 50, "pedazo": 50, "pedazos": 50,
}

TAMANOS = {
    "large": 1.3, "big": 1.3, "grande": 1.3, "grandes": 1.3,
    "medium": 1.0, "mediano": 1.0, "mediana": 1.0, "medianos": 1.0, "medianas": 1.0,
    "small": 0.7, "pequeno": 0.7, "pequena": 0.7, "pequenos": 0.7, "pequenas": 0.7,
    "chico": 0.7, "chica": 0.7,
}

SIN_CANTIDAD = (
    "to taste", "to serve", "garnish", "sprinkling", "sprinkle", "drizzle", "as required",
    "al gusto", "a gusto", "para servir", "para decorar", "opcional", "cantidad necesaria", "c/n",
)

FRACCIONES = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3, "⅛": 0.125}

# Ingredientes básicos de cocina (para "¿Qué cocino hoy?")
BASICOS = {"sal", "pimienta", "agua", "aceite"}

# Peso aproximado por unidad contable (cuando la receta solo dice "2 cebollas" o "1 huevo")
PESO_POR_UNIDAD = {
    "huevo": 50, "egg": 50, "cebolla": 110, "onion": 110, "ajo": 5, "garlic": 5,
    "tomate": 120, "tomato": 120, "papa": 170, "patata": 170, "potato": 170,
    "camote": 130, "sweet potato": 130, "zanahoria": 60, "carrot": 60,
    "pimiento": 120, "bell pepper": 120, "aji": 15, "chilli": 15, "chile": 15,
    "limon": 60, "lemon": 60, "lima": 45, "lime": 45, "naranja": 130, "orange": 130,
    "manzana": 180, "apple": 180, "platano": 180, "plantain": 180, "banana": 120,
    "verde": 180, "maduro": 180, "aguacate": 150, "avocado": 150, "pepino": 300,
    "cucumber": 300, "berenjena": 250, "eggplant": 250, "aubergine": 250,
    "calabacin": 200, "zucchini": 200, "courgette": 200, "apio": 40, "celery": 40,
    "puerro": 90, "leek": 90, "choclo": 150, "mazorca": 150, "yuca": 300, "cassava": 300,
    "pechuga": 170, "chicken breast": 170, "muslo": 110, "chicken thigh": 110,
    "camaron": 15, "shrimp": 15, "prawn": 15, "salchicha": 60, "sausage": 60,
    "chorizo": 80, "tortilla": 45, "pan": 30, "bread": 30, "champinon": 15, "mushroom": 15,
    "fresa": 12, "strawberry": 12, "aceituna": 4, "olive": 4, "laurel": 0.5, "bay leaf": 0.5,
}

PESO_POR_UNIDAD.update({
    "spring onion": 15, "green onion": 15, "scallion": 15, "shallot": 30, "challot": 30, "chalote": 30,
    "egg yolk": 18, "yema": 18, "egg white": 33, "clara": 33, "egg plant": 250,
    "cherry tomato": 15, "canela": 3, "cinnamon": 3, "cloves": 0.1, "clavo de olor": 0.1,
    "garlic clove": 5, "clove garlic": 5, "cardamom": 0.2, "peppercorn": 0.05, "allspice": 0.1, "star anise": 1,
    "vanilla pod": 3, "lemongrass": 15, "saffron": 0.1, "guineo": 120, "banano": 120, "higo": 50, "fig": 50,
    "naranjilla": 80, "rabano": 15, "radish": 15, "papaya": 1000, "pina": 900, "pineapple": 900, "mango": 200,
    "tomate de arbol": 80, "platano verde": 180, "clam": 10, "almeja": 10, "mussel": 10, "mejillon": 10,
    "chicken wing": 90, "chicken leg": 250, "chicken drumstick": 110, "pollo entero": 1500, "whole chicken": 1500,
    "lamb chop": 100, "lamb loin chop": 100, "pork chop": 180, "bacon": 25, "tocino": 25,
    "almond": 1.2, "almendra": 1.2, "cashew": 1.5, "hazelnut": 1.5, "walnut": 4, "nuez": 4, "pecan": 3, "peanut": 1,
    "prune": 9, "date": 8, "dried apricot": 8, "biscuit": 12, "oreo": 11, "falafel": 17, "taco shell": 13,
    "rice paper": 10, "vine leave": 4, "phyllo": 15, "filo": 15, "lasagne sheet": 18, "wonton": 8,
    "green bean": 6, "stock cube": 10, "sun-dried tomato": 4, "sun dried tomato": 4, "brussels sprout": 19, "anchovy": 4,
})

# Densidad (g/ml) para tazas y cucharadas de ingredientes que pesan menos que el agua.
# Sin esto, "1 taza de harina" contaría como 240 g en vez de unos 125 g.
DENSIDADES = [
    (r"\b(bread ?crumbs?|pan rallado)\b", 0.45),
    (r"\b(powdered sugar|icing sugar|azucar glass?)\b", 0.5),
    (r"\b(sugar|azucar|panela)\b", 0.85),
    (r"\b(flour|harina|cornstarch|cornflour|starch|maicena|cocoa|cacao)\b", 0.53),
    (r"\b(oats?|avena|coconut flakes|desiccated coconut|shredded coconut)\b", 0.38),
    (r"\b(rice|arroz|lentils?|lentejas?|beans?|frejol|porotos?)\b", 0.8),
    (r"\b(almonds?|walnuts?|pecans?|cashews?|hazelnuts?|pistachios?|peanuts?|nuts?|nuez|nueces|mani|almendras?)\b(?! (?:butter|oil|milk))", 0.55),
    (r"\b(cheese|queso|parmesan|mozzarella|cheddar|quesillo)\b", 0.47),
    (r"\b(parsley|perejil|coriander|cilantro|basil|albahaca|mint|menta|dill|spinach|espinaca|lettuce|lechuga|kale|chives)\b", 0.15),
    (r"\b(oregano|thyme|tomillo|cumin|comino|paprika|pimenton|cinnamon|canela|achiote|turmeric|curry powder|"
     r"chill?i powder|cayenne|nutmeg|ginger|pepper|pimienta|garlic powder|onion powder)\b", 0.5),
    (r"\b(onions?|cebollas?|carrots?|zanahorias?|celery|apio|pimientos?|peas|arvejas|alverjas|choclo|corn|cabbage|col)\b", 0.6),
    (r"\b(oil|aceite|butter|mantequilla|manteca|lard)\b", 0.92),
]
ESPECIAS = re.compile(
    r"\b(oregano|thyme|tomillo|cumin|comino|paprika|pimenton|achiote|turmeric|curry powder|chill?i powder|cayenne|"
    r"nutmeg|black pepper|pimienta|garlic powder|onion powder|allspice|masala|saffron|sumac|five spice|flakes)\b|^pepper$"
)
UNIDADES_VOLUMEN = {
    "cup", "cups", "taza", "tazas", "tbsp", "tbs", "tblsp", "tbls", "tablespoon", "tablespoons", "cda", "cdas",
    "cucharada", "cucharadas", "tsp", "teaspoon", "teaspoons", "cdta", "cdtas", "cucharadita", "cucharaditas",
}

# Casos en que una palabra del nombre lleva a otro alimento: (patrón, claves de la BD por preferencia).
# Se consultan antes que nada. No contienen calorías: solo indican qué fila scrapeada corresponde.
ALIAS_BD = [
    (r"\b(stock|broth) (cube|powder|pot)s?\b|\bbouillon\b", ["broth", "caldo"]),
    (r"\b(brown|muscovado|demerara|palm|jaggery) (soft )?sugar\b", ["brown sugar", "azucar morena"]),
    (r"\bsugar\b(?! (snap|apple))", ["azucar"]),
    (r"^(full fat |natural |plain |whole )?yogh?urt$", ["yogurt natural"]),
    (r"\b(oxtail|chuck roast)\b", ["beef"]),
    (r"\b(monkfish|barramundi|pilchards?)\b", ["white fish"]),
    (r"\bchochos?\b", ["white beans"]),
    (r"\b(corn ?meal|maize meal|grits|polenta)\b", ["corn flour", "harina de maiz"]),
    (r"\b(chicken|pollo|gallina) (stock|broth|caldo)\b|\bcaldo de (pollo|gallina)\b", ["vegetable stock", "caldo de verduras"]),
    (r"\b(beef|lamb|veal) (stock|broth)\b|\bcaldo de (carne|res)\b", ["beef stock", "caldo de carne"]),
    (r"\bfish (stock|broth)\b|\b(caldo|fondo) de (pescado|mariscos?|camaron)\b", ["caldo de pescado"]),
    (r"\b(stock|broth|caldo|consome)\b", ["vegetable stock", "caldo de verduras"]),
    (r"\bbalsamic\b", ["balsamic vinegar"]),
    (r"\b(vinegar|vinagre)\b", ["red wine vinegar", "apple cider vinegar"]),
    (r"\b(rose|blossom|flower) ?water\b", ["water", "agua"]),
    (r"\b(butter|cannellini|haricot|white|great northern) beans?\b", ["white beans"]),
    (r"\b(broad|fava) beans?\b|\bhabas?\b", ["fava beans", "haba"]),
    (r"\bborlotti|pinto beans?\b", ["pinto beans"]),
    (r"\begg ?plants?\b|\baubergine\b", ["berenjena"]),
    (r"\b(salt|salted) cod\b|\bcod ?fish\b", ["cod"]),
    (r"\b(avocado|aguacate|palta)s?\b(?!.*\b(oil|aceite)\b)", ["palta"]),
    (r"\b(goat|chivo)( meat)?$|\bcarne de (chivo|cabra)\b", ["lamb"]),
    (r"\bcoconut cream\b|\bcrema de coco\b", ["coconut milk", "leche de coco"]),
    (r"\bdesiccated coconut\b", ["shredded coconut", "coco rallado"]),
    (r"\b(sweetened )?condensed milk\b|\bleche condensada\b", ["condensed milk sweetened"]),
    (r"\b(bicarbonate|bicarbonato|baking soda)\b", ["baking soda"]),
    (r"\bdried apricots?\b", ["dried fruit mix"]),
    (r"\b(scallions?|spring onions?|cebollines?|cebollitas? blancas?|cebolla blanca)\b", ["green onion"]),
    (r"\bchall?ots?\b", ["shallot"]),
    (r"\bsesame seeds?\b(?!.*\b(oil|bun))", ["sesame seeds"]),
    (r"\bsesame (seed )?oil\b", ["sesame oil"]),
    (r"\bblack olives?\b", ["olive black"]), (r"\bgreen olives?\b", ["olive green"]),
    (r"\bolives?\b(?! oil)", ["aceitunas"]),
    (r"\b(prawns?|shrimps?|camaron(es)?|langostinos?|gambas?)\b", ["shrimp", "camaron"]),
    (r"\b(golden syrup|treacle)\b", ["molasses"]),
    (r"\b(pistachios?)\b", ["pistachios"]), (r"\bhazll?en?uts?\b", ["hazelnut"]),
    (r"\bpassata\b", ["tomato puree"]), (r"\bketchup\b", ["ketchup", "tomato sauce"]),
    (r"\bsultanas?\b", ["raisin"]),
    (r"^(ground |freshly ground )?(pepper|pimienta)$", ["black pepper"]),
    (r"\b(pepper|pimiento|chill?i|chile|aji) flakes\b|\bpul biber\b", ["cayenne pepper", "chili pepper"]),
    (r"\b(dried|ground|powder|cayenne|molido|en polvo|seco)\b.*\b(chill?i(es|s)?|aji(es)?|chiles?)\b|\bchill?i powder\b",
     ["chili powder", "cayenne pepper"]),
    (r"\b(ajo|garlic)\b.*\b(powder|en polvo)\b", ["garlic powder"]),
    (r"\bpimientos?\b|\b(red|green|yellow|bell|sweet) peppers?\b", ["bell pepper", "pimiento"]),
    (r"\bchill?i(es|s)? (sauce|paste|oil|bean)\b", []),
    (r"\b(chill?i(es|s)?|chiles?|aji(es)?|scotch bonnet|habaneros?|jalapenos?)\b(?!.*\bcarne\b)", ["jalapeno"]),
    (r"\b(platanos?|guineos?) maduros? fritos?\b", ["platano frito"]),
    (r"\b(chifles?|chips de platano)\b", ["plantain chips"]), (r"\b(patacon(es)?|tostones)\b", ["plantain fried"]),
    (r"\b(platanos? (verdes?|maduros?|machos?)|plantains?)\b", ["plantain", "platano macho"]),
    (r"\b(guineos?|bananos?|bananas?)\b", ["banana"]),
    (r"\b(panela|piloncillo|raspadura)\b(?!.*\bqueso\b)", ["brown sugar", "azucar morena"]),
    (r"\b(maiz tostado|cancha)\b", ["corn"]), (r"\b(canguil|palomitas|popcorn)\b", ["popcorn", "palomitas"]),
    (r"\b(choclos?|elotes?|mote|granos de maiz|sweet ?corn)\b", ["maiz dulce", "sweetcorn"]),
    (r"\b(arvejas?|alverjas?|guisantes?|chicharos?) secas?\b", ["black eyed peas"]),
    (r"\b(arvejas?|alverjas?|guisantes?)\b", ["peas"]),
    (r"\b(quesillo|queso fresco)\b", ["mozzarella"]),
    (r"\bnaranjillas?\b", ["orange", "naranja"]),
    (r"\bjugo de .*\blimon(es)?\b", ["lemon juice", "lemon"]),
]
# Si estas palabras están en la fila de la BD pero no en el ingrediente, es otro alimento
DERIVADOS = re.compile(
    r"\b(oil|aceite|vinegar|vinagre|sauce|salsa|soup|sopa|juice|jugo|zumo|cake|pie|torta|tarta|pastel|chips|"
    r"cream|crema|helado|yogurt|yogur|sushi|toast|bread|cereal|salad|ensalada|cookies?|pizza|puff|soda|dog)\b"
)

# Reglas de familia/grupo culinario (inglés y español -> (nombre_es, grupo))
# Solo normalización lingüística; NO contiene calorías.
FAMILIAS = [
    # Primero los compuestos, para que no los capture una palabra suelta (caldo de pollo no es pollo)
    (r"\b(stock|broth|caldo|consome|bouillon)\b", "caldo", "caldo"),
    (r"\b(vinegar|vinagre)\b", "vinagre", "vinagre"),
    (r"\b(egg ?plant|aubergine|berenjena)\b", "berenjena", "berenjena"),
    (r"\b(butter bean|broad bean|bean sprout|green bean)\b", "fréjol / frijoles", "frijoles"),
    (r"\b(salt cod|salted cod|codfish)\b", "bacalao", "pescado"),
    (r"\b(fish sauce|salsa de pescado)\b", "salsa de pescado", "salsa de pescado"),
    (r"\b(peanut butter|mantequilla de mani|pasta de mani)\b", "pasta de maní", "maní"),
    (r"\b(coconut cream|crema de coco)\b", "leche de coco", "leche de coco"),
    (r"\b(pimiento|bell pepper|red pepper|green pepper|yellow pepper)\b(?! flakes?)", "pimiento", "pimiento"),
    (r"\b(olive oil|aceite de oliva)\b", "aceite de oliva", "aceite"),
    (r"\b(vegetable oil|sunflower oil|canola oil|aceite vegetal|aceite de girasol|aceite de achiote|achiote en aceite)\b", "aceite vegetal", "aceite"),
    (r"\b(sesame oil|aceite de ajonjoli|aceite de sesamo)\b", "aceite de ajonjolí", "aceite"),
    (r"\b(oil|aceite)\b", "aceite", "aceite"),
    (r"\b(lard|manteca)\b", "manteca", "manteca"),
    (r"\b(butter|mantequilla|ghee)\b", "mantequilla", "mantequilla"),
    (r"\b(sea salt|kosher salt|sal marina|sal gruesa|salt|sal)\b", "sal", "sal"),
    (r"\b(water|agua)\b", "agua", "agua"),
    (r"\b(black pepper|white pepper|pimienta negra|pimienta blanca|peppercorns?|pimienta)\b", "pimienta", "pimienta"),
    (r"\b(chicken breast|pechuga de pollo)\b", "pechuga de pollo", "pollo"),
    (r"\b(chicken thigh|muslo de pollo)\b", "muslo de pollo", "pollo"),
    (r"\b(chicken|pollo|gallina)\b", "pollo", "pollo"),
    (r"\b(turkey|pavo)\b", "pavo", "pavo"),
    (r"\b(duck|pato)\b", "pato", "pato"),
    (r"\b(minced beef|ground beef|carne molida)\b", "carne molida de res", "res"),
    (r"\b(beef|steak|carne de res|res|ternera|lomo de res|costilla de res|guatita|mondongo)\b", "carne de res", "res"),
    (r"\b(bacon|tocino|panceta)\b", "tocino", "cerdo"),
    (r"\b(ham|jamon)\b", "jamón", "cerdo"),
    (r"\b(chorizo|longaniza)\b", "chorizo", "cerdo"),
    (r"\b(sausage|salchicha)\b", "salchichas", "cerdo"),
    (r"\b(pork|cerdo|chancho|fritada|hornado)\b", "cerdo", "cerdo"),
    (r"\b(lamb|cordero|borrego)\b", "cordero", "cordero"),
    (r"\b(goat|chivo|cabra)\b", "cabra", "cabra"),
    (r"\b(shrimp|prawn|camaron|camarones|langostino)\b", "camarones", "mariscos"),
    (r"\b(squid|calamar|pulpo|concha|almeja|mejillon|mussel|clam|octopus|seafood|mariscos)\b", "mariscos", "mariscos"),
    (r"\b(salmon)\b", "salmón", "pescado"),
    (r"\b(tuna|atun|albacora)\b", "atún / albacora", "pescado"),
    (r"\b(cod|bacalao|corvina|dorado|tilapia|picudo|fish|pescado)\b", "pescado", "pescado"),
    (r"\b(eggs?|huevos?|yema|clara)\b", "huevo", "huevo"),
    (r"\b(condensed milk|leche condensada)\b", "leche condensada", "leche"),
    (r"\b(coconut milk|leche de coco)\b", "leche de coco", "leche de coco"),
    (r"\b(milk|leche)\b", "leche", "leche"),
    (r"\b(cream cheese|queso crema)\b", "queso crema", "queso"),
    (r"\b(parmesan|parmigiano|queso parmesano)\b", "queso parmesano", "queso"),
    (r"\b(mozzarella)\b", "mozzarella", "queso"),
    (r"\b(cheddar)\b", "queso cheddar", "queso"),
    (r"\b(queso fresco|quesillo|cheese|queso)\b", "queso", "queso"),
    (r"\b(sour cream|crema agria|cream|crema de leche|nata)\b", "crema de leche", "crema"),
    (r"\b(yogurt|yoghurt|yogur)\b", "yogur", "yogur"),
    (r"\b(plantain|platano verde|platano maduro)\b|^(verde|maduro)s?$", "plátano verde", "plátano verde"),
    (r"\b(banana|banano|guineo)\b", "plátano", "plátano"),
    (r"\b(yuca|yucca|cassava|mandioca)\b", "yuca", "yuca"),
    (r"\b(sweet potato|camote|batata)\b", "camote", "camote"),
    (r"\b(potato|potatoes|papa|papas|patata|patatas)\b", "papa", "papa"),
    (r"\b(rice|arroz)\b", "arroz", "arroz"),
    (r"\b(quinoa|quinua)\b", "quinua", "quinua"),
    (r"\b(oats?|avena)\b", "avena", "avena"),
    (r"\b(noodles?|fideos?|tallarin|spaghetti|espaguetis|pasta|penne|macaroni|lasagne)\b", "pasta", "pasta"),
    (r"\b(cornstarch|cornflour|maicena|almidon de yuca)\b", "almidón / maicena", "harina"),
    (r"\b(flour|harina)\b", "harina", "harina"),
    (r"\b(breadcrumbs?|pan rallado|bread|pan)\b", "pan", "pan"),
    (r"\b(tortilla)\b", "tortillas", "tortillas"),
    (r"\b(brown sugar|azucar morena|panela|raspadura)\b", "azúcar morena / panela", "azúcar"),
    (r"\b(sugar|azucar)\b", "azúcar", "azúcar"),
    (r"\b(honey|miel)\b", "miel", "miel"),
    (r"\b(spring onion|green onion|scallion|cebolla blanca|cebollin|cebolla larga)\b", "cebolla blanca / cebollín", "cebollín"),
    (r"\b(red onion|cebolla roja|cebolla morada|cebolla colorada|cebolla paitena)\b", "cebolla colorada", "cebolla"),
    (r"\b(onion|shallot|cebolla|chalote)\b", "cebolla", "cebolla"),
    (r"\b(garlic|ajo)\b", "ajo", "ajo"),
    (r"\b(ginger|jengibre)\b", "jengibre", "jengibre"),
    (r"\b(tomato paste|tomato puree|pasta de tomate|pure de tomate|salsa de tomate)\b", "pasta de tomate", "tomate"),
    (r"\b(tomato|tomatoes|tomate|tomates)\b", "tomate", "tomate"),
    (r"\b(carrot|carrots|zanahoria)\b", "zanahoria", "zanahoria"),
    (r"\b(celery|apio)\b", "apio", "apio"),
    (r"\b(bell pepper|red pepper|green pepper|yellow pepper|pimiento)\b", "pimiento", "pimiento"),
    (r"\b(chilli|chili|chile|aji|jalapeno|habanero|cayenne)\b", "ají", "ají"),
    (r"\b(achiote|annatto)\b", "achiote", "achiote"),
    (r"\b(paprika|pimenton)\b", "pimentón", "pimentón"),
    (r"\b(cumin|comino)\b", "comino", "comino"),
    (r"\b(coriander|cilantro|culantro|hierbita)\b", "cilantro", "cilantro"),
    (r"\b(parsley|perejil)\b", "perejil", "perejil"),
    (r"\b(basil|albahaca)\b", "albahaca", "albahaca"),
    (r"\b(oregano)\b", "orégano", "orégano"),
    (r"\b(thyme|tomillo)\b", "tomillo", "tomillo"),
    (r"\b(rosemary|romero)\b", "romero", "romero"),
    (r"\b(bay leaf|bay leaves|laurel)\b", "laurel", "laurel"),
    (r"\b(cinnamon|canela)\b", "canela", "canela"),
    (r"\b(clove|clavo de olor)\b", "clavo de olor", "clavo de olor"),
    (r"\b(turmeric|curcuma)\b", "cúrcuma", "cúrcuma"),
    (r"\b(curry)\b", "curry", "curry"),
    (r"\b(peanut|peanuts|mani|cacahuate|pasta de mani|mantequilla de mani)\b", "maní", "maní"),
    (r"\b(almond|almendra)\b", "almendras", "almendras"),
    (r"\b(walnut|nuez|nueces)\b", "nueces", "nueces"),
    (r"\b(avocado|aguacate)\b", "aguacate", "aguacate"),
    (r"\b(lime|lima|limon sutil)\b", "limón / lima", "limón"),
    (r"\b(lemon|limon)\b", "limón", "limón"),
    (r"\b(orange|naranja|naranjilla)\b", "naranja", "naranja"),
    (r"\b(apple|manzana)\b", "manzana", "manzana"),
    (r"\b(pineapple|pina)\b", "piña", "piña"),
    (r"\b(mango)\b", "mango", "mango"),
    (r"\b(mora|blackberry|fresa|strawberry|frutilla|mortino)\b", "frutos rojos", "frutos rojos"),
    (r"\b(corn|sweetcorn|choclo|mote|maiz|canguil)\b", "maíz / choclo", "maíz"),
    (r"\b(lentil|lenteja)\b", "lentejas", "lentejas"),
    (r"\b(chickpea|garbanzo)\b", "garbanzos", "garbanzos"),
    (r"\b(pea|peas|arveja|alverja|guisante)\b", "arvejas", "arvejas"),
    (r"\b(bean|beans|frejol|frijol|poroto|chocho|haba)\b", "fréjol / frijoles", "frijoles"),
    (r"\b(spinach|espinaca)\b", "espinaca", "espinaca"),
    (r"\b(cabbage|col|repollo)\b", "col", "col"),
    (r"\b(lettuce|lechuga)\b", "lechuga", "lechuga"),
    (r"\b(broccoli|brocoli)\b", "brócoli", "brócoli"),
    (r"\b(cauliflower|coliflor)\b", "coliflor", "coliflor"),
    (r"\b(mushroom|champinon|hongo)\b", "champiñones", "champiñones"),
    (r"\b(cucumber|pepino)\b", "pepino", "pepino"),
    (r"\b(zucchini|courgette|calabacin)\b", "calabacín", "calabacín"),
    (r"\b(eggplant|aubergine|berenjena)\b", "berenjena", "berenjena"),
    (r"\b(pumpkin|squash|zapallo|sambo)\b", "zapallo", "zapallo"),
    (r"\b(soy sauce|salsa de soya|salsa de soja)\b", "salsa de soya", "salsa de soya"),
    (r"\b(vinegar|vinagre)\b", "vinagre", "vinagre"),
    (r"\b(mayonnaise|mayonesa)\b", "mayonesa", "mayonesa"),
    (r"\b(mustard|mostaza)\b", "mostaza", "mostaza"),
    (r"\b(stock|broth|caldo|consome)\b", "caldo", "caldo"),
    (r"\b(wine|vino)\b", "vino", "vino"),
    (r"\b(beer|cerveza)\b", "cerveza", "cerveza"),
    (r"\b(chocolate|cocoa|cacao)\b", "chocolate / cacao", "chocolate"),
    (r"\b(vanilla|vainilla)\b", "vainilla", "vainilla"),
    (r"\b(baking powder|polvo de hornear)\b", "polvo de hornear", "polvo de hornear"),
    (r"\b(yeast|levadura)\b", "levadura", "levadura"),
]

# Puente bilingüe para buscar en la tabla scrapeada (EN <-> ES)
SINONIMOS_BUSQUEDA = {
    "yuca": ["cassava", "yucca", "manioc", "mandioca"],
    "albacora": ["tuna", "atun", "albacore"],
    "corvina": ["sea bass", "white fish", "pescado blanco", "fish"],
    "platano verde": ["plantain", "green plantain", "platano"],
    "platano maduro": ["plantain", "sweet plantain", "platano"],
    "verde": ["plantain", "platano"],
    "maduro": ["plantain", "platano"],
    "choclo": ["corn", "sweet corn", "maiz"],
    "mote": ["hominy", "corn", "maiz"],
    "canguil": ["popcorn", "corn", "palomitas"],
    "chancho": ["pork", "cerdo"],
    "fritada": ["pork", "cerdo"],
    "hornado": ["pork", "cerdo"],
    "guatita": ["beef tripe", "tripe", "callos", "res"],
    "mondongo": ["beef tripe", "tripe", "callos"],
    "queso fresco": ["fresh cheese", "feta cheese", "queso blanco", "cheese"],
    "quesillo": ["fresh cheese", "mozzarella", "queso blanco"],
    "mani": ["peanuts", "peanut", "cacahuete", "cacahuate"],
    "pasta de mani": ["peanut butter", "mantequilla de mani", "peanuts"],
    "cebolla paitena": ["red onion", "cebolla roja", "onion"],
    "cebolla colorada": ["red onion", "cebolla roja", "onion"],
    "cebolla blanca": ["spring onion", "green onion", "scallion", "cebolla"],
    "hierbita": ["coriander", "cilantro"],
    "culantro": ["coriander", "cilantro"],
    "papa chola": ["potato", "potatoes", "patata", "papa"],
    "papa chaucha": ["potato", "potatoes", "patata", "papa"],
    "papa": ["potato", "potatoes", "patata"],
    "papas": ["potato", "potatoes", "patata"],
    "camote": ["sweet potato", "batata"],
    "camaron": ["shrimp", "prawns", "gambas"],
    "camarones": ["shrimp", "prawns", "gambas"],
    "frejol": ["beans", "kidney beans", "frijoles", "alubias"],
    "frijol": ["beans", "kidney beans", "frijoles", "alubias"],
    "arveja": ["peas", "green peas", "guisantes"],
    "arvejas": ["peas", "green peas", "guisantes"],
    "alverja": ["peas", "green peas", "guisantes"],
    "achiote": ["annatto", "paprika", "vegetable oil"],
    "aceite de achiote": ["vegetable oil", "oil", "aceite vegetal"],
    "panela": ["brown sugar", "azucar moreno", "sugar"],
    "naranjilla": ["orange", "passion fruit", "naranja"],
    "aguacate": ["avocado"],
    "pollo": ["chicken", "chicken breast"],
    "gallina": ["chicken", "pollo"],
    "res": ["beef", "carne de res"],
    "cerdo": ["pork", "carne de cerdo"],
    "pescado": ["fish", "white fish"],
    "arroz": ["rice", "white rice"],
    "huevo": ["egg", "eggs"],
    "huevos": ["egg", "eggs"],
    "leche": ["milk", "whole milk"],
    "mantequilla": ["butter"],
    "harina": ["flour", "wheat flour"],
    "azucar": ["sugar", "white sugar"],
    "sal": ["salt"],
    "agua": ["water"],
    "pimienta": ["black pepper", "pepper"],
    "ajo": ["garlic"],
    "tomate": ["tomato", "tomatoes"],
    "limon": ["lemon", "lime"],
    "naranja": ["orange"],
    "cilantro": ["coriander", "cilantro"],
    "perejil": ["parsley"],
    "comino": ["cumin"],
    "oregano": ["oregano"],
    "canela": ["cinnamon"],
    "pimiento": ["bell pepper", "red pepper", "green pepper"],
    "zanahoria": ["carrot", "carrots"],
    "aji": ["chili pepper", "chili", "chilli"],
    "aceite": ["vegetable oil", "olive oil", "oil"],
    "manteca": ["lard", "pork fat"],
    "plain flour": ["wheat flour", "all purpose flour", "flour", "harina"],
    "caster sugar": ["white sugar", "sugar", "azucar"],
    "icing sugar": ["powdered sugar", "sugar", "azucar"],
    "double cream": ["heavy cream", "cream", "nata"],
    "single cream": ["light cream", "cream", "nata"],
    "spring onions": ["green onion", "scallion", "onion"],
    "minced beef": ["ground beef", "beef"],
    "prawns": ["shrimp", "prawns", "gambas"],
    "courgettes": ["zucchini", "calabacin"],
    "aubergine": ["eggplant", "berenjena"],
    "coriander": ["cilantro", "coriander"],
    "stock": ["broth", "chicken broth", "caldo"],
}

ADJETIVOS_LIMPIEZA = re.compile(
    r"\b(fresh|chopped|finely|roughly|diced|minced|sliced|grated|peeled|crushed|ground|"
    r"cooked|raw|boiled|fried|dried|frozen|canned|tinned|boneless|skinless|unsalted|"
    r"salted|large|medium|small|whole|warm|cold|hot|boiling|extra virgin|virgin|pure|"
    r"fresco|fresca|frescos|frescas|picado|picada|picados|picadas|finamente|rallado|"
    r"rallada|pelado|pelada|peladas|molido|molida|cocido|cocida|cocinado|cocinada|"
    r"crudo|cruda|cortado|cortada|en cubos|en rodajas|en tiras|machacado|machacados|"
    r"grande|grandes|mediano|mediana|pequeno|pequena|entero|entera|tibio|tibia|frio|"
    r"fria|caliente|al gusto|para servir|para decorar|opcional|sin piel|sin hueso|"
    r"desmenuzado|desmenuzada|desgranado|desvenados|limpios)\b",
    re.I,
)


def sin_tildes(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    t = sin_tildes(texto).lower()
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"[^a-z0-9\s/.-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def limpiar_nombre_ingrediente(texto: str) -> str:
    t = normalizar(texto)
    t = re.split(r"[,;]", t)[0]
    t = ADJETIVOS_LIMPIEZA.sub(" ", t)
    t = re.sub(r"\b(de|del|la|el|los|las|un|una|of|the|a|an|for|to|with|in|or|o|y|and)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _con_singulares(n: str) -> str:
    """Añade al texto sus versiones en singular: 'tomates' -> 'tomates | tomate | tomat'."""
    sin_s = re.sub(r"\b([a-z]{3,})s\b", r"\1", n)
    sin_es = re.sub(r"\b([a-z]{3,})es\b", r"\1", n)
    return " | ".join(dict.fromkeys((n, sin_s, sin_es)))


def inferir_grupo(nombre: str) -> tuple[str, str]:
    """Devuelve (nombre_es_sugerido, grupo_familia) sin usar calorías fijas."""
    n = _con_singulares(normalizar(nombre))
    for patron, nombre_es, grupo in FAMILIAS:
        if re.search(patron, n):
            return nombre_es, grupo
    limpio = re.sub(r"\s+", " ", (nombre or "").strip())
    return limpio, normalizar(limpio)


def peso_unidad_aprox(nombre: str):
    n = normalizar(nombre)
    # De la clave más específica a la más general ("spring onion" antes que "onion")
    for clave, gramos in sorted(PESO_POR_UNIDAD.items(), key=lambda t: -len(t[0])):
        if re.search(rf"\b{re.escape(clave)}(?:s|es)?\b", n):
            return float(gramos)
    return None


def cargar_tabla(con=None) -> dict:
    """Carga la tabla de calorías EXCLUSIVAMENTE desde SQLite (nutricion_ingredientes)."""
    propia = con is None
    if propia:
        con = db.conectar()
    try:
        return db.cargar_nutricion(con)
    finally:
        if propia:
            con.close()


def fracciones_a_texto(texto: str) -> str:
    """'1½ kg' -> '1 1/2 kg'. Debe hacerse antes de normalizar(), que rompería el símbolo."""
    for simbolo, fraccion in {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8"}.items():
        texto = re.sub(rf"(?<=\d)\s*{simbolo}", f" {fraccion}", texto).replace(simbolo, fraccion)
    return texto.replace("\u2044", "/")


def separar_medida_ingrediente(linea: str) -> tuple[str, str]:
    """Separa una línea de receta en (medida, ingrediente).
    Ej: '2 tazas de yuca pelada y picada' -> ('2 tazas', 'yuca pelada y picada')
    """
    texto = re.sub(r"\s+", " ", (linea or "").strip())
    if not texto:
        return "", ""
    # Quitar viñetas iniciales
    texto = re.sub(r"^[\-*•·]+\s*", "", texto)
    # De un rango de fracciones ('½ - ¾ lb') se usa el primer valor
    texto = fracciones_a_texto(texto)
    texto = re.sub(r"^((?:\d+ )?\d+/\d+)\s*(?:[-–]|a\b)\s*(?:\d+ )?\d+(?:/\d+)?(?=\s)", r"\1", texto)

    unidades_re = "|".join(sorted(UNIDADES.keys(), key=len, reverse=True))
    # Caso: número + unidad opcional + "de/of" opcional + ingrediente
    patron = re.compile(
        r"^(?P<cant>(?:\d+\s+)?\d+/\d+|\d+(?:[.,]\d+)?(?:\s*[-–a]\s*\d+(?:[.,]\d+)?)?|[½¼¾⅓⅔⅛](?:\s*[-–]\s*[½¼¾⅓⅔⅛])?|un|una|medio|media)"
        rf"(?:\s+(?P<unid>{unidades_re})\.?)?"
        r"(?:\s+(?:de|del|of)\b)?\s+(?P<ing>.+)$",
        re.I,
    )
    m = patron.match(texto)
    if m:
        cant = (m.group("cant") or "").strip()
        unid = (m.group("unid") or "").strip()
        ing = (m.group("ing") or "").strip()
        # Evitar falsos positivos donde la "unidad" en realidad era el ingrediente (ej. "1 pan")
        if not ing:
            return cant, unid
        medida = f"{cant} {unid}".strip()
        ing = re.sub(r"^(?:de|del|of)\s+", "", ing, flags=re.I)
        return medida, ing

    # Caso sin cantidad numérica: "Sal y pimienta al gusto"
    for frase in ("al gusto", "a gusto", "to taste", "para servir", "para decorar"):
        if frase in normalizar(texto):
            ing = re.sub(rf",?\s*{frase}.*$", "", texto, flags=re.I).strip()
            return frase, ing or texto

    return "", texto


def _variantes_busqueda(nombre: str) -> list[str]:
    base = normalizar(nombre)
    limpio = limpiar_nombre_ingrediente(nombre)
    candidatos = []

    def agregar(x):
        x = x.strip()
        if x and x not in candidatos:
            candidatos.append(x)
            if x.endswith("es") and len(x) > 3:
                s = x[:-2]
                if s not in candidatos:
                    candidatos.append(s)
            if x.endswith("s") and len(x) > 2:
                s = x[:-1]
                if s not in candidatos:
                    candidatos.append(s)

    agregar(base)
    agregar(limpio)
    for k in list(candidatos):
        for sin in SINONIMOS_BUSQUEDA.get(k, []):
            agregar(sin)
    # También probar el grupo inferido
    _, grupo = inferir_grupo(nombre)
    agregar(grupo)
    for sin in SINONIMOS_BUSQUEDA.get(normalizar(grupo), []):
        agregar(sin)
    return candidatos


_CACHE_INDICE = {}


def _indice_palabras(tabla: dict) -> dict:
    """Índice invertido {palabra: [claves ordenadas por longitud]} cacheado por tabla."""
    tid = (id(tabla), len(tabla))
    if tid in _CACHE_INDICE:
        return _CACHE_INDICE[tid]
    idx = {}
    for clave in sorted(tabla.keys(), key=len):
        for tok in set(re.findall(r"[a-z0-9]+", clave)):
            if len(tok) >= 3:
                idx.setdefault(tok, []).append(clave)
    _CACHE_INDICE.clear()
    _CACHE_INDICE[tid] = idx
    return idx


def buscar_ingrediente(nombre: str, tabla: dict):
    """Busca un ingrediente en la tabla cargada desde SQLite en O(1) usando n-gramas e índice invertido.
    Devuelve (clave, datos) o (None, None).
    """
    if not tabla:
        return None, None

    # 0. Casos ambiguos resueltos explícitamente
    texto = normalizar(nombre)
    if texto not in tabla or texto in ("pepper", "condensed milk", "leche condensada"):
        for patron, claves in ALIAS_BD:
            if re.search(patron, texto):
                for clave in claves:
                    if clave in tabla:
                        return clave, tabla[clave]
                break

    variantes = _variantes_busqueda(nombre)

    # 1. Coincidencia exacta por cualquiera de las variantes
    for v in variantes:
        if v in tabla:
            return v, tabla[v]

    # 2. Clave de BD contenida como palabras contiguas dentro del ingrediente (la más larga)
    for v in variantes[:4]:
        tokens = re.findall(r"[a-z0-9]+", v)
        n = len(tokens)
        mejor = None
        for largo in range(min(n, 5), 0, -1):
            for i in range(n - largo + 1):
                cand = " ".join(tokens[i:i + largo])
                if len(cand) >= 3 and cand in tabla:
                    if mejor is None or len(cand) > len(mejor):
                        mejor = cand
            if mejor:
                return mejor, tabla[mejor]

    # 3. Variante contenida como palabra completa dentro de una clave de BD (la más corta)
    indice = _indice_palabras(tabla)
    for v in variantes:
        tokens = [t for t in re.findall(r"[a-z0-9]+", v) if len(t) >= 3]
        if not tokens:
            continue
        listas = [indice.get(t) for t in tokens]
        if any(not lst for lst in listas):
            continue
        candidatos = set(listas[0])
        for lst in listas[1:]:
            candidatos &= set(lst)
        candidatos = {c for c in candidatos if set(DERIVADOS.findall(c)) <= set(DERIVADOS.findall(texto))}
        if candidatos:
            # Verificar orden exacto cuando son varias palabras
            if len(tokens) == 1:
                mejor = min(candidatos, key=len)
                return mejor, tabla[mejor]
            frase = " ".join(tokens)
            validos = [c for c in candidatos if frase in c]
            if validos:
                mejor = min(validos, key=len)
                return mejor, tabla[mejor]

    return None, None


def _numero(texto: str):
    """Extrae la cantidad: '1 1/2', '1/2', '½', '2-3', '1.5', '200g', 'media'."""
    t = sin_tildes(texto).lower()
    if re.search(r"\bmedi[oa]\b", t):
        return 0.5
    if re.search(r"\buna?\b", t) and not re.search(r"\d", t):
        return 1.0
    for simbolo, valor in FRACCIONES.items():
        t = t.replace(simbolo, f" {valor} ")
    t = t.replace(",", ".")
    rango = re.search(r"(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)", t)
    if rango:
        return (float(rango.group(1)) + float(rango.group(2))) / 2
    total, hallado = 0.0, False
    for parte in re.findall(r"\d+/\d+|\d+(?:\.\d+)?", t):
        if "/" in parte:
            a, b = parte.split("/")
            if float(b):
                total += float(a) / float(b)
        else:
            total += float(parte)
        hallado = True
    return total if hallado else None


def gramos_estimados(medida: str, datos, nombre: str = "") -> float:
    m = normalizar(fracciones_a_texto(medida or ""))
    if "fry" in m or "frying" in m or "freir" in m:
        return 15.0  # fritura: se estima lo que absorbe el alimento
    if not m or any(s in m for s in SIN_CANTIDAD):
        return 2.0
    # "6oz/180g" o "3 400g cans": manda el peso métrico (multiplicado si hay varias latas)
    metrico = re.search(r"(?<!\d/)(?<![\d.])(?:(\d+)\s*(?:x\s*)?)?\b(\d+(?:\.\d+)?)\s*(kg|g|gr|grams?|ml)\b", m)
    if metrico:
        veces = float(metrico.group(1) or 1)
        return veces * float(metrico.group(2)) * UNIDADES[metrico.group(3)]
    cantidad = _numero(m)
    palabras = re.findall(r"[a-z]+", m)
    unidad = next((p for p in palabras if p in UNIDADES), None)
    if unidad == "stick" and (datos or {}).get("grupo") != "mantequilla":
        return (cantidad or 1) * (peso_unidad_aprox(nombre) or (datos or {}).get("g_unidad") or 3)
    if unidad in UNIDADES_VOLUMEN:
        n = normalizar(nombre)
        densidad = next((d for patron, d in DENSIDADES if re.search(patron, n)), 1.0)
        return (cantidad or 1) * UNIDADES[unidad] * densidad
    if unidad:
        return (cantidad or 1) * UNIDADES[unidad]
    factor = next((TAMANOS[p] for p in palabras if p in TAMANOS), 1.0)
    if re.search(ESPECIAS, normalizar(nombre)) and not peso_unidad_aprox(nombre):
        return (cantidad or 1) * 2.0  # "1 comino" sin unidad: una pizca generosa, no 100 g
    g_unidad = peso_unidad_aprox(nombre) or (datos or {}).get("g_unidad") or 100
    return (cantidad or 1) * g_unidad * factor


def estimar(nombre: str, medida: str, tabla: dict) -> dict:
    clave, datos = buscar_ingrediente(nombre, tabla)
    nombre_es_inf, grupo_inf = inferir_grupo(nombre)
    gramos = gramos_estimados(medida, datos, nombre=nombre)

    grupo = grupo_inf if grupo_inf else ((datos or {}).get("grupo") or normalizar(nombre))
    if grupo in ("aceite", "manteca") and gramos > 100:
        gramos *= 0.1  # mucho aceite = fritura: el alimento absorbe ~10 %

    if datos:
        kcal_100g = datos["kcal_100g"]
        if grupo in ("frijoles", "lentejas", "garbanzos") and kcal_100g > 250 and re.search(r"\b(cans?|tins?|latas?)\b", normalizar(medida)):
            kcal_100g *= 0.35  # la BD trae la legumbre seca; en lata ya está hidratada
        nombre_mostrar = nombre_es_inf if nombre_es_inf and nombre_es_inf.lower() != (nombre or "").strip().lower() else (datos.get("nombre_es") or nombre_es_inf)
        return {
            "nombre_es": nombre_mostrar,
            "grupo": grupo,
            "gramos_est": round(gramos, 1),
            "kcal_est": round(gramos * kcal_100g / 100, 1),
            "encontrado": 1,
        }
    original = (nombre or "").strip()
    return {
        "nombre_es": nombre_es_inf or original,
        "grupo": grupo or normalizar(original),
        "gramos_est": round(gramos, 1),
        "kcal_est": None,
        "encontrado": 0,
    }
