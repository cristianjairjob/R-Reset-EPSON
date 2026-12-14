# R / Reset - EPSON

[![Descargar ZIP para Windows x64](https://img.shields.io/badge/DESCARGAR-ZIP%20WINDOWS%20x64-18181B?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/cristianjairjob/WASTEINKPAD/actions/runs/49226048986/artifacts/16722807024)

**[Descargar R / Reset para Windows x64 (.zip)](https://github.com/cristianjairjob/WASTEINKPAD/actions/runs/49226048986/artifacts/16722807024)** · [Compilación #6 verificada](https://github.com/cristianjairjob/WASTEINKPAD/actions/runs/49226048986)

Paquete correspondiente al commit [Add silent background EWR release check and rounded update notice](https://github.com/cristianjairjob/WASTEINKPAD/commit/04508bb9b7daded007e2bd77e0bf6c4465e3a1bc). GitHub puede solicitar iniciar sesión para descargar el Artifact. Este ZIP tiene retención hasta el 14 de marzo de 2027; después de esa fecha deberá consultarse una compilación disponible en [Actions](https://github.com/cristianjairjob/WASTEINKPAD/actions).

## ¿Qué es R / Reset?

R / Reset es una aplicación de escritorio ligera para Windows x64 que facilita el mantenimiento de impresoras Epson mediante una interfaz gráfica sobre el motor oficial [Epson-Waste-Reset (EWR) 1.6.2](https://github.com/RxNaison/Epson-Waste-Reset/tree/v1.6.2). Su objetivo principal es consultar y restablecer los contadores de tinta residual de las almohadillas o de la caja de mantenimiento, cuando el modelo y el motor admiten esa operación.

Permite detectar impresoras por USB o red, consultar su estado, información y contadores, simular un reset, generar y restaurar respaldos compatibles de EEPROM y solicitar pruebas de inyectores, limpieza de cabezal y Power Cleaning. La disponibilidad de cada operación depende del modelo y de EWR; no se garantiza compatibilidad universal.

La interfaz oscura, redondeada y adaptable incorpora un modo ligero para equipos antiguos, que reduce las animaciones sin eliminar funciones. Al iniciar, consulta en segundo plano si existe una versión estable de EWR más reciente: solo muestra un aviso si encuentra una actualización superior y hay conexión. No sustituye automáticamente el motor.

R / Reset es un frontend independiente, no una herramienta oficial de Epson. No reimplementa protocolos USB/SNMP, operaciones EEPROM ni algoritmos de reset: las operaciones y resultados proceden del motor real ewr.exe.

## Guía de uso

1. **Descargar y extraer.** Descargue el ZIP desde el botón superior, extraiga todos sus archivos en una carpeta local y conserve la carpeta engine junto a R-Reset.exe. No ejecute el programa directamente dentro del ZIP. No necesita instalar Python.
2. **Conectar la impresora.** Encienda la Epson y conéctela mediante USB o a una red accesible desde el computador. Abra R-Reset.exe, pulse **Detectar USB / red** y seleccione la impresora correcta. Si conoce su dirección IP, puede usar **Conectar IP**.
3. **Consultar el estado.** Pulse **Consultar estado e información**. Revise el modelo, los contadores, los límites y los datos disponibles; compruebe que corresponde a la impresora que desea mantener.
4. **Realizar mantenimiento físico.** Si las almohadillas o la caja de mantenimiento requieren servicio, limpie o sustituya los componentes según las instrucciones del fabricante para ese modelo. El reset lógico no extrae tinta residual ni limpia físicamente estos componentes. No reinicie contadores para ocultar una saturación sin atenderla.
5. **Respaldar y simular.** Cuando sea compatible, use **Avanzado → dump** para guardar datos de EEPROM (lectura USB). Pulse **Simular reset** para revisar el plan que devuelve EWR sin ejecutar el restablecimiento. Conserve los respaldos disponibles y revise cualquier error.
6. **Restablecer.** Pulse **Restablecer** únicamente si el modelo admite la operación y se ha realizado el mantenimiento necesario. Lea y confirme la advertencia. No desconecte ni apague la impresora durante la escritura. Siga las instrucciones de EWR y consulte nuevamente el estado para comprobar el resultado.
7. **Mantenimiento de impresión.** Si hay defectos de impresión, use **Prueba inyectores** y, si corresponde, **Limpiar cabezal**. Reserve **Power Cleaning** para los casos indicados por el fabricante: consume más tinta. Estas acciones son independientes del reset de almohadillas.
8. **Registros y respaldos.** Active **Detalle JSON** para consultar respuestas técnicas, use **Exportar completo** para guardar la sesión y **Carpeta de respaldos** para localizar los archivos disponibles. **Restaurar respaldo / dump** escribe datos internos: utilice únicamente un respaldo compatible de la impresora correspondiente.
9. **Modo ligero y actualizaciones.** Active **Modo ligero** si desea reducir las animaciones. Si aparece una actualización de EWR, **Ver release oficial** abre la página del desarrollador; no instala nada automáticamente.

> **Importante:** restablecer un contador no elimina la tinta acumulada. El mantenimiento físico de las almohadillas o de la caja de mantenimiento es indispensable cuando corresponde. No todas las impresoras permiten resetear todos sus contadores mediante EWR.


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
