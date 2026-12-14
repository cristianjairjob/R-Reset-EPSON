# R / Reset — WASTEINKPAD

Interfaz de mantenimiento de Epson sobre EWR 1.6.2. Funciona con el motor real; no hay modo demo automático.

## Descargar Windows x64

Abra **Actions → Build R-Reset Windows → ejecución con marca verde → Artifacts → R-Reset-Windows-x64**. Extraiga todo el ZIP y abra R-Reset.exe. No necesita Python. Mantenga la carpeta engine junto al ejecutable. Para ejecutar de nuevo: Actions → Build R-Reset Windows → Run workflow → main → Run workflow. Cuando se publique un tag, el workflow también publica un ZIP en Releases.

## Uso

Detecte por USB/red o introduzca la IPv4. Seleccione la Epson, consulte estado, serie, firmware, páginas, limpiezas y contadores cuando el modelo los reporte. Los valores desconocidos se muestran como —. La detección y la lectura no escriben. Para reset, realice primero el mantenimiento físico de las almohadillas, simule y confirme. EWR guarda un respaldo completo antes de escribir y verifica los bytes después; la GUI no usa --force-yes. Tras una escritura verificada, apague y encienda la impresora. Para restaurar, seleccione un respaldo JSON EWR completo de la misma serie y modelo; un respaldo sin serie se rechaza por seguridad. La restauración recupera los contadores anteriores y puede reactivar el bloqueo. Los respaldos se guardan en engine/backups o en %LOCALAPPDATA%/EWR/backups. Use el botón de carpeta y exporte los registros para diagnóstico.

Prueba de inyectores: cargue papel. Limpieza normal: consume tinta. Power Cleaning: consume mucha tinta y llena las almohadillas; úsela solo si la normal no resolvió el problema. Se requiere confirmación adicional CARGA. No desconecte durante una operación. El soporte depende del modelo, sus datos y la conexión: EWR puede rechazar acciones o devolver lecturas parciales. No se fuerzan bloqueos de seguridad.

## Compilación

GitHub Actions usa windows-latest, Python 3.12 x64, build.bat y PyInstaller. El .bat detecta python o py -3, crea .venv, instala dependencias, ejecuta pruebas, descarga el motor oficial v1.6.2 y verifica su SHA-256, empaqueta assets y conserva engine externo para datos y respaldos. No se necesita compilar localmente para usar el programa. El EXE no está firmado digitalmente.

Las pruebas automatizadas verifican el adaptador y las reglas de seguridad con resultados simulados, no una impresora real. La disponibilidad de un Artifact confirma la compilación y el smoke test, no la compatibilidad de todas las impresoras.
