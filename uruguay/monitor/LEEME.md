# Monitor local de Brechas Uruguay

El monitor consulta fuentes públicas y prepara una cola para revisión editorial. Para agregar una ficha al registro, verificá que la fuente confirme una exposición de datos personales vinculada a Uruguay.

Desde esta carpeta, ejecutá el monitor y abrí su informe.

```bash
python3 monitor.py
open revision.html
```

Cada consulta conserva los pendientes anteriores y agrega las notas nuevas por URL. Las notas distintas sobre un mismo hecho pueden aparecer juntas en la cola. La misma URL aparece una vez, aunque cambien sus parámetros de seguimiento. El estado editorial se guarda en `estado.json`. El archivo oculto `.monitor.lock` coordina ejecuciones simultáneas.

Para probar en otra cola, indicá una carpeta local existente con `--directorio`. En macOS, la prueba de lectura del BCU usó `/usr/bin/python3` con la validación TLS del sistema.

Para archivar una nota que ya revisaste, usá el ID que aparece en su fila. También podés regenerar el informe a partir del estado guardado.

```bash
python3 monitor.py --archivar ID_DEL_INFORME
python3 monitor.py --solo-informe
```

La consulta considera los últimos 14 días, incluido el día de ejecución. Los RSS solo exponen un tramo reciente y su cobertura depende de los artículos disponibles en cada fuente. Si alguna consulta falla, el informe muestra el error, conserva la cola y aprovecha las fuentes y los detalles que respondieron. En ese caso el comando termina con código `1`.

Para el BCU, el monitor lee el cuerpo de los comunicados dentro de la ventana aunque el título sea genérico. Para las resoluciones de la URCDP, recorre los meses y páginas correspondientes y lee el texto de las que tienen señales de denuncia o exposición. La fecha se toma del listado oficial. Los detalles se usan para clasificar la mención y la cola conserva el título, la fecha y el enlace para la revisión humana.

Fuentes de descubrimiento

- [El Observador · Nacional](https://www.elobservador.com.uy/rss/pages/nacional.xml)
- [El País · Negocios](https://www.elpais.com.uy/rss/negocios)
- [URCDP · Noticias](https://www.gub.uy/unidad-reguladora-control-datos-personales/comunicacion/noticias)
- [MIDES · Comunicados](https://www.gub.uy/ministerio-desarrollo-social/comunicacion/comunicados)
- [BCU · Sala de prensa](https://www.bcu.gub.uy/Comunicaciones/Paginas/Sala-de-prensa.aspx)
- [URCDP · Resoluciones](https://www.gub.uy/unidad-reguladora-control-datos-personales/institucional/normativa?field_tipo_de_norma_target_id=23)
