# R / Reset — WASTEINKPAD

Frontend independiente del motor oficial [Epson-Waste-Reset v1.6.2](https://github.com/RxNaison/Epson-Waste-Reset/tree/v1.6.2). La GUI no implementa protocolos USB/SNMP, operaciones EEPROM, algoritmos de reset ni simulaciones: todos los resultados, bloqueos, respaldos, planes, comandos y códigos de salida proceden de ewr.exe. La aplicación no promete compatibilidad con modelos no probados.

## Descargar Windows x64

**Actions → Build R-Reset Windows → ejecución verde del commit deseado → Artifacts → R-Reset-Windows-x64**. Extraiga todo el ZIP y abra R-Reset.exe. No necesita Python. Mantenga engine junto al ejecutable. Para activar manualmente: Actions → Build R-Reset Windows → Run workflow → main → Run workflow. Los tags generan ZIP en Releases.

## Interfaz de escritorio

Diseño monocromático con superficies y botones redondeados dibujados mediante Tk Canvas, incluso en estado deshabilitado. La jerarquía de acciones conserva los controles del motor. El área de trabajo se reorganiza en una columna cuando el ancho disponible o la escala DPI lo requieren; toda la página puede desplazarse. Las fuentes instaladas Inter o Segoe UI Variable se priorizan, con Segoe UI y fuentes del sistema como alternativa; los datos usan JetBrains Mono, Cascadia Mono o Consolas. No se distribuyen fuentes ni se añade un motor web. La barra superior conserva el isotipo R y permite activar **Modo ligero**, que desactiva la animación indeterminada y convierte las transiciones hover de los botones en cambios instantáneos; los contadores y el progreso real de EWR permanecen disponibles. El registro muestra un resumen por defecto. Active **Detalle técnico / JSON** para ver los mensajes crudos recientes; **Exportar completo** guarda toda la sesión, sin truncar las líneas largas. El historial completo se conserva temporalmente en disco durante la sesión para reducir memoria. Las listas desplegables y la edición de texto siguen usando controles nativos; los diálogos del sistema conservan su apariencia. No se requieren dependencias visuales adicionales.

## Acciones y parámetros

| Operación | Comando real | GUI |
| --- | --- | --- |
| Detección USB y red | --list | Detectar USB / red |
| Seleccionar interfaz / dirección | --interface n / --ip dirección | Selector; Conectar IP; Avanzado |
| Selección automática nativa en red | --ip auto | Avanzado → ip-auto, responder en Entrada EWR |
| Modelo o alias | --model nombre | Avanzado |
| Estado y contadores/ink | --status | Consultar estado e información |
| Firmware/serie/páginas/limpiezas/errores | --info | Consultar estado e información; Avanzado → info |
| Plan de reset | --dry-run | Simular reset; Avanzado |
| Reset waste | --yes (confirmación), sin modo adicional | Restablecer almohadillas |
| Reset / plan de cartuchos | --cartridge con --yes / --dry-run | Avanzado → reset o dry-run y marcar cartridge |
| Respaldos previos | EWR los guarda antes de escribir cuando su protocolo lo permite | Registro / Carpeta de respaldos |
| Restaurar backup o dump | --restore archivo con --yes o --dry-run | Restaurar respaldo / dump; Avanzado |
| Lectura EEPROM | --dump [--full] | Avanzado → dump |
| Diagnóstico de direcciones | --find-addresses [--full] --yes; texto para limpiezas de panel | Avanzado → find-addresses |
| Buscar clave de lectura | --find-key [--all-keys] | Avanzado → find-key (USB); Detener búsqueda |
| Inyectores normal / alternativo | --nozzle-check [alt] --yes | Prueba de inyectores |
| Limpieza nivel/grupo | --head-clean gentle/normal/medium/strong [--clean-group all/black/color] --yes | Limpieza de cabezal |
| Carga de tinta | --power-clean [--clean-group ...] --yes | Power Cleaning |
| Ruta mantenimiento alternativa | --print-data | Selector Ruta de mantenimiento |
| Ruta experimental no anunciada | --factory-as-print-data | Selector Ruta de mantenimiento; EWR decide |
| Diagnóstico USB | --usb-soft-reset | Avanzado |
| Actualizaciones | --no-update (por defecto); quitar marca permite actualización EWR | Avanzado |
| Confirmación estándar / nativa / forzada | --yes / sin flag / --force-yes | Avanzado: yes / ask / force |
| Protocolo JSON Lines v1 | --json --json-version 1 | Por defecto; registro completo exportable |
| Salida interactiva original | sin --json | Texto / preguntas nativas; Entrada EWR |
| Ayuda | --help | Avanzado → help |
| Restauración de EEPROM completa | --restore-all archivo | Avanzado; no habilitada en release oficial; se muestra su rechazo |

Los alias cortos -s, -l, -y, -c y -h son equivalentes a las opciones largas. El frontend muestra el comando antes de ejecutar. La opción force es de uso excepcional: omite protecciones del motor y exige confirmación escrita; jamás se activa por defecto. Las combinaciones incompatibles se dejan al parser original de EWR. Las funciones de dump, cartridge y búsqueda son USB según EWR. --ip auto y --restore-all requieren entrada nativa; restore-all está compilado fuera de la distribución oficial. La GUI no sustituye dicho motor por una compilación experimental. En modo texto, se muestra el código de salida y el usuario responde a las preguntas originales en Entrada EWR. En modo JSON se conservan los mensajes y el resultado, incluso errores; una línea muy larga puede abreviarse visualmente, pero Exportar guarda la línea completa.

Realice mantenimiento físico de almohadillas antes de resetear; no se retira tinta física con un comando. Power Cleaning y la búsqueda de direcciones consumen tinta. El respaldo y su verificación dependen de las capacidades reales de EWR; no se inventan archivos ni datos. No desconecte la impresora durante escrituras.

## Compilación y comprobaciones

Se conserva build.bat, el icono R, la descarga del motor oficial fijado con SHA-256 y el workflow windows-latest. El EXE no está firmado digitalmente. La compilación ejecuta pruebas unitarias de argumentos, transporte y errores del motor, y el smoke test del EXE abre el EWR real con --help en JSON para verificar sus flags publicados, e inicializa la interfaz sin enviar comandos a una impresora, comprobando el modo ligero, el registro, los bordes de los botones deshabilitados, su activación y las dimensiones de controles esenciales a dos anchos de ventana. Las pruebas unitarias usan fixtures exclusivamente de test, no un motor simulado dentro de la aplicación. No prueban hardware real.

Referencias del motor: [README v1.6.2](https://github.com/RxNaison/Epson-Waste-Reset/blob/v1.6.2/README.md), [parser CLI](https://github.com/RxNaison/Epson-Waste-Reset/blob/v1.6.2/cli/args.cpp), [contrato JSON Lines](https://github.com/RxNaison/Epson-Waste-Reset/blob/v1.6.2/docs/json-output.md).

## Actualizaciones de EWR

Al iniciar se consulta una sola vez la última release estable oficial de GitHub en segundo plano. Timeout de red de 4 segundos y plazo de aviso de 5 segundos. Solo una versión superior a la incluida (1.6.2) muestra una tarjeta descartable con enlace oficial. Sin conexión, errores o versiones iguales/anteriores no se muestra nada. No se descarga ni reemplaza el motor automáticamente; el build sigue fijado a 1.6.2.
