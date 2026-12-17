# Kafka Legal System — herramientas de la Asamblea Legislativa

Proyecto en desarrollo para facilitar la recopilación y organización de fuentes jurídicas de El Salvador. Esta entrega recupera dos programas utilizados para inventariar decretos de la Asamblea y descargar una selección de documentos.

## Estado y evidencia

En una ejecución realizada por el responsable del proyecto se reportaron 2,405 documentos guardados, 25 existentes verificados y cero errores: 2,430 URL de documentos procesadas. El catálogo incorporado en el descargador contiene 2,490 registros relacionados con esas 2,430 URL distintas. Estos resultados provienen del reporte de consola compartido por el responsable; este repositorio no incluye el registro completo de esa ejecución ni reproduce por sí mismo esa evidencia.

La selección es preliminar y no equivale a todo el universo legislativo ni a un inventario de normas actualmente vigentes. El desarrollo y la ejecución precedieron a esta publicación; el historial de Git comienza cuando se incorporen los archivos al repositorio.

## Requisitos

Python 3.10 o posterior. El descargador se diseñó para Windows y Google Drive para escritorio. Desde CMD o PowerShell, dentro de la carpeta del proyecto:

```powershell
py -m pip install -r requirements.txt
```

## Inventariar decretos

Prueba de dos fichas del año 1974:

```powershell
py extraer_decretos_v2.py --anio 1974 --limite 2 --salida prueba_1974
```

Inventario de todos los años que detecte el portal:

```powershell
py extraer_decretos_v2.py --salida base_decretos
```

El extractor conserva datos en SQLite, exporta CSV y registra incidencias en ejecucion.log. Su opción --descargar permite descargar documentos durante el inventario. Los cambios del sitio pueden requerir ajustar los selectores. Una consulta vacía o fallida debe revisarse; no demuestra ausencia histórica de decretos.

## Descargar la selección histórica

El descargador incluye un PAYLOAD comprimido con la selección usada en la ejecución original. No lee automáticamente la base nueva producida por el extractor. Modificar esa selección requiere adaptar el programa; no debe suponerse que se actualiza al ejecutar el inventario.

Cree previamente la carpeta de destino y compruebe que Drive esté disponible. La ruta predeterminada es H:\Mi unidad\Legislacion_El_Salvador. Primera prueba, hasta 25 documentos pendientes:

```powershell
py descargar_legislacion_windows.py --destino "H:\Mi unidad\Legislacion_El_Salvador"
```

Continuar con todos los pendientes:

```powershell
py descargar_legislacion_windows.py --todos --destino "H:\Mi unidad\Legislacion_El_Salvador"
```

El programa verifica estructura PDF y hashes SHA-256, utiliza archivos temporales, guarda comprobantes JSON, registra descargas y omite documentos existentes cuyo comprobante coincide. Se detiene tras tres errores consecutivos. Los nombres incluyen título, decreto e identificador. No ejecute dos instancias simultáneas.

Drive para escritorio utiliza almacenamiento y caché local. La rutina verifica la copia en la carpeta de destino, pero no confirma su sincronización con la nube. Compruebe el estado de Drive al finalizar. El programa conserva una pausa entre solicitudes y mantiene la verificación HTTPS.

## Alcance de esta publicación

Estos scripts se conservan tal como fueron recuperados. Se comprobó su sintaxis y se verificó el conteo del catálogo incorporado, sin ejecutar en esta revisión una nueva descarga masiva ni una prueba de conexión al portal. No incluye todavía herramientas de la Corte Suprema, alertas de WhatsApp, clasificación reproducible ni verificación jurídica de vigencia.

Fuente: https://www.asamblea.gob.sv/leyes-y-decretos/decretos-por-anios

No se atribuye afiliación institucional ni se concede mediante esta publicación una licencia sobre los documentos de la fuente. La elección de licencia para el código queda pendiente del titular.
