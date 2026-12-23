(() => {
  // Búsqueda adaptada de Brechas.es, Miguel Ángel Durán. Licencia MIT en LICENSE.txt.
  const normalizar = (texto) => texto.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
  const palabras = (consulta) => normalizar(consulta).split(/\s+/).filter(Boolean);
  const contiene = (texto, buscadas) => buscadas.every((palabra) => texto.includes(palabra));

  const entrada = document.querySelector('#buscar');
  const limpiar = document.querySelector('#limpiar');
  const filtros = document.querySelector('#filtros');
  const anio = document.querySelector('#anio');
  const sector = document.querySelector('#sector');
  const limpiarFiltros = document.querySelector('#limpiar-filtros');
  const descargar = document.querySelector('#descargar-csv');
  const resultados = document.querySelector('#resultados');
  const lista = document.querySelector('#casos');
  const vacio = document.querySelector('#sin-resultados');
  const fichas = Array.from(lista.children, (ficha) => {
    const fechaFuente = ficha.querySelector('time');
    const fecha = fechaFuente.dateTime;
    return {
      ficha,
      fecha,
      fechaTexto: fechaFuente.textContent.trim(),
      anio: fecha.slice(0, 4),
      sector: ficha.querySelector('.sector').textContent.trim(),
      riesgo: ficha.querySelector('.risk-level').textContent.trim(),
      entidad: ficha.querySelector('.case-title strong').textContent.trim(),
      caso: ficha.querySelector('.case-title span').textContent.trim(),
      fuentes: Array.from(ficha.querySelectorAll('.source'), (enlace) => enlace.href),
      texto: normalizar(`${ficha.querySelector('summary').textContent} ${ficha.querySelector('.case-details').textContent} ${ficha.dataset.search ?? ''}`),
    };
  });

  const anios = [...new Set(fichas.map((ficha) => ficha.anio))].sort((a, b) => Number(b) - Number(a));
  const sectores = [...new Set(fichas.map((ficha) => ficha.sector))].sort((a, b) => a.localeCompare(b, 'es-UY'));
  for (const valor of anios) anio.add(new Option(valor, valor));
  for (const valor of sectores) sector.add(new Option(valor, valor));
  if (fichas.length) {
    const reciente = fichas.reduce((ultima, ficha) => ficha.fecha > ultima.fecha ? ficha : ultima);
    const ultimaFuente = document.querySelector('#ultima-fuente');
    ultimaFuente.dateTime = reciente.fecha;
    ultimaFuente.textContent = reciente.fechaTexto;
    const periodo = anios.length === 1 ? `de ${anios[0]}` : `de ${anios.at(-1)} a ${anios[0]}`;
    document.querySelector('#periodo-fuentes').textContent = `Comunicados y resoluciones ${periodo}.`;
  }

  const inicial = new URLSearchParams(location.search);
  if (anios.includes(inicial.get('anio'))) anio.value = inicial.get('anio');
  if (sectores.includes(inicial.get('sector'))) sector.value = inicial.get('sector');

  function mejorarFiltro(control) {
    if (typeof HTMLElement.prototype.showPopover !== 'function'
      || !CSS.supports('position-area', 'block-end span-inline-end')
      || !CSS.supports('max-block-size', 'anchor-size(height)')) return;

    const campo = control.parentElement;
    const etiqueta = control.labels[0];
    const boton = document.createElement('button');
    boton.type = 'button';
    boton.id = `selector-${control.id}`;
    boton.className = 'filter-trigger';
    boton.setAttribute('aria-controls', 'casos');

    const valor = document.createElement('span');
    valor.id = `valor-${control.id}`;
    boton.setAttribute('aria-labelledby', `${etiqueta.id} ${valor.id}`);
    boton.append(valor);

    const menu = document.createElement('div');
    menu.id = `opciones-${control.id}`;
    menu.className = 'filter-menu';
    menu.setAttribute('popover', 'auto');
    menu.setAttribute('role', 'group');
    menu.setAttribute('aria-labelledby', etiqueta.id);
    boton.setAttribute('popovertarget', menu.id);

    const radios = Array.from(control.options, (opcion) => {
      const fila = document.createElement('label');
      fila.className = 'filter-option';
      const radio = document.createElement('input');
      radio.type = 'radio';
      radio.name = menu.id;
      radio.value = opcion.value;
      fila.append(radio, opcion.label);
      menu.append(fila);
      return radio;
    });

    function sincronizar() {
      valor.textContent = control.selectedOptions[0].label;
      for (const radio of radios) radio.checked = radio.value === control.value;
    }

    function menuCentrado() {
      return menu.classList.contains('filter-menu-viewport');
    }

    const vista = window.visualViewport ?? window;

    function limitesVentana() {
      const { clientWidth, clientHeight } = document.documentElement;
      return {
        ancho: vista.width ?? clientWidth,
        alto: vista.height ?? clientHeight,
        izquierda: vista.offsetLeft ?? 0,
        arriba: vista.offsetTop ?? 0,
      };
    }

    function centrarMenu({ ancho, alto, izquierda, arriba }) {
      menu.style.setProperty('--filter-view-x', `${izquierda + ancho / 2}px`);
      menu.style.setProperty('--filter-view-y', `${arriba + alto / 2}px`);
      menu.style.setProperty('--filter-view-width', `${ancho}px`);
      menu.style.setProperty('--filter-view-height', `${alto}px`);
      menu.classList.add('filter-menu-viewport');
    }

    function acomodarMenu() {
      if (!menu.matches(':popover-open')) return;
      const ventana = limitesVentana();
      if (menuCentrado()) {
        centrarMenu(ventana);
        return;
      }
      const { top, right, bottom, left } = menu.getBoundingClientRect();
      const estilo = getComputedStyle(menu);
      const altoDisponible = menu.clientHeight - parseFloat(estilo.paddingBlockStart) - parseFloat(estilo.paddingBlockEnd);
      if (top < ventana.arriba || bottom > ventana.arriba + ventana.alto
        || left < ventana.izquierda || right > ventana.izquierda + ventana.ancho
        || radios.some((radio) => radio.parentElement.offsetHeight > altoDisponible + 1)) {
        centrarMenu(ventana);
      }
    }

    function mostrarOpcionEnfocada() {
      const fila = document.activeElement.closest('.filter-option');
      if (!fila || !menu.contains(fila) || !menu.matches(':popover-open')
        || menu.scrollHeight <= menu.clientHeight) return;
      const { top, bottom } = fila.getBoundingClientRect();
      const inicio = menu.getBoundingClientRect().top + menu.clientTop;
      const fin = inicio + menu.clientHeight;
      if (top < inicio) menu.scrollTop += top - inicio;
      else if (bottom > fin) menu.scrollTop += bottom - fin;
    }

    function redimensionarMenu() {
      acomodarMenu();
      mostrarOpcionEnfocada();
    }

    function cerrar() {
      const centrado = menuCentrado();
      menu.hidePopover();
      boton.focus({ preventScroll: true });
      if (centrado) boton.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }

    menu.addEventListener('beforetoggle', (evento) => {
      if (evento.newState === 'open' && getComputedStyle(menu).getPropertyValue('--filter-menu-compact').trim() === '1') {
        centrarMenu(limitesVentana());
      }
    });
    menu.addEventListener('toggle', (evento) => {
      if (evento.newState === 'open') {
        acomodarMenu();
        vista.addEventListener('resize', redimensionarMenu);
        vista.addEventListener('scroll', acomodarMenu, { passive: true });
        window.addEventListener('scroll', acomodarMenu, { passive: true });
        menu.querySelector(':checked').focus({ preventScroll: true });
        mostrarOpcionEnfocada();
      } else {
        vista.removeEventListener('resize', redimensionarMenu);
        vista.removeEventListener('scroll', acomodarMenu);
        window.removeEventListener('scroll', acomodarMenu);
        menu.classList.remove('filter-menu-viewport');
      }
    });
    menu.addEventListener('focusin', () => requestAnimationFrame(mostrarOpcionEnfocada));
    campo.addEventListener('focusout', (evento) => {
      const siguiente = evento.relatedTarget;
      if (siguiente && !campo.contains(siguiente) && menu.matches(':popover-open')) {
        menu.hidePopover();
      }
    });
    menu.addEventListener('change', (evento) => {
      evento.stopPropagation();
      control.value = evento.target.value;
      control.dispatchEvent(new Event('change', { bubbles: true }));
      acomodarMenu();
    });
    menu.addEventListener('click', (evento) => {
      if (evento.detail > 0 && evento.target instanceof HTMLInputElement) cerrar();
    });
    menu.addEventListener('keydown', (evento) => {
      if ((evento.key === 'Escape' || (evento.key === 'Tab' && evento.shiftKey)) && menuCentrado()) {
        evento.preventDefault();
        cerrar();
        return;
      }
      if (evento.key !== 'Enter' && evento.key !== ' ') return;
      evento.preventDefault();
      evento.target.click();
      cerrar();
    });

    etiqueta.htmlFor = boton.id;
    control.after(boton, menu);
    control.hidden = true;
    return { boton, sincronizar };
  }

  const selectorAnio = mejorarFiltro(anio);
  const selectorSector = mejorarFiltro(sector);

  function persistirFiltros() {
    if (location.protocol !== 'http:' && location.protocol !== 'https:') return;
    const url = new URL(location.href);
    for (const control of [anio, sector]) {
      if (control.value) url.searchParams.set(control.id, control.value);
      else url.searchParams.delete(control.id);
    }
    const fichaEnlazada = document.getElementById(url.hash.slice(1));
    if (fichaEnlazada?.classList.contains('case-item') && fichaEnlazada.hidden) url.hash = '';
    if (url.href !== location.href) history.replaceState(null, '', url);
  }

  function actualizar() {
    const consulta = palabras(entrada.value);
    let visibles = 0;

    for (const entradaFicha of fichas) {
      const coincide = contiene(entradaFicha.texto, consulta)
        && (!anio.value || entradaFicha.anio === anio.value)
        && (!sector.value || entradaFicha.sector === sector.value);
      entradaFicha.ficha.hidden = !coincide;
      visibles += Number(coincide);
    }

    const mensaje = visibles === fichas.length ? `${visibles} casos` : `${visibles} de ${fichas.length} casos`;
    if (resultados.textContent !== mensaje) resultados.textContent = mensaje;
    selectorAnio?.sincronizar();
    selectorSector?.sincronizar();
    limpiar.hidden = entrada.value.length === 0;
    limpiarFiltros.disabled = !anio.value && !sector.value;
    descargar.disabled = visibles === 0;
    vacio.hidden = visibles !== 0;
    lista.hidden = visibles === 0;
  }

  function restaurarBusqueda() {
    entrada.value = '';
    actualizar();
    entrada.focus();
  }

  function restaurarFiltros() {
    anio.value = '';
    sector.value = '';
    actualizar();
    persistirFiltros();
  }

  function abrirFicha() {
    const fila = document.getElementById(location.hash.slice(1));
    if (!fila?.classList.contains('case-item')) return;
    if (fila.hidden) {
      entrada.value = '';
      restaurarFiltros();
    }
    fila.querySelector('details').open = true;
    fila.scrollIntoView({ block: 'start' });
  }

  function descargarCsv() {
    const filas = fichas.filter(({ ficha }) => !ficha.hidden)
      .map(({ fecha, entidad, sector, riesgo, caso, fuentes }) => [fecha, entidad, sector, riesgo, caso, fuentes.join(' | ')]);
    filas.unshift(['Fecha de la fuente', 'Entidad o caso', 'Sector', 'Riesgo orientativo', 'Caso', 'Fuentes públicas']);
    const celda = (valor) => {
      const seguro = /^[\s]*[=+@-]/u.test(valor) || /^[\t\r\n]/u.test(valor) ? `'${valor}` : valor;
      return `"${seguro.replaceAll('"', '""')}"`;
    };
    const contenido = filas.map((fila) => fila.map(celda).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\uFEFF', contenido, '\r\n'], { type: 'text/csv;charset=utf-8' }));
    const enlace = document.createElement('a');
    enlace.href = url;
    enlace.download = 'brechas-uruguay.csv';
    enlace.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  entrada.addEventListener('input', actualizar);
  entrada.addEventListener('search', actualizar);
  limpiar.addEventListener('click', restaurarBusqueda);
  filtros.addEventListener('change', () => {
    actualizar();
    persistirFiltros();
  });
  limpiarFiltros.addEventListener('click', () => {
    restaurarFiltros();
    (selectorAnio?.boton ?? anio).focus();
  });
  document.querySelector('#ver-todos').addEventListener('click', () => {
    entrada.value = '';
    restaurarFiltros();
    entrada.focus();
  });
  descargar.addEventListener('click', descargarCsv);
  window.addEventListener('hashchange', abrirFicha);
  document.querySelector('.search').hidden = false;
  filtros.hidden = false;
  descargar.hidden = false;
  actualizar();
  abrirFicha();
})();
