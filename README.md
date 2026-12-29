# DBD Builds Overlay

Overlay para Windows que detecta qué killer elegiste en Dead by Daylight y te muestra la mejor build posible **con las perks que tienes**, junto con los accesorios recomendados.

## Qué hace

- Detecta el killer leyendo la pantalla de Equipamiento.
- Reconoce tus perks por su ícono mientras pasas las páginas de Ventajas.
- Recomienda builds para los 45 killers. Si te falta una perk, usa la alternativa del autor o una de función parecida.
- Muestra combos de accesorios y los mejores en orden.
- **Equipar build**: te guía perk por perk (página, fila y posición). Los clics los haces tú.

## Requisitos

- Windows 10 u 11 con el idioma español o inglés instalado (usa el OCR de Windows)
- Python 3.10 o superior
- Pantalla 16:9 y el juego en ventana sin bordes

## Uso

1. Descarga el repositorio y abre `Abrir builds.bat`. La primera vez instala lo necesario.
2. En el juego, elige un killer y entra a **Equipamiento > Ventajas**.
3. Presiona **F8** para mostrar u ocultar el panel. La tecla se puede cambiar.
4. Pasa todas las páginas de Ventajas una vez, unos 3 segundos en cada una, para que aprenda qué perks tienes.

Si el juego muestra un nombre que no reconoce, elige el killer en la lista y confírmalo: lo recordará.

## Anti-cheat

Solo toma capturas de pantalla cuando el juego está en primer plano. No lee ni modifica la memoria o los archivos del juego, no inyecta nada y no simula clics ni teclas. Aun así, no es una herramienta aprobada por Behaviour Interactive: úsala bajo tu responsabilidad, y de preferencia solo en el lobby.

## Archivos

| Archivo | Función |
|---|---|
| `app.py` | Panel, tecla global y lectura en segundo plano |
| `vision.py` | Captura, OCR y reconocimiento de íconos |
| `recomendador.py` | Elección de la build y reemplazos |
| `guia.py` | Pasos para equipar una build |
| `datos/` | Perks, killers, builds, accesorios e íconos |

## Créditos

- Builds: [Otzdarva](https://otzdarva-builds.com) y [Gaming Toolkits](https://www.gamingtoolkits.com/dead-by-daylight/tools/builds/killer-builds)
- Tierlist y comentarios de accesorios: [Otzdarva](https://otz-addon-tierlist.pages.dev/)
- Nombres y descripciones: [dbd.tricky.lol](https://dbd.tricky.lol)
- Íconos: [Dead by Daylight Wiki](https://deadbydaylight.wiki.gg)

Proyecto de fans sin fines de lucro, sin afiliación con Behaviour Interactive ni con los sitios citados. Dead by Daylight y sus íconos pertenecen a Behaviour Interactive y a sus respectivos dueños.
