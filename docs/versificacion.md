# Concordancia del respaldo Torres Amat

La edición almacenada conserva su texto y numeración originales. El sistema
traduce las coordenadas de los versículos antes de elegir una frase; nunca
supone que números iguales equivalen siempre al mismo texto.

## Fuentes

- Emendatio, edición Torres Amat 1883–1884, CC0, declara versificación Vulgata:
  https://emendatio.reverdin.eu/es/bibles/es-torres-amat-1884/
- STEP Bible, TVTMS, datos basados en Tyndale House Cambridge, CC BY 4.0:
  https://stepbible.github.io/STEPBible-Data/
  Revisión consultada: `5de0a47f35f0fc13dfe1430d104e5db8a4285f9c`.
  Archivo original:
  https://github.com/STEPBible/STEPBible-Data/blob/5de0a47f35f0fc13dfe1430d104e5db8a4285f9c/Versification/TVTMS%20-%20Translators%20Versification%20Traditions%20with%20Methodology%20for%20Standardisation%20for%20Eng%2BHeb%2BLat%2BGrk%2BOthers%20-%20STEPBible.org%20CC%20BY.txt
- CrossWire JSword, datos de número final de versículo en los sistemas Catholic y
  Vulg. Solo se han utilizado los hechos numéricos, no su implementación:
  https://github.com/crosswire/jsword/blob/master/src/main/java/org/crosswire/jsword/versification/system/SystemCatholic.java
  https://github.com/crosswire/jsword/blob/master/src/main/java/org/crosswire/jsword/versification/system/SystemVulg.java
- Nova Vulgata, Vaticano: cotejo adicional de Juan 11,56–57:
  https://www.vatican.va/archive/bible/nova_vulgata/documents/nova-vulgata_nt_evang-ioannem_lt.html
  Con el capítulo CC0 realmente almacenado:
  https://emendatio.reverdin.eu/api/v1/bibles/es-torres-amat-1884/JHN/11.json

## Reglas adaptadas y comprobadas

| Numeración histórica | Numeración moderna |
| --- | --- |
| Mt 17,14 | Mt 17,14–15 unidos |
| Mt 17,15–26 | Mt 17,16–27 |
| Mc 4,40 | Mc 4,40–41 unidos |
| Mc 8,39 | Mc 9,1 |
| Mc 9,1–49 | Mc 9,2–50 |
| Jn 6,51 y 52 | Dos partes de Jn 6,51 |
| Jn 6,53–72 | Jn 6,52–71 |
| Jn 11,56 en esta transcripción | Jn 11,56–57 unidos |

Las demás coordenadas mantienen el mismo número. Los límites de versículo
señalados como variables por TVTMS se tratan conservadoramente: solo se permite
un versículo situado junto a ese límite si ambos versículos modernos están
completamente incluidos en la lectura. Los límites parciales a/b/c se excluyen;
no se reconstruyen subdivisiones por intuición. También se evitan versículos
que TVTMS identifica como ausentes en ediciones críticas modernas, y Jn 5,3–4
para evitar la ampliación histórica sobre el agua de la piscina.

La aplicación exige la inclusión de todos los versículos modernos de una fusión.
Una lectura que termine en Mc 4,40 no puede utilizar entero el Mc 4,40 de Torres
Amat, porque también contiene el moderno 41. No se concatenan dos textos para
fabricar una cita. Los metadatos guardan el versículo de origen, el esquema de
numeración y su correspondencia moderna para auditarlo.

La adaptación respecto a TVTMS consiste en estas restricciones conservadoras y
en la fusión Jn 11,56–57 de la transcripción concreta, contrastada por separado.
El calendario elige la lectura litúrgica; este módulo solo delimita qué texto
histórico puede citarse dentro de ella. No declara que la traducción histórica
sea idéntica a la traducción moderna del leccionario.

Los 89 capítulos se cotejaron con los conteos de la edición antes de implantar
estas reglas. El manifiesto de precarga comprueba identidad, licencia, números
y huellas del contenido. Una cobertura de caché no acredita por sí sola el
calendario litúrgico ni sustituye la concordancia.

Huella SHA-256 del archivo TVTMS consultado: `c42cdfec1ae82d3e0c7e2f6a89d73bbed28ede4cf3fe18d5582626881e8d5c78`.
