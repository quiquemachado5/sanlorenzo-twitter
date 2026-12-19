# San Lorenzo · calendario automático de X

80 celebraciones seleccionadas. Python 3.12, sin dependencias externas. Por defecto solo simula, no publica. Las publicaciones son textos devocionales originales; no se incluyen fotografías sin autorización.

## Instalación
1. Crear un repositorio privado vacío en https://github.com/new, llamado `sanlorenzo-twitter`. Extraer este ZIP y subir todos los archivos, incluida la carpeta oculta `.github`. Con Git desde la carpeta: `git init -b main`, `git add .`, `git commit -m "Calendario inicial"`, `git remote add origin URL_DEL_REPOSITORIO`, `git push -u origin main`.
2. En Actions, ejecutar manualmente `Calendario parroquial`. Sin variables se limita a mostrar las próximas fechas.
3. Crear cuenta gratuita en Buffer y conectar exclusivamente la cuenta @PqSanLorenzo. En Settings > API crear una clave con permisos de lectura de cuenta/canales/publicaciones y escritura de publicaciones.
4. En Settings > Secrets and variables > Actions > Secrets del repositorio crear `BUFFER_API_KEY` con la clave. Nunca introducirla en el código ni compartirla por chat.
5. Obtener el identificador de canal en el explorador API de Buffer: `query { account { organizations { id } } }`, después `query { channels(input: {organizationId: "ID"}) { id name service } }`. También se puede ejecutar `python publicar.py --channels` con la clave en una variable de entorno local. Crear variable de Actions `BUFFER_CHANNEL_ID` con el ID de X. El código exige que el nombre devuelto sea pqsanlorenzo; si Buffer devuelve un nombre visible distinto, verificar identidad antes de adaptar esa comprobación.
6. Revisar calendario y textos. Crear variable `PUBLISH_ENABLED` con valor `true` para activar, y ejecutar manualmente el workflow. Verificar los resultados en la cola de Buffer. Para detener nuevas programaciones cambiarla a `false`; esto NO cancela publicaciones ya programadas en Buffer.

## Operación
Cada día a las 04:17 UTC se buscan los próximos 10 días, se consulta la cola existente y se rellena hasta un máximo de 10 publicaciones, con horas locales 09:00, 12:00, 18:00 y 20:00. No se publica retroactivamente. La ejecución serializada y la comparación de fecha/texto reducen duplicados. Si hay error de red durante una mutación, el proceso falla y la siguiente ejecución consulta la cola antes de intentar de nuevo. Configurar notificaciones de fallos de Actions en GitHub. Revisar también los fallos de entrega en Buffer: este código no verifica la entrega final ni reprograma publicaciones fallidas. El cron puede sufrir retrasos o interrupciones. No se garantiza gratuidad permanente.

## Calendario y excepciones
`python calendario.py 2027` genera el calendario completo; `python -m unittest -v` verifica fechas y consistencia. `celebraciones.json` contiene las 80 entradas. `excepciones.json` admite correcciones por año e ID, por ejemplo `{"2028":{"inmaculada":"2028-12-08","corazon_maria":null}}` (solo ejemplo de formato, no calendario oficial). Null omite la publicación.
Las fechas son de publicación devocional, no un ordo litúrgico completo: las memorias impedidas conservan un texto de recuerdo sin afirmar que sean la liturgia del día. San José, Anunciación, Inmaculada y Natividad de Juan Bautista tienen reglas de traslado aproximadas; comprobar disposiciones particulares de España y Sevilla, precedencias y dispensas extraordinarias. La coincidencia del Inmaculado Corazón con otra memoria y cambios de cultos locales requieren revisión. Corpus sevillano y Rocío siguen fechas tradicionales; no se afirman horarios concretos. Revisar anualmente el calendario CEE y archidiocesano. No hay un verificador remoto automático de dispensas.

Fuentes: https://www.conferenciaepiscopal.es/calendario-jornadas-colectas-iglesia-espana-2027/ ; https://developers.buffer.com/examples/create-scheduled-post.html ; https://developers.buffer.com/guides/posts-and-scheduling.html .

La integración real no se ha probado con credenciales. Las tres variantes de texto alternan cabecera y cierre; la reflexión es estable. No hay generación de IA en ejecución ni uso de API de pago. 
