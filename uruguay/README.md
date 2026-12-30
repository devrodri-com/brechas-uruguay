# Brechas Uruguay

Registro editorial de incidentes que afectaron datos personales en Uruguay. Cada ficha enlaza a la fuente pública y distingue el alcance documentado.

- [Sitio publicado](https://brechas-uruguay.pages.dev/)
- [Código del sitio](sitio/)
- [Monitor editorial y sus instrucciones](monitor/LEEME.md)
- [Correcciones](https://brechas-uruguay.pages.dev/#correcciones)

El sitio es estático. Abrí `sitio/index.html` para verlo en local. La fecha de última revisión editorial se actualiza en `sitio/index.html` cuando se revisan las fichas publicadas y sus fuentes. La fecha de la fuente más reciente corresponde al registro.

El monitor consulta seis canales públicos, incluidos comunicados del BCU y resoluciones de la URCDP. Guarda los candidatos y el informe para revisión editorial en una carpeta local. En macOS, podés verificar el monitor con el intérprete del sistema y la suite que usa respuestas de prueba:

```bash
cd monitor
/usr/bin/python3 -B -m unittest discover -v
```

La interfaz reutiliza lógica de búsqueda de [Brechas.es](https://github.com/midudev/brechas.es), de Miguel Ángel Durán. El aviso de licencia MIT se conserva en [sitio/LICENSE.txt](sitio/LICENSE.txt).
