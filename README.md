# San Lorenzo · calendario y Evangelio diario

Preparación autónoma de las 80 celebraciones seleccionadas y de un Evangelio diario para San Lorenzo, Sevilla. Python 3.12; zona Europe/Madrid; sin IA durante la ejecución.

**Estado: preparación y simulación.** Los workflows no conectan con Buffer ni Twitter, no publican mensajes y no necesitan sus credenciales. El antiguo publicador permanece fuera de la ejecución automática.

## Ver el resultado

- [Estado de la reserva](reserva/estado.json): fechas cubiertas, días seguidos, capítulos, huecos y fecha de auditoría.
- [Ejecuciones automáticas](https://github.com/quiquemachado5/sanlorenzo-twitter/actions/workflows/preparar-publicaciones.yml): abrir una ejecución terminada y descargar **plan-y-tarjetas**. Su archivo `simulacion/index.html` muestra textos, imágenes y horarios sin conexión; `plan.json` conserva el detalle verificable.
- [Calendario de 2027](calendario-2027.json): las 80 entradas y sus traslados. Otros años se recalculan.
- [Reglas y fuentes litúrgicas](docs/reglas-liturgicas.md).
- [Concordancia de numeración bíblica](docs/versificacion.md).

## Cómo se prepara cada día

1. Se comprueba la referencia con instituciones distintas. Sevilla Siempre Adelante tiene preferencia para la frase y foto de la fecha. Dominicos y Lecturas del Día aportan contraste; Vatican News y Opus Dei actúan como respaldo. Dos etiquetas CEE no cuentan como dos instituciones.
2. El calendario anual CEE aporta fecha, lectura y contexto de la misa. Se contrasta antes de aceptarlo. Distingue procesión, Pasión, crismal, Cena del Señor, vigilia y misa del día. Una discrepancia publicada queda registrada.
3. Las referencias aceptadas se guardan en una reserva móvil de **365 días**. Cada intento revisa hoy y mañana y avanza por los huecos futuros. Si una web falla, se conserva lo que ya estaba verificado.
4. Se selecciona una frase literal y breve del Evangelio de Sevilla. Si no está disponible, se usa la edición católica histórica **Torres Amat 1883–1884**, transcrita por Emendatio bajo CC0. Se conservan los **89 capítulos completos** de los cuatro Evangelios. Esta traducción se identifica en los metadatos; no es el texto literal del leccionario español actual.
5. Una concordancia entre numeración Vulgata y moderna controla capítulos, segmentos discontinuos, versículos unidos y límites parciales. No se inventan frases ni se recomponen versículos. Se comprueba el origen de la cita, además de su huella.
6. La foto se valida y guarda con fecha, pasaje, origen, dimensiones y huella. Siempre se genera también una tarjeta propia de 1200×675. Si falla la foto, se usa la tarjeta. La caché permite reutilizar la foto correcta sin Internet y tiene retención y límite de tamaño.
7. El plan combina Evangelio y celebraciones, comprueba identificadores, horarios y zona de Sevilla, y mantiene **280 caracteres como máximo**. El texto público contiene solo encabezado, fecha, cita y referencia bíblica. Añade texto alternativo y una vista HTML autónoma; las fuentes, traducción y créditos se conservan en los metadatos internos.

La estructura habitual es:

```text
📖 EVANGELIO DEL DÍA | DD/MM/AAAA

«Cita literal breve»

Referencia bíblica
```

La hora habitual del Evangelio es 08:00 de Sevilla. La Vigilia Pascual se identifica en los datos y se sitúa a las 21:00; el Sábado Santo no tiene misa diurna. Son horarios editoriales, no anuncios del horario real de cultos.

## Mantenimiento y recuperación

El workflow principal se ejecuta a las **03:43, 05:43, 06:43, 07:43 y 14:43 UTC**, ante cambios de código y tras actualizar el calendario. Las horas sevillanas dependen del horario de verano.

- Ejecuta pruebas, actualiza referencias, completa capítulos y prepara textos, imágenes y vista de siete días.
- Regenera **31 días** en una copia temporal con la red aislada en Linux. Bloquea también sockets y procesos de red desde Python. El informe indica si el aislamiento del sistema operativo se aplicó.
- Audita la reserva completa y guarda JSON, fotos y una copia `.bak` válida de cada almacén. Las escrituras son atómicas. Un archivo dañado se recupera del respaldo; dos copias dañadas producen un error, nunca una reserva vacía falsa.
- Guarda avances con concurrencia única y reintentos, sin forzar main. Conserva los artefactos durante 14 días.

La CEE se revisa semanalmente y se busca la siguiente edición cuando el horizonte la necesita. Una descarga fallida conserva la última edición válida. Las pruebas de los pull requests son de solo lectura.

**Una ejecución verde acredita las comprobaciones necesarias de esa ejecución.** La reserva puede seguir ampliándose y aparecer como `building`; `ready` requiere todos los textos del horizonte. `texts_ready` y `posts_ready` cuentan textos preparados, nunca mensajes enviados. Un fallo de simulación, prueba sin red, salud o persistencia hace fallar el workflow. Las notificaciones dependen de la configuración habitual de GitHub; no se envían correos ni mensajes adicionales.

## Comprobación local

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest -v
python3 precargar_biblia.py --offline
python3 preparar_publicaciones.py --horizon 365 --offline
python3 simular.py --horizon 7
python3 verificar_offline.py --horizon 31 --out simulacion-offline
python3 salud.py
python3 calendario.py 2027
```

El verificador sin conexión trabaja en una copia temporal y no recorta la reserva original. La prueba local con sockets bloqueados no afirma aislamiento Linux salvo que se ejecute en un espacio de red separado con `--require-netns`.

## Calendario y límites

Las 80 entradas son un calendario **editorial y devocional**: una memoria impedida puede conservar un recuerdo sin afirmar que sea la liturgia de la misa del día. Las lecturas se verifican por separado. Se calculan Pascua, Cuaresma, Semana Santa, Pentecostés, Corpus, Adviento y demás fechas móviles.

Para San José, Anunciación, Natividad de san Juan Bautista e Inmaculada, una cabecera oficial anual inequívoca puede confirmar o corregir el cálculo y deja trazabilidad en `fuente_fecha`. Esto permite aplicar una dispensa publicada sin presuponer que se repita todos los años. `excepciones.json` tiene siempre la última prioridad; `null` omite una entrada expresamente. Los identificadores y fechas se validan.

No se ha incorporado la totalidad del calendario propio de cada parroquia de Sevilla ni se puede anticipar una decisión eclesial futura todavía no publicada. Tampoco se determina el horario real de cultos, procesiones o romerías. Las fotografías siguen la autorización indicada por el responsable del proyecto y sus créditos se conservan en los metadatos; no se garantiza detectar fechas impresas dentro de una foto.

La reserva y las tarjetas permiten seguir preparando contenido durante una caída de las webs. No garantizan que GitHub ejecute siempre a una hora exacta, que una futura red social acepte todos los envíos o que las condiciones externas permanezcan gratuitas para siempre. GitHub documenta [retrasos y desactivación por inactividad](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule).

## Procedencia

- [Sevilla Siempre Adelante](https://www.archisevillasiempreadelante.org/).
- [Calendario CEE 2026–2027](https://www.conferenciaepiscopal.es/calendario-liturgico-pastoral-2026-2027/).
- [Jornadas CEE 2027](https://www.conferenciaepiscopal.es/calendario-jornadas-colectas-iglesia-espana-2027/).
- [Torres Amat / Emendatio, CC0](https://emendatio.reverdin.eu/es/bibles/es-torres-amat-1884/).
- La concordancia adaptada de STEP Bible/TVTMS lleva atribución y fuentes en [docs/versificacion.md](docs/versificacion.md).

Las referencias, alternativas y discrepancias permanecen en `reserva/evangelios.json`; la edición nacional conserva también las páginas y cabeceras que dieron origen a cada dato.

