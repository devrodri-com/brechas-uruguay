"""Lectores de los comunicados del BCU y de los documentos institucionales."""

import re
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit


RUTA_NOTICIA_BCU = "/Comunicaciones/Paginas/Detalle-Noticia.aspx"


def texto_limpio(texto):
    return " ".join(texto.split())


class ListadoInstitucional(HTMLParser):
    def __init__(self, ruta, resoluciones=False):
        super().__init__()
        self.ruta = ruta
        self.resoluciones = resoluciones
        self.etiqueta = "li" if resoluciones else "article"
        self.actual = None
        self.captura = None
        self.entradas = []
        self.tiene_siguiente = False
        self.tiene_encabezado = False
        self.tiene_listado = False
        self.tiene_paginacion = False
        self.filtro_invalido = False

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        clases = (atributos.get("class") or "").split()
        if self.resoluciones:
            if tag == "a" and "next" in (atributos.get("rel") or "").split():
                self.tiene_siguiente = True
            if tag == "h2" and "Page-title" in clases:
                self.tiene_encabezado = True
            if tag == "ul" and "List--media" in clases:
                self.tiene_listado = True
            if tag == "div" and "Pagination" in clases:
                self.tiene_paginacion = True
            if (tag == "select" and atributos.get("name") in ("year", "month")
                    and atributos.get("aria-invalid") == "true"):
                self.filtro_invalido = True
            fila = tag == "li" and "Media" in clases
        else:
            fila = tag == "article" and (atributos.get("about") or "").startswith(self.ruta + "/")
        if fila:
            self.actual = {"titulo": [], "fecha": [], "extracto": [], "enlace": ""}
        if self.actual is None or self.captura is not None:
            return
        if tag == "a" and "bookmark" in (atributos.get("rel") or "").split():
            self.actual["enlace"] = atributos.get("href") or ""
            self.captura = (tag, "titulo")
        elif "Box-info" in clases and not self.actual["fecha"]:
            self.captura = (tag, "fecha")
        elif tag == "p" and not self.actual["extracto"]:
            self.captura = (tag, "extracto")

    def handle_data(self, data):
        if self.captura is not None:
            self.actual[self.captura[1]].append(data)

    def handle_endtag(self, tag):
        if self.captura is not None and self.captura[0] == tag:
            self.captura = None
        if tag == self.etiqueta and self.actual is not None:
            titulo = texto_limpio("".join(self.actual["titulo"]))
            enlace = self.actual["enlace"]
            if not titulo or not enlace:
                raise ValueError("un anuncio institucional no tiene título o enlace")
            publicado = datetime.strptime("".join(self.actual["fecha"]).strip(), "%d/%m/%Y").date()
            self.entradas.append((titulo, enlace, publicado, "".join(self.actual["extracto"])))
            self.actual = None
            self.captura = None


class ListadoBCU(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entradas = []
        self.fila = None
        self.celda = None
        self.campo = None

    def handle_starttag(self, tag, attrs):
        atributos = dict(attrs)
        clases = (atributos.get("class") or "").split()
        if tag == "tr":
            self.fila = {"enlace": "", "titulo": [], "bajada": [], "fecha": ""}
        if self.fila is None:
            return
        if tag == "td":
            self.celda = []
        if tag == "a":
            enlace = atributos.get("href") or ""
            if urlsplit(enlace).path == RUTA_NOTICIA_BCU:
                self.fila["enlace"] = enlace
        if tag == "h6" and "bcu-h" in clases:
            self.campo = (tag, "titulo")
        elif tag == "p" and "bcu-p-portada" in clases:
            self.campo = (tag, "bajada")

    def handle_data(self, data):
        if self.celda is not None:
            self.celda.append(data)
        if self.campo is not None:
            self.fila[self.campo[1]].append(data)

    def handle_endtag(self, tag):
        if self.campo is not None and tag == self.campo[0]:
            self.campo = None
        if tag == "td" and self.celda is not None and self.fila is not None:
            texto = "".join(self.celda).strip()
            if re.fullmatch(r"\d{2}/\d{2}/\d{4}", texto):
                self.fila["fecha"] = texto
            self.celda = None
        if tag == "tr" and self.fila is not None:
            fila = self.fila
            self.fila = self.celda = self.campo = None
            if fila["enlace"]:
                titulo = "".join(fila["titulo"]).strip()
                if not titulo or not fila["fecha"]:
                    raise ValueError("un comunicado del BCU no tiene título o fecha")
                publicado = datetime.strptime(fila["fecha"], "%d/%m/%Y").date()
                self.entradas.append((titulo, fila["enlace"], publicado, "".join(fila["bajada"])))


class TextoDocumento(HTMLParser):
    def __init__(self, etiqueta, clase):
        super().__init__()
        self.etiqueta = etiqueta
        self.clase = clase
        self.profundidad = 0
        self.fragmentos = []

    def handle_starttag(self, tag, attrs):
        if tag == self.etiqueta:
            clases = (dict(attrs).get("class") or "").split()
            if self.profundidad or self.clase in clases:
                self.profundidad += 1

    def handle_data(self, data):
        if self.profundidad:
            self.fragmentos.append(data)

    def handle_endtag(self, tag):
        if self.profundidad and tag == self.etiqueta:
            self.profundidad -= 1


def texto_documento(contenido, etiqueta, clase):
    lector = TextoDocumento(etiqueta, clase)
    lector.feed(contenido.decode("utf-8-sig"))
    lector.close()
    texto = " ".join(lector.fragmentos).strip()
    if not texto or lector.profundidad:
        raise ValueError("no se pudo leer el cuerpo oficial del documento")
    return texto
