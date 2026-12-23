#!/usr/bin/env python3
"""Consulta fuentes públicas y prepara una cola editorial local."""

import argparse
import fcntl
import hashlib
import html
import http.client
import json
import os
import re
import sys
import tempfile
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class Fuente:
    nombre: str
    url: str
    tipo: str


FUENTES = (
    Fuente("El Observador · Nacional", "https://www.elobservador.com.uy/rss/pages/nacional.xml", "rss"),
    Fuente("El País · Negocios", "https://www.elpais.com.uy/rss/negocios", "rss"),
    Fuente("URCDP · Noticias", "https://www.gub.uy/unidad-reguladora-control-datos-personales/comunicacion/noticias", "institucional"),
    Fuente("MIDES · Comunicados", "https://www.gub.uy/ministerio-desarrollo-social/comunicacion/comunicados", "institucional"),
)
MONTEVIDEO = ZoneInfo("America/Montevideo")
MAX_BYTES = 1_000_000
AGENTE = "BrechasUruguayMonitor/1.0"
EXPOSICION = re.compile(
    r"\b(?:filtracion(?:es)?|exposicion|robo|sustraccion|fuga|divulgacion) (?:de )?(?:datos|informacion)\b"
    r"|\bdatos (?:personales )?(?:filtrados|expuestos|comprometidos|robados)\b"
    r"|\bacceso no autorizado a (?:datos|informacion)\b"
)
INCIDENTE = re.compile(
    r"\b(?:ciberataques?|hackeos?|hackead[oa]s?|incidente de (?:ciber)?seguridad(?: informatica)?"
    r"|vulneracion(?:es)? de seguridad)\b"
)
GENERAL = re.compile(
    r"\b(?:simulacro|simulacion|ejercicio de ciberseguridad|curso|taller|capacitacion"
    r"|como reportar|pautas para reportar|guia para|alerta de vulnerabilidad|cve-\d{4}-\d+)\b"
)
NOMBRES = {fuente.nombre: fuente for fuente in FUENTES}


def texto_limpio(texto):
    return " ".join(texto.split())


def normalizar(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))


def url_estable(fuente, enlace):
    """Acepta enlaces HTTPS en el sitio de la fuente y elimina parámetros de seguimiento."""
    partes = urlsplit(urljoin(fuente.url, enlace))
    origen = urlsplit(fuente.url)
    if (partes.scheme != "https" or partes.netloc != origen.netloc or not partes.path.strip("/")
            or partes.path == origen.path or any(c.isspace() for c in partes.path)):
        raise ValueError("enlace fuera del sitio de la fuente")
    if fuente.tipo == "institucional" and not partes.path.startswith(origen.path + "/"):
        raise ValueError("enlace fuera del listado institucional")
    parametros = sorted(
        (clave, valor) for clave, valor in parse_qsl(partes.query, keep_blank_values=True)
        if not clave.lower().startswith("utm_") and clave.lower() not in ("fbclid", "gclid")
    )
    return urlunsplit(("https", partes.netloc, partes.path.rstrip("/"), urlencode(parametros), ""))


class RedireccionMismoSitio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        origen = urlsplit(req.full_url)
        destino = urlsplit(newurl)
        if destino.scheme != "https" or destino.netloc != origen.netloc:
            raise ValueError("redirección fuera del sitio de la fuente")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def descargar(fuente):
    solicitud = urllib.request.Request(fuente.url, headers={"User-Agent": AGENTE})
    cliente = urllib.request.build_opener(RedireccionMismoSitio())
    with cliente.open(solicitud, timeout=10) as respuesta:
        contenido = respuesta.read(MAX_BYTES + 1)
        if len(contenido) > MAX_BYTES:
            raise ValueError("la fuente supera 1 MB")
        return contenido


def fecha_rss(texto):
    momento = parsedate_to_datetime(texto)
    if momento.tzinfo is None:
        raise ValueError("fecha RSS sin zona horaria")
    return momento.astimezone(MONTEVIDEO).date()


def entradas_rss(contenido):
    if re.search(rb"<!\s*(?:DOCTYPE|ENTITY)", contenido, re.I):
        raise ValueError("declaración XML inesperada")
    raiz = ET.fromstring(contenido)
    canal = raiz.find("channel")
    if raiz.tag != "rss" or canal is None:
        raise ValueError("la respuesta no tiene un canal RSS")
    entradas = []
    for item in canal.findall("item"):
        titulo = item.findtext("title", "")
        enlace = item.findtext("link", "")
        if not titulo.strip() or not enlace.strip():
            raise ValueError("un ítem RSS no tiene título o enlace")
        extracto = html.unescape(re.sub(r"<[^>]*>", " ", item.findtext("description", "")))
        entradas.append((titulo, enlace, fecha_rss(item.findtext("pubDate", "")), extracto))
    if not entradas:
        raise ValueError("el canal RSS no devolvió publicaciones")
    return entradas


class ListadoInstitucional(HTMLParser):
    def __init__(self, ruta):
        super().__init__()
        self.ruta = ruta
        self.actual = None
        self.captura = None
        self.entradas = []

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        if tag == "article" and (atributos.get("about") or "").startswith(self.ruta + "/"):
            self.actual = {"titulo": [], "fecha": [], "extracto": [], "enlace": ""}
        if self.actual is None or self.captura is not None:
            return
        if tag == "a" and "bookmark" in (atributos.get("rel") or "").split():
            self.actual["enlace"] = atributos.get("href") or ""
            self.captura = (tag, "titulo")
        elif "Box-info" in (atributos.get("class") or "").split() and not self.actual["fecha"]:
            self.captura = (tag, "fecha")
        elif tag == "p" and not self.actual["extracto"]:
            self.captura = (tag, "extracto")

    def handle_data(self, data):
        if self.captura is not None:
            self.actual[self.captura[1]].append(data)

    def handle_endtag(self, tag):
        if self.captura is not None and self.captura[0] == tag:
            self.captura = None
        if tag == "article" and self.actual is not None:
            titulo = texto_limpio("".join(self.actual["titulo"]))
            enlace = self.actual["enlace"]
            if not titulo or not enlace:
                raise ValueError("un anuncio institucional no tiene título o enlace")
            publicado = datetime.strptime("".join(self.actual["fecha"]).strip(), "%d/%m/%Y").date()
            self.entradas.append((titulo, enlace, publicado, "".join(self.actual["extracto"])))
            self.actual = None
            self.captura = None


def motivo(titulo, extracto):
    titular = normalizar(titulo)
    if GENERAL.search(titular):
        return None
    conjunto = f"{titular} {normalizar(extracto)}"
    if EXPOSICION.search(conjunto):
        return "Mención de exposición de datos"
    if INCIDENTE.search(conjunto):
        return "Mención de un incidente de seguridad"
    return None


def consultar(fuente, desde, hoy):
    contenido = descargar(fuente)
    if fuente.tipo == "rss":
        entradas = entradas_rss(contenido)
    else:
        parser = ListadoInstitucional(urlsplit(fuente.url).path)
        parser.feed(contenido.decode("utf-8"))
        parser.close()
        entradas = parser.entradas
        if not entradas:
            raise ValueError("no se encontró la estructura del listado institucional")
    candidatos = []
    for titulo, enlace, fecha, extracto in entradas:
        if desde <= fecha <= hoy and (razon := motivo(titulo, extracto)):
            candidatos.append({
                "titulo": texto_limpio(titulo), "url": url_estable(fuente, enlace),
                "fecha": fecha.isoformat(), "fuente": fuente.nombre,
                "motivo": razon, "estado": "pendiente",
            })
    return len(entradas), candidatos


def identificar(url):
    return hashlib.sha256(url.encode()).hexdigest()[:12]


def leer_estado(ruta):
    if not ruta.exists():
        return {"version": 1, "candidatos": {}, "consultas": [], "fecha_consulta": None}
    estado = json.loads(ruta.read_text(encoding="utf-8"))
    if not isinstance(estado, dict) or estado.get("version") != 1:
        raise ValueError("formato de cola local desconocido")
    if not isinstance(estado.get("candidatos"), dict) or not isinstance(estado.get("consultas"), list):
        raise ValueError("formato de cola local inválido")
    for url, ficha in estado["candidatos"].items():
        if (not isinstance(ficha, dict) or not all(isinstance(ficha.get(campo), str)
                for campo in ("titulo", "url", "fecha", "fuente", "motivo", "estado"))
                or ficha["estado"] not in ("pendiente", "archivado") or ficha["url"] != url
                or ficha["fuente"] not in NOMBRES or url_estable(NOMBRES[ficha["fuente"]], url) != url):
            raise ValueError("candidato inválido en la cola local")
        date.fromisoformat(ficha["fecha"])
    if not all(isinstance(item, dict) and isinstance(item.get("nombre"), str)
               and isinstance(item.get("resultado"), str) for item in estado["consultas"]):
        raise ValueError("resumen de fuentes inválido en la cola local")
    if estado.get("fecha_consulta") is not None:
        datetime.fromisoformat(estado["fecha_consulta"])
    return estado


def escritura_atomica(destino, contenido):
    temporal = None
    try:
        with tempfile.NamedTemporaryFile(dir=destino.parent, mode="w", encoding="utf-8", delete=False) as archivo:
            temporal = Path(archivo.name)
            archivo.write(contenido)
            archivo.flush()
            os.fsync(archivo.fileno())
        temporal.replace(destino)
    finally:
        if temporal is not None:
            temporal.unlink(missing_ok=True)


def generar_informe(estado):
    e = html.escape
    pendientes = sorted(
        (ficha for ficha in estado["candidatos"].values() if ficha["estado"] == "pendiente"),
        key=lambda ficha: (ficha["fecha"], ficha["titulo"]), reverse=True,
    )
    filas = "\n".join(
        f'<li><a href="{e(ficha["url"])}">{e(ficha["titulo"])}</a>'
        f'<p>{e(ficha["fuente"])} · <time datetime="{ficha["fecha"]}">'
        f'{date.fromisoformat(ficha["fecha"]):%d/%m/%Y}</time> · {e(ficha["motivo"])}</p>'
        f'<p>ID para archivar <code>{identificar(ficha["url"])}</code></p></li>' for ficha in pendientes
    )
    fuentes = "\n".join(
        f'<li><strong>{e(item["nombre"])}</strong> · {e(item["resultado"])}</li>'
        for item in estado["consultas"]
    )
    fecha = estado["fecha_consulta"]
    ultima = datetime.fromisoformat(fecha).strftime("%d/%m/%Y %H:%M %Z") if fecha else "Todavía no se consultaron las fuentes."
    return f'''<!doctype html>
<html lang="es-UY">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisión editorial — Brechas Uruguay</title>
<style>
  body {{ margin: 0; background: #eef2f5; color: #14273b; font: 1rem/1.55 system-ui, sans-serif; }}
  main {{ width: min(54rem, calc(100% - 2rem)); margin: 2.5rem auto; }}
  header {{ padding-bottom: 1rem; border-bottom: 1px solid #bccad7; }}
  h1, h2, p {{ margin: 0; }}
  h1 {{ font-size: clamp(1.9rem, 6vw, 2.7rem); line-height: 1.1; }}
  h2 {{ font-size: 1.25rem; margin-top: 1.7rem; }}
  p {{ margin-top: .45rem; }}
  ul {{ padding-inline-start: 1.4rem; }}
  .candidatos {{ padding: 0; list-style: none; }}
  .candidatos li {{ padding: 1rem; border: 1px solid #d4dfe8; background: #fff; margin: .6rem 0; }}
  .candidatos li p {{ color: #425b72; font-size: .92rem; }}
  a {{ color: #124f86; font-weight: 650; }}
  a:focus-visible {{ outline: 3px solid #2168a1; outline-offset: 3px; }}
  li, a {{ overflow-wrap: anywhere; }}
</style>
<main>
  <header><h1>Revisión editorial</h1>
    <p>Brechas Uruguay · Cola local de noticias y comunicados para verificar.</p>
    <p>Antes de incorporar un caso, verificá que la fuente confirme una exposición de datos personales vinculada a Uruguay.</p>
  </header>
  <section><h2>Pendientes de revisar ({len(pendientes)})</h2>
    {f'<ul class="candidatos">{filas}</ul>' if pendientes else '<p>La cola está vacía.</p>'}
  </section>
  <section><h2>Última consulta de fuentes</h2><p>{e(ultima)}</p>
    <ul>{fuentes}</ul>
  </section>
</main>
</html>'''


def reconsultar(estado, dias):
    ahora = datetime.now(MONTEVIDEO)
    hoy = ahora.date()
    desde = hoy - timedelta(days=dias - 1)
    nuevos = 0
    fallos = 0
    consultas = []
    with ThreadPoolExecutor(max_workers=3) as executor:
        trabajos = [(fuente, executor.submit(consultar, fuente, desde, hoy)) for fuente in FUENTES]
        for fuente, trabajo in trabajos:
            try:
                leidos, encontrados = trabajo.result()
            except (OSError, ValueError, ET.ParseError, http.client.HTTPException) as error:
                fallos += 1
                resultado = f"Error: {error}"
                print(f"{fuente.nombre} · {resultado}", file=sys.stderr)
            else:
                incorporados = 0
                for ficha in encontrados:
                    if ficha["url"] not in estado["candidatos"]:
                        estado["candidatos"][ficha["url"]] = ficha
                        incorporados += 1
                nuevos += incorporados
                resultado = f"{leidos} publicaciones leídas · {incorporados} candidatos nuevos"
                print(f"{fuente.nombre} · {resultado}")
            consultas.append({"nombre": fuente.nombre, "resultado": resultado})
    estado["fecha_consulta"] = ahora.isoformat(timespec="seconds")
    estado["consultas"] = consultas
    print(f"Candidatos nuevos: {nuevos}. Fuentes con error: {fallos}.")
    return int(fallos > 0)


def archivar(estado, identificador):
    fichas = [ficha for url, ficha in estado["candidatos"].items() if identificar(url) == identificador]
    if len(fichas) != 1:
        raise ValueError("el ID no corresponde a un candidato único")
    fichas[0]["estado"] = "archivado"
    print(f"Candidato archivado: {identificador}.")


def principal():
    app = argparse.ArgumentParser(description=__doc__)
    un_modo = app.add_mutually_exclusive_group()
    un_modo.add_argument("--solo-informe", action="store_true", help="Regenera el informe sin consultar la red.")
    un_modo.add_argument("--archivar", metavar="ID", help="Archiva una nota local sin consultar la red.")
    app.add_argument("--dias", type=int, default=14, metavar="N", help="Días de publicación a considerar, incluido hoy.")
    app.add_argument("--directorio", type=Path, default=Path(__file__).resolve().parent,
                     help="Carpeta local de la cola y del informe. Debe existir.")
    args = app.parse_args()
    if not 1 <= args.dias <= 90:
        app.error("--dias debe estar entre 1 y 90")
    try:
        with (args.directorio / ".monitor.lock").open("a", encoding="utf-8") as bloqueo:
            try:
                fcntl.flock(bloqueo, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("ya hay una consulta o edición de la cola en curso") from error
            destino = args.directorio / "estado.json"
            estado = leer_estado(destino)
            codigo = 0
            if args.archivar:
                archivar(estado, args.archivar)
            elif not args.solo_informe:
                codigo = reconsultar(estado, args.dias)
            if not args.solo_informe:
                escritura_atomica(destino, json.dumps(estado, ensure_ascii=False, indent=2) + "\n")
            informe = args.directorio / "revision.html"
            escritura_atomica(informe, generar_informe(estado))
            print(f"Abrí el informe: {informe.resolve()}")
            return codigo
    except (OSError, ValueError, TypeError) as error:
        print(f"Monitor · {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(principal())
