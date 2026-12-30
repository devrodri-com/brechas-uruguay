import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from io import StringIO
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import monitor


BCU = next(fuente for fuente in monitor.FUENTES if fuente.tipo == "bcu")
URCDP = next(fuente for fuente in monitor.FUENTES if fuente.tipo == "resoluciones")


def fila_bcu(numero, fecha, bajada, titulo="Comunicado del Banco Central del Uruguay"):
    return f'''<tr>
      <td><a href="{monitor.RUTA_NOTICIA_BCU}?noticia={numero}&amp;title=Comunicado">
        <div class="item-template"><h6 class="bcu-h">{titulo}</h6>
        <p class="bcu-p-portada">{bajada}</p></div>
      </a></td>
      <td></td><td>{fecha}</td>
    </tr>'''


def fila_urcdp(slug, fecha, titulo, extracto):
    ruta = urlsplit(URCDP.url).path
    return f'''<li class="Media"><div class="Media-body">
      <div><span class="Box-info">{fecha}</span></div>
      <h3><a href="{ruta}/{slug}" rel="bookmark">{titulo}</a></h3>
      <div><p>{extracto}</p></div></div></li>'''


class MonitorFuentesOficiales(unittest.TestCase):
    def test_bcu_consulta_el_cuerpo_dentro_de_la_ventana(self):
        listado = "<table>" + "".join([
            fila_bcu(581, "22/12/2026", "Acerca de la empresa MiDinero"),
            fila_bcu(580, "22/12/2026", "Acerca de la empresa MiDinero"),
            fila_bcu(578, "19/12/2026", "Horarios de feriados"),
            fila_bcu(560, "08/12/2026", "Fuera de la ventana"),
        ]) + "</table>"
        documentos = {
            "581": "La empresa reportó que sufrió un <strong>ciberataque</strong>.",
            "580": "Sus sistemas informáticos están afectados y se desconectaron como medida preventiva.",
            "578": "La atención será de 13 a 15 horas.",
        }
        solicitados = []

        def descargar(url, limite=monitor.MAX_BYTES):
            if url == BCU.url:
                self.assertEqual(limite, monitor.MAX_BYTES_SALA_BCU)
                return listado.encode()
            numero = parse_qs(urlsplit(url).query)["noticia"][0]
            solicitados.append(numero)
            return f'<section class="panel-heading-description"><p>{documentos[numero]}</p></section>'.encode()

        with patch.object(monitor, "descargar", side_effect=descargar):
            leidas, candidatos, fallos = monitor.consultar(BCU, date(2026, 12, 10), date(2026, 12, 23))

        self.assertEqual(leidas, 4)
        self.assertEqual(solicitados, ["581", "580", "578"])
        self.assertEqual(fallos, [])
        self.assertEqual([fila["motivo"] for fila in candidatos], [
            "Mención de un incidente de seguridad",
            "Mención de afectación de sistemas",
        ])
        self.assertTrue(all(fila["estado"] == "pendiente" and "MiDinero" in fila["titulo"] for fila in candidatos))
        self.assertEqual([urlsplit(fila["url"]).query for fila in candidatos], ["noticia=581", "noticia=580"])

    def test_bcu_rechaza_enlaces_ajenos_o_con_id_ambiguo(self):
        for url in (
            f"https://ejemplo.invalid{monitor.RUTA_NOTICIA_BCU}?noticia=581",
            "/Comunicaciones/Paginas/Otra.aspx?noticia=581",
            f"{monitor.RUTA_NOTICIA_BCU}?noticia=581&noticia=580",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                monitor.url_estable(BCU, url)

    def test_urcdp_pagina_y_consulta_las_denuncias_pertinentes(self):
        contenido = {
            "0": fila_urcdp("resolucion-registro", "07/07/2026", "Base de datos",
                            "Se resuelve la inscripción de la base de datos de la empresa.")
                 + fila_urcdp("resolucion-sanciones", "07/07/2026", "Sobre sanciones",
                              "Actualización de la calificación de las sanciones administrativas."),
            "1": fila_urcdp("resolucion-denuncia", "07/07/2026", "Resolución sobre denuncia",
                            "Se resuelve la denuncia presentada.")
                 + fila_urcdp("resolucion-antigua", "06/07/2026", "Denuncia anterior",
                              "Vulneración de seguridad."),
        }
        solicitudes = []

        def descargar(url):
            partes = urlsplit(url)
            solicitudes.append(partes.path + "?" + partes.query)
            if url.startswith(URCDP.url):
                params = parse_qs(partes.query)
                self.assertEqual(params["month"], ["07"])
                self.assertEqual(params["year"], ["2026"])
                pagina = params["page"][0]
                siguiente = '<a rel="next" href="?page=1">Siguiente</a>' if pagina == "0" else ""
                return f'<h2 class="Page-title">Normativa</h2><ul class="List--media">{contenido[pagina]}</ul>{siguiente}'.encode()
            self.assertTrue(partes.path.endswith("/resolucion-denuncia"))
            return b'<div class="Page-document"><div>RESUELVE</div><p>Hubo comunicaci\xc3\xb3n de datos a terceros, sin consentimiento.</p></div>'

        with patch.object(monitor, "descargar", side_effect=descargar):
            leidas, candidatos, fallos = monitor.consultar(URCDP, date(2026, 7, 7), date(2026, 7, 7))

        self.assertEqual((leidas, len(solicitudes), fallos), (4, 3, []))
        self.assertEqual(len(candidatos), 1)
        self.assertEqual(candidatos[0]["motivo"], "Mención de comunicación de datos sin consentimiento")
        self.assertEqual(candidatos[0]["estado"], "pendiente")

    def test_urcdp_distingue_mes_vacio_de_respuesta_rota(self):
        inicio = date(2026, 12, 10)
        fin = date(2026, 12, 23)
        vacio = b'<h2 class="Page-title">Normativa</h2><div class="Pagination"></div>'
        with patch.object(monitor, "descargar", return_value=vacio):
            self.assertEqual(monitor.consultar(URCDP, inicio, fin), (0, [], []))
        con_filtro_invalido = b'<select name="year" aria-invalid="true"></select>' + vacio
        for contenido, mensaje in (
            (b'<h2 class="Page-title">Normativa</h2>', "no se pudo leer el listado"),
            (con_filtro_invalido, "rechazó el filtro de fechas"),
        ):
            with self.subTest(mensaje=mensaje), patch.object(monitor, "descargar", return_value=contenido):
                leidas, candidatos, errores = monitor.consultar(URCDP, inicio, fin)
                self.assertEqual((leidas, candidatos), (0, []))
                self.assertEqual(len(errores), 1)
                self.assertIn(mensaje, errores[0])

    def test_urcdp_conserva_resultados_si_falla_una_pagina_posterior(self):
        fila = fila_urcdp("resolucion-denuncia", "07/07/2026", "Resolución sobre denuncia",
                         "Se resuelve la denuncia presentada.")
        listado = '<ul class="List--media">' + fila + '</ul><a rel="next" href="?page=1">Siguiente</a>'

        def descargar(url):
            if url.startswith(URCDP.url):
                if url.endswith("page=1"):
                    raise TimeoutError("tiempo de espera agotado")
                return listado.encode()
            return b'<div class="Page-document"><p>Se constataron datos personales expuestos.</p></div>'

        con_fecha = date(2026, 7, 7)
        with patch.object(monitor, "descargar", side_effect=descargar):
            leidas, candidatos, errores = monitor.consultar(URCDP, con_fecha, con_fecha)

        self.assertEqual((leidas, len(candidatos), len(errores)), (1, 1, 1))
        self.assertEqual(candidatos[0]["motivo"], "Mención de exposición de datos")
        self.assertIn("página 2", errores[0])

    def test_detalle_fallido_conserva_candidatos_y_marca_error(self):
        hoy = monitor.datetime.now(monitor.MONTEVIDEO).date()
        fecha = hoy.strftime("%d/%m/%Y")
        listado = fila_bcu(101, fecha, "Primer comunicado") + fila_bcu(102, fecha, "Segundo comunicado")

        def descargar(url, limite=monitor.MAX_BYTES):
            if url == BCU.url:
                return listado.encode()
            if url.endswith("noticia=102"):
                raise OSError("fuente temporalmente inaccesible")
            return b'<section class="panel-heading-description">La empresa sufrio un ciberataque.</section>'

        estado = {"candidatos": {}}
        errores = StringIO()
        with patch.object(monitor, "FUENTES", (BCU,)), patch.object(monitor, "descargar", side_effect=descargar):
            with redirect_stderr(errores), redirect_stdout(StringIO()):
                self.assertEqual(monitor.reconsultar(estado, 14), 1)

        self.assertEqual(len(estado["candidatos"]), 1)
        self.assertIn("Lecturas con error: 1", estado["consultas"][0]["resultado"])
        self.assertIn("fuente temporalmente inaccesible", errores.getvalue())


if __name__ == "__main__":
    unittest.main()
