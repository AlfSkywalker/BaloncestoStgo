"""Descarga resultados de FEGABA (widget de Gesdeportiva) y genera datos.json.
Uso:  python fegaba_datos.py              -> descarga los datos de grupos.json
      python fegaba_datos.py --descubrir  -> busca los grupos de tu equipo y crea grupos.json
(requiere: pip install requests beautifulsoup4)"""
import json, re, sys, time
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

KEY = "e2815e55-0399-439b-a74a-841a22fa87af"
HOST = "https://widgetsfegaba.gesdeportiva.es"
BASE = f"{HOST}/widget/informacion"
WIDGET = f"{BASE}/general-delegacion/1?key={KEY}"

# Grupo por defecto (se usa si todavía no existe grupos.json)
GRUPOS = [
    {"nombre": "Preminibasket masculino · Santiago, 1ª fase · Grupo 2",
     "categoria": "2608", "fase": "4730", "grupo": "9954"},
]
# Categorías donde buscar el equipo con  python fegaba_datos.py --descubrir
BUSCAR = [{"categoria": "2608", "nombre": "Preminibasket masculino"},
          {"categoria": "2607", "nombre": "Preminibasket femenino"}]
EQUIPO = "la salle"   # se buscan todos los equipos cuyo nombre contenga esto

def txt(el):
    return re.sub(r"\s+", " ", el.get_text(" ")).strip() if el else ""

def sin_oculto(td):
    for o in td.select(".d-none"):
        o.decompose()
    return txt(td)

def filas(html):
    return BeautifulSoup(html, "html.parser").select("tbody tr")

def puntos(tr):
    return txt(tr.select_one(".puntos_locales")), txt(tr.select_one(".puntos_visitantes"))

def parse_clasificacion(html):
    out = []
    for tr in filas(html):
        td = tr.find_all("td")
        if len(td) >= 10:
            out.append({"pos": txt(td[0]), "equipo": txt(td[2]), "pj": txt(td[3]),
                        "pg": txt(td[4]), "pp": txt(td[5]), "pf": txt(td[6]),
                        "pc": txt(td[7]), "pts": txt(td[8])})
    return out

def parse_calendario(html):
    soup = BeautifulSoup(html, "html.parser")
    jornadas = []
    for span in soup.select("span.text-start.px-4"):
        tabla = span.find_next("table")
        partidos = []
        for tr in tabla.select("tbody tr"):
            td = tr.find_all("td")
            if len(td) < 6:
                continue
            pl, pv = puntos(tr)
            partidos.append({"local": txt(td[0]), "pl": pl, "pv": pv, "visitante": txt(td[3]),
                             "fecha": sin_oculto(td[4]), "campo": txt(td[5])})
        jornadas.append({"jornada": txt(span), "partidos": partidos})
    return jornadas

def parse_equipos(html):
    out = []
    for tr in filas(html):
        td = tr.find_all("td")
        if len(td) >= 4:
            out.append({"equipo": txt(td[1]), "club": txt(td[2]), "localidad": txt(td[3])})
    return out

def sesion():
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                      "Accept-Language": "es,gl;q=0.9"})
    s.get(WIDGET, headers={"Referer": "https://fegaba.com/resultados-e-clasificacions/"},
          timeout=20).raise_for_status()
    return s

def post(s, handler, payload):
    r = s.post(f"{BASE}/general-delegacion", params={"handler": handler, "key": KEY},
               json=payload, timeout=20,
               headers={"Accept": "application/json, text/javascript, */*; q=0.01",
                        "Origin": HOST, "Referer": WIDGET, "X-Requested-With": "XMLHttpRequest"})
    r.raise_for_status()
    return [o for o in r.json() if o.get("value") not in ("", "-1")]

def descubrir():
    s = sesion()
    encontrados = []
    for b in BUSCAR:
        try:
            time.sleep(1)
            fases = post(s, "ObtenerFases", {"IdCompeticionCategoria": b["categoria"]})
        except Exception as e:
            print("Error en fases de", b["nombre"], "->", e)
            continue
        for fase in fases:
            try:
                time.sleep(1)
                grupos = post(s, "ObtenerGrupo", {"IdFase": fase["value"]})
            except Exception as e:
                print("Error en grupos de", fase["text"], "->", e)
                continue
            for gr in grupos:
                try:
                    time.sleep(1)
                    r = s.get(f"{BASE}/equipos/{gr['value']}?key={KEY}",
                              headers={"Referer": WIDGET}, timeout=20)
                    r.raise_for_status()
                except Exception as e:
                    print("Error en equipos de", gr["text"], "->", e)
                    continue
                if any(EQUIPO in x["equipo"].lower() for x in parse_equipos(r.text)):
                    nombre = f"{b['nombre']} · {fase['text'].strip().capitalize()} · {gr['text'].strip().capitalize()}"
                    encontrados.append({"nombre": nombre, "categoria": b["categoria"],
                                        "fase": fase["value"], "grupo": gr["value"]})
                    print("Encontrado:", nombre)
    if not encontrados:
        sys.exit("No se encontró ningún grupo; grupos.json no se modifica.")
    with open("grupos.json", "w", encoding="utf-8") as fh:
        json.dump(encontrados, fh, ensure_ascii=False, indent=1)
    print("grupos.json creado con", len(encontrados), "grupo(s)")

def cargar_grupos():
    try:
        with open("grupos.json", encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return GRUPOS

def main():
    s = sesion()
    grupos = []
    for g in cargar_grupos():
        c, f, gr = g["categoria"], g["fase"], g["grupo"]
        paginas = {
            "clasificacion": (f"{BASE}/clasificacion/{gr}?key={KEY}", parse_clasificacion),
            "calendario": (f"{BASE}/calendario/{f}/{gr}?key={KEY}&data=", parse_calendario),
            "equipos": (f"{BASE}/equipos/{gr}?key={KEY}", parse_equipos),
        }
        datos = {"nombre": g["nombre"]}
        try:
            for clave, (url, fn) in paginas.items():
                time.sleep(1)
                r = s.get(url, headers={"Referer": WIDGET}, timeout=20)
                r.raise_for_status()
                datos[clave] = fn(r.text)
            grupos.append(datos)
        except Exception as e:
            print("Error en", g["nombre"], "->", e)
    if not grupos:
        sys.exit("No se pudo descargar nada; datos.json no se modifica.")
    salida = {"actualizado": datetime.now(timezone.utc).isoformat(timespec="minutes"),
              "grupos": grupos}
    with open("datos.json", "w", encoding="utf-8") as fh:
        json.dump(salida, fh, ensure_ascii=False, indent=1)
    print("datos.json generado con", len(grupos), "grupo(s)")

if __name__ == "__main__":
    descubrir() if "--descubrir" in sys.argv else main()
