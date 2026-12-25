# Manual operativo — Adaptia Jobs

La revisión v6 incorpora un panel privado para el operador. La guía de uso detallada está en [PANEL_CONTROL.md](PANEL_CONTROL.md):
añadir clientes/perfiles, revisar cargos afines, repartir cupos, guardar, programar y copiar resultados para WhatsApp.
El acceso real requiere configurar inicio de sesión más adelante; la demostración usa datos ficticios.
Las claves y accesos (qué es cada una, dónde se guardan y cómo se entregan al propietario) están en
[Credenciales y accesos](CREDENCIALES_Y_ACCESOS.md); la guía no contiene valores privados.

Cada perfil tiene su «Meta diaria» (cuántas vacantes al día recibe; 10 por defecto). **Desde el 1 dic ya no hay un
«cupo diario» que ajustar:** lo pedido del día es la suma de las metas, y crear o editar un cliente nunca falla por un
cupo lleno (el sistema prepara hasta 600 vacantes al día entre todos; solo si las metas de los clientes pasan de ahí
pide bajarlas). **Cada persona recibe su meta al día, no más**, aunque la búsqueda corra varias veces: lo que sobra
queda para mañana. El cupo de cada cargo es la suma de las metas de sus perfiles. Un cliente marcado «Comunidad»
(grupo de WhatsApp) recibe después de los clientes reales, hasta su meta. Los filtros pertenecen a cada perfil y pueden producir cantidades diferentes por cliente.
(1 dic, P-21.41) La edición de un perfil ya no muestra la estimación de vacantes ni «Buscar en internet ahora». En
«Cargos y metas», si un cargo tiene algo que mejorar, su tarjeta muestra un triángulo ámbar. En cada perfil se puede elegir el margen de años (±3 o ±4;
con 5 años o más no llegan vacantes junior ni de prácticas, y con 2 o menos no se filtra la experiencia), añadir
«Prioridades» (sectores y palabras preferidas que solo ordenan) y reglas en «Este perfil NO acepta…» (salario menor
en cualquier moneda, con un margen del 10 %; palabras o tipo de contrato). **Desde el 16 nov solo la ubicación y el
idioma del aviso descartan.** Años, inglés, restricciones y antigüedad ordenan: primero llegan las que encajan en todo, y
las demás después, con una etiqueta gris de lo que no cumplen («Pide 7 años de experiencia», «Salario menor al que pide»).

**¿Dónde trabajaría? (16 nov, contrato v30).** Cada perfil tiene filas «Ciudades · Países · modalidades»; la primera es
donde vive (cualquier país). «Añadir otra ubicación» suma, por ejemplo, Chicago en híbrido o presencial, o EE. UU. en
remoto para quien tiene permiso de trabajo allí. Una vacante sirve si alguna fila la acepta: remota abierta a uno de
sus países, o híbrida o presencial con oficina en uno de sus países o ciudades (la ciudad basta aunque el país no esté
en la fila). Las filas reemplazan «También se mudaría a…», las casillas de países y «Puede trabajar legalmente en…».
Los perfiles anteriores se muestran ya convertidos en filas y reciben lo mismo que antes. El horario aceptado va
plegado debajo de las filas (una remota que solo pide horario le llega si cruza esa zona). El formulario pone el
nombre y el WhatsApp lado a lado (con la bandera del país según el prefijo), «Inglés requerido» solo aparece si acepta
avisos en inglés y ya no hay casillas de «admitir no informado» (desde el 16 nov esos datos no descartan). El
WhatsApp se guarda sin hacer esperar: si falla, el panel lo avisa. En «Por confirmar» se pueden añadir varias
etiquetas a una vacante. La búsqueda nocturna también busca en las ciudades de las filas. En cada cargo, «Funciones del cargo» (con «Proponer funciones») permite reconocer vacantes
con otro título: si su descripción menciona varias de esas funciones, aparecen en «Por confirmar» como «Coincide por
funciones». Al aprobarlas, el título queda aprendido y desde la búsqueda siguiente entra solo.

**Resumen por cliente.** En el bloque verde «Clientes» cada cliente tiene su tarjeta: recibidas hoy de su meta del
día (la barra se pone ámbar si no llega a la mitad) y cuántas tiene por confirmar. Los que van peor salen primero y
«Comunidad» al final. Con 9 clientes o más el bloque de clientes ocupa más ancho y sus tarjetas van en tres columnas
(las otras cifras quedan en dos columnas a la derecha). Antes de la búsqueda del día muestran la anterior y lo dicen;
si la última búsqueda falló, un aviso arriba lo dice con enlace a Historial. Al pulsar un cliente se abre su detalle
en dos paneles: a la izquierda sus últimos 7 días, sus perfiles, lo que más corta en su cargo, «Editar perfil», «Ver
sus vacantes» y «Descargar su CSV de hoy»; a la derecha sus «por confirmar» para decidir ahí mismo («Sí, sirve» usa
el país sugerido; si no hay sugerencia, «Elegir país en Por confirmar»).

**Formulario más fácil (17 nov).** En «¿Dónde trabajaría?» elige primero el país; al escribir la ciudad verás
sugerencias de ese país. Las zonas horarias dicen cuántas horas de diferencia hay con donde vive. Los años de
experiencia se eligen de una lista. Al crear un cargo, «Buscar denominaciones afines» muestra fichas: toca las que
sirvan, o «Añadir todas».

**Tu día en el Resumen (17 nov).** Arriba están los 3 pasos de cada mañana: 1) revisa las dudosas en «Por confirmar»,
2) envía los mensajes y 3) ajusta clientes y cargos solo cuando haga falta. El paso que tiene algo pendiente se ve
resaltado. «Metas del día» (antes «Cupo diario») dice cuántas vacantes recibieron hoy los clientes de lo pedido (la
suma de las metas), por ejemplo «84 de 130 recibidas hoy de lo pedido»; en cada cliente, «7 de 10» son las recibidas
hoy de su meta. Un cliente está **«bajo su meta»** si hoy recibió menos que su meta: es la misma regla en el Resumen, en
su detalle y en «Buscar ahora». Al revés, la marca verde **«Le llega bien»** (1 dic) sale en el perfil que llegó a su
meta 6 o más de sus últimos 7 días con búsqueda; en el Resumen y en Clientes, solo si todos los perfiles del cliente
cumplen, y nunca el mismo día que «bajo su meta». La tarjeta **«Vacantes»** dice cuántas **llegaron hoy** a tus
clientes de la meta del día (por ejemplo «108 / 140»); debajo, en pequeño, cuántas eligió la búsqueda por cargo. «3 listas para enviar por WhatsApp» son las vacantes de su mensaje de hoy aún sin
enviar. «Historial» es lo que antes se llamaba «Actividad»; su columna «Hoy / su meta (máx. 10)» es el umbral de los
avisos al operador.

**Copiar a WhatsApp por partes (18 nov).** En Vacantes, escribe en «Cuántas» el número de vacantes y pulsa «Copiar
WhatsApp». Van 2 por empresa como máximo (cámbialo en «Máx. por empresa»); las demás se mencionan con «Tengo N
más…» y el mensaje te dice cuántas van y por qué faltan («Van 6 de 20: 14 fuera por máximo de 2 por empresa»). Si
eliges más de 10, el mensaje sale en partes de 10: copia y pega una parte, y vuelve por la siguiente.

**Mensaje de otro día y número de cada vacante (22 nov, contrato v48; 1 dic, P-21.40).** En el Resumen, abre un
cliente: en «Últimos 7 días», **pulsa la barra de un día** y se copia de una vez su mensaje de WhatsApp con las vacantes
de ese día; pégalo en WhatsApp. Si es de un día anterior, el panel comprueba antes que sus enlaces sigan abiertos (unos
segundos) y quita las que cerraron. Copiar no envía nada ni lo marca como enviado. En Vacantes también puedes elegir
cualquier día en el calendario y pulsar «Copiar WhatsApp». Cada vacante lleva su número entre paréntesis, por ejemplo
«(ID 1234)»: es el mismo en el panel, en «Por confirmar» y en la columna «numero» del CSV, para que tú y el cliente
puedan nombrarla. En Supabase es la columna `numero` de la tabla `catalogo_vacantes`; la ficha de cada vacante muestra
además su llave (`id`, 16 letras y números) con el botón «Copiar id», que la encuentra en cualquier tabla.

**Resumen y Vacantes (1 dic, P-21.40).** Junto a «Buscar ahora» está también «Mandarme todos a mi WhatsApp» (el mismo
de Mensajes; «Mi número» se guarda en Mensajes). En Vacantes todo va en una tarjeta: el cliente, cuántas hay para
enviar, «Copiar WhatsApp», la búsqueda, el calendario y un botón pequeño «Descargar CSV» que abre sus opciones (fecha,
clientes, toda la base). Ya no hay «Recargar lista»: la lista se vuelve a leer sola mientras alguna vacante está
«Comprobando el enlace…» y al volver a la pestaña del panel.

**Aplicar cambios (26 nov, contrato v49; antes «Confirmar y aplicar», v43).** Es el único botón: «Guardar borrador»
se retiró y el botón de los formularios de cliente y de cargo aplica de verdad. **Desde el 1 dic (P-21.41)** todo lo
demás también se aplica solo al hacerlo: archivar, reactivar o eliminar un cliente o un cargo, arrastrar un cargo a
«Archivados» e importar clientes. Ya no hay que pulsar «Aplicar cambios» arriba. Ese botón solo aparece si algo no se
pudo dejar en uso; el motivo se lee debajo. Si otra persona cambió la configuración al mismo tiempo, el cambio no se
guarda y el aviso trae «Recargar». En el detalle de cada cliente hay un
«Buscar ahora» solo para sus perfiles.

**Cómo rige (18 nov, contrato v43).** Un solo botón: la configuración vale desde la próxima búsqueda, aunque
sea dentro de unos minutos. Si la cambias mientras una búsqueda corre, esa búsqueda reparte con la nueva y no se
detiene. Si la cambias después de que se armó el lote del día, la próxima búsqueda de cada hora completa lo que falte.
Comunidad recibe después de los clientes reales y solo hasta su meta. Una vacante que sirve a dos cargos les llega a
los perfiles de los dos.

**Portales de empresas comprobados (18 nov, contrato v42).** Una vacante que el portal de empleo de la propia empresa
(Greenhouse, Lever, Ashby…) muestra hoy cuenta como comprobada por 24 horas, igual que las de Indeed vistas hoy. Las de
Computrabajo y Get on Board se siguen comprobando una por una.

**Búsqueda por persona (17 nov, contrato v40).** El sistema lee las filas de «¿Dónde trabajaría?» de cada perfil y
busca en esos países, ciudades y regiones, para cualquier cargo. Quien va corto, o vive donde solo hay LinkedIn e
Indeed, recibe más búsquedas. En Historial → «Cobertura por persona», la columna «Búsquedas hoy» dice cuántas se
hicieron para cada una. Las regiones se editan en `datos/regiones_busqueda.yaml`.

**Ciudades de todo el mundo (17 nov, contrato v38).** Una vacante en «Chicago», «Toronto» o «New York, NY 10001»
cuenta como de EE. UU. o Canadá aunque el aviso no lo diga. Si en «¿Dónde trabajaría?» pones una ciudad, también
llegan las de sus alrededores (hasta 50 km). Los nombres que existen en varios países sin una ciudad claramente más
grande («Cambridge», «Richmond») no se adivinan. Para un apodo que falte (como «NYC»), añádelo en
`datos/alias_lugares.yaml`.

**Cobertura por persona (17 nov, contrato v37).** En Historial verás, para cada persona, si hoy llegó a 5, en
cuántos de sus últimos días lo logró, cuántas vacantes tiene listas y por qué le faltan. «Aún sin datos» quiere decir
que todavía hay pocas búsquedas con ese perfil. Quien queda corto tiene turno primero en la búsqueda siguiente. Si un
cargo tiene el triángulo ámbar en «Cargos y metas», tócalo: dice qué hacer para que le lleguen más vacantes (por
ejemplo, «Buscar denominaciones afines» si solo se busca con su propio nombre).

**Panel (17 nov).** El Resumen muestra arriba las metas del día (dona), vacantes, «por confirmar» y mensajes, después
Actividad y al final a todos los clientes a lo ancho; toca un cliente para ver su detalle. En Cargos y metas los archivados se reactivan desde sus fichas. En Clientes, toca cualquier
parte de la tarjeta para editarla. Al crear un cliente o añadirle un perfil, el cargo no viene elegido: elígelo tú. Si pulsas «Cancelar» con cambios, el panel pregunta antes de descartarlos (cerrar con la X o con Escape los guarda para recuperarlos). Los mensajes se ven como un chat (desde el 1 dic). Si deshaces un cambio, el panel ya no pide guardar.

**Formulario del cliente (16 nov, contrato v35).** El WhatsApp se llena en una fila: elige el país en la lista y
escribe solo el número. En «Otras zonas horarias en las que puede trabajar» añade las zonas que acepta (por ejemplo
«UTC−5 · Bogotá, Lima, Nueva York»). En «Este perfil NO acepta…», «Otra…» deja escribir cualquier cosa que no esté en
las opciones; como las demás, no descarta: esas vacantes llegan después, con una etiqueta.

**«Por confirmar» rápido (16 nov, contrato v34).** Cada noche se guarda un resumen corto de cada vacante pendiente y
la pantalla solo lee eso, así que cambiar de página es inmediato. Cada vacante muestra ubicación, modalidad, salario,
publicación e idioma, como en «Vacantes», y los países que leyó el sistema como etiquetas. «Para» queda fijo a la
izquierda y dice cuántas tiene cada cliente. Los avisos de LinkedIn conservan saltos de línea, viñetas y negritas.
Después de fusionar este cambio, corre una vez «Preparar Supabase» en GitHub (añade una columna); mientras tanto todo
funciona como antes.

**Vacantes y «Por confirmar» (16 nov, contrato v29).** Las dos pantallas muestran la lista a la izquierda y el aviso
completo a la derecha (datos, etiquetas, por qué coincide y la descripción con su formato), como en LinkedIn. Con ↑/↓
se cambia de vacante; la dirección recuerda la que estaba abierta. En el celular se toca una vacante y su ficha ocupa
la pantalla, con «Volver a la lista». En Vacantes, «Oportunidades para» y el CSV van arriba, lado a lado. «Por
confirmar» muestra todas las pendientes por páginas de 25, con el total real, el filtro «Para» por cliente y la marca
«Más útil hoy» en las 10 que más ayudan; después de decidir pasa sola a la siguiente.

**Cargos y metas (16 nov; 1 dic, P-21.41).** «Añadir cargo» es el botón principal. Los cargos activos van en tres
columnas, ordenados de mayor a menor meta. Cada tarjeta muestra el cargo, cuántos clientes lo tienen, «Editar»,
«Archivar» y sus tres cifras: «Meta del día», «Llegaron hoy» y «Para mañana» (vacantes guardadas sin entregar). Si hay
una recomendación real, aparece un triángulo ámbar. Tócalo para leerla: faltan vacantes para mañana, el cargo solo se
busca con su nombre o ningún cliente lo tiene. La cuarta columna es
«Archivados»: se archiva arrastrando un cargo ahí o con su botón, y desde ahí se reactiva. Un cargo archivado también
aparece al editar un perfil y se reactiva solo al guardarlo. Arriba de los cargos se lee «Lo pedido hoy» (la suma de
las metas; ya no hay un número que escribir). Arriba, junto a los botones, se lee si la configuración está «Lista: se usa
desde la búsqueda de mañana», «En uso desde el …» o si hay cambios sin guardar o sin programar. «Cerrar sesión» está
junto al botón de tema.

**Importar clientes.** En «Clientes», «Importar clientes» sube un CSV con una fila por perfil (hay una plantilla con
todas las columnas). Antes de guardar muestra una vista previa con los errores de cada fila; nada se guarda hasta
pulsar «Importar». Quien ya está en el panel (mismo nombre, o el de la columna `nombre_anterior` si se le cambia
el nombre) se actualiza: conserva lo que ya recibió y no se le repiten vacantes. Si el cargo ya existe, `nombres_del_cargo` y
`funciones_del_cargo` le **añaden** nombres y funciones, sin quitar ninguno. Se elige qué hacer con los clientes que no están en el archivo: mantenerlos, archivarlos o borrarlos del todo
(escribiendo BORRAR). Los clientes importados quedan igual que si se hubieran creado a mano: se editan, se archivan y
quedan en uso al importarlos (1 dic, P-21.41): la próxima búsqueda (la manual, la de las 8:30 o la de cada hora) ya los
usa, y lo que ya se entregó hoy no cambia. El cliente marcado «Comunidad» lleva una etiqueta discreta junto a su
nombre. **Eliminar un cliente (1 dic, P-21.41):** el ícono de papelera de su tarjeta (o «Eliminar definitivamente» en
los archivados) abre una confirmación de un clic, sin archivarlo antes ni escribir BORRAR. Borrar quita al cliente, sus
perfiles, su WhatsApp y sus mensajes preparados; las vacantes que ya recibió y las versiones ya programadas se
conservan en el historial.

**Modo oscuro.** El panel sigue el modo claro u oscuro del computador. El botón con el sol o la luna (arriba a la
derecha, en todas las secciones) lo fija y queda recordado en ese navegador. Si Adaptia integra el panel, puede abrirlo
directamente en un modo con `?tema=oscuro` o `?tema=claro` al final de la dirección; eso no cambia lo que cada persona
eligió con el botón.
Si a una persona le faltan vacantes para llegar a 5, pueden aparecer **posts de LinkedIn** de quien está contratando su cargo, con la etiqueta «Post» (en el panel) o «📣 Post» (en WhatsApp): no tienen formulario de postulación, se contacta a quien publicó por mensaje o por el correo que deja. Van siempre al final y nunca reemplazan vacantes formales.

**«Revisar con Claude» (1 clic, P-21.30; resuelve todo desde el 1 dic).** En «Por confirmar», el botón «Revisar con
Claude» le pide a tu propio Claude (tu suscripción, configurada una vez en el traspaso) que revise las pendientes. Tarda
un par de minutos: Claude lee cada aviso con las mismas reglas que tú (lugar, idioma, funciones, otro oficio) y **deja la
bandeja vacía**: reparte a tus clientes las que sirven (hasta la meta del día de cada uno, sin repetir) y descarta las
que no. Si no puede probar con el texto que una vacante sirve, no la manda a ningún cliente. Claude no ve nombres,
correos ni teléfonos de tus clientes (solo «P01: Product Designer, vive en Colombia, remoto, español»). Al terminar, el
panel dice cuántas resolvió. Lo que resolvió cuenta como si lo hubieras decidido tú y queda anotado «Claude (Andrés)».
**Consumo:** revisa hasta 80 pendientes con el modelo Sonnet, ≈ 1,5 minutos; se puede pedir **como máximo 2 veces al
día**, y el panel te dice cuántas llevas.

**Por confirmar (un par de minutos al día).** Algunas vacantes le servirían a un cliente, pero el aviso no dice con claridad desde qué país se puede postular. En «Por confirmar» aparecen como mucho 10 al día, primero las que ayudan a clientes que hoy no llegan a su meta (o a 10, si su meta es mayor). Lee la frase resaltada, revisa el país sugerido y pulsa «Sirve para…», «Solo para otro país», «No sirve» o «Saltar» (o las teclas 1–4). Las que confirmes llegan ese mismo día a sus clientes. Si varias tienen la misma ubicación, marca «Aplicar a las … con esta misma ubicación»: desde la noche siguiente esa ubicación se resuelve sola. Si un día no revisas, no pasa nada: esas vacantes simplemente no se entregan. El sistema aprende solo de tus decisiones: cuando dos o más coinciden en un lugar (por ejemplo, dos pueblos de «Sant Cugat»), crea una regla y la próxima vez lo resuelve sin preguntarte. Las ves y puedes desactivarlas en «Historial → Reglas de ubicación». Para revisar muchas de una vez, usa «Descargar todas (CSV)», llena las columnas «decision» (sirve, otro país, no sirve o saltar) y «pais», y pulsa «Subir revisión». **Cómo decidir rápido:** responde una sola pregunta: ¿puede postularse alguien desde el país de alguno de tus clientes? Cada vacante trae ya la respuesta sugerida y por qué («Solo menciona EE. UU. (Salem, OR)», «Menciona Colombia», «El aviso no dice desde qué país»). En pantalla pulsa «Aceptar sugerencia» (o Enter). En el CSV, la columna «decision» viene llena: corrige solo lo que veas mal, lee las filas con «decision» vacía (las de verdad dudosas, al final) y sube el archivo. Para una vacante abierta a varios países, elige en «País» una región («LATAM», «Sudamérica, Centroamérica y México», «LATAM y España»…); en el CSV puedes escribir lo mismo. **Descargar la base:** en «Vacantes», «Descargar CSV», en Vacantes, baja las vacantes con las columnas y el formato del contrato de datos v1 (listas separadas por «|», idiomas como «en:B2:1»), sin las que tienen el país sin confirmar ni las descartadas; trae también las vacantes asignadas que no estaban en la base de entregas, como las rescatadas. Se elige la fecha (hoy por defecto) o «Toda la base», y «Todos los clientes» o un cliente: el general trae una fila por vacante y el de un cliente solo lo que el panel le asignó, así que una vacante dada a dos clientes sale en el archivo de cada uno. El aviso del panel dice cuántas vacantes trae y cuántas quedaron fuera y por qué (posts, país sin confirmar, sin enlace comprobado); se queda a la vista hasta la siguiente descarga. «Todos los enlaces» baja aparte un archivo sencillo (título, empresa, enlace y estado) con todo lo asignado, con los posts y las dudosas marcadas. Las descripciones conservan sus saltos de línea: ábrelo con Google Sheets o en Excel con Datos → Desde texto/CSV, para que cada vacante quede en una sola fila. **Depurar toda la base antes de entregarla:** en «Por confirmar» pulsa «Cargar todas las dudosas de la base». Aparecen todas las vacantes con país sin confirmar, también las que hoy no le sirven a ningún cliente. Decide en pantalla o con el CSV. Cada decisión cambia la base al momento y ninguna búsqueda la deshace. Al terminar, ejecuta en GitHub «Revisar y limpiar vacantes fuera del objetivo»: lo que marcaste «otro país» o «no sirve» sale para borrar de `ofertas` con el motivo «descartada por el operador». Revisa el listado y vuelve a ejecutarlo con «aplicar» y la huella.

Nada se envía solo. Cada mañana, en «Mensajes», cada cliente con WhatsApp y aceptación tiene su mensaje listo: «Abrir en WhatsApp» abre su chat con el texto escrito para revisarlo y enviarlo. No hay seguimiento de postulaciones.

**Mensajes (16 nov, contrato v31).** Cada mensaje lleva hasta 10 vacantes, con máximo 2 de la misma empresa, y si
quedan más dice «Tengo N vacantes más para ti; si quieres, te las paso». Solo entran enlaces comprobados en las
últimas 24 horas. Escribe tu número en «Mi número» y pulsa «Mandarme todos a mi WhatsApp»: se abre tu propio chat
con un solo mensaje listo, con un enlace corto por cliente (desde el 18 nov, contrato v46). Lo envías y, desde el
teléfono, tocas cada enlace: se abre el chat del cliente con su mensaje y lo envías. Los enlaces valen solo ese día y
mientras el mensaje no esté enviado. Cada mensaje dice cuántas vacantes son de hoy y cuántas de días anteriores. Arriba,
«Enviados hoy» dice cuántos llevas.

**Mensajes como un chat y plantilla (1 dic).** A la izquierda está la lista de personas con su nombre, su cargo, el
estado y un botón para copiar su mensaje. Toca a una persona y su mensaje aparece a la derecha (en el celular ocupa la
pantalla; «Volver a la lista» regresa). Ahí puedes corregir el texto, copiarlo, «Abrir en WhatsApp» y, al enviarlo,
«Marcar como enviado». Un mensaje enviado ya no se puede abrir ni copiar otra vez, para no mandarlo dos veces; si te
equivocaste, pulsa «No lo envié» (y «Recuperar» devuelve uno descartado). **«Editar plantilla»** cambia cómo se escriben los mensajes: las palabras entre
llaves se llenan solas ({nombre}, {cargo}, {cantidad}, {vacantes}…; toca una para ponerla donde está el cursor).
{vacantes} es obligatoria porque lleva la lista y los enlaces. A la derecha ves cómo queda con un ejemplo. Al guardar,
si ya hay mensajes de hoy, el panel pregunta: «Aplicar a los de hoy» cambia los que todavía no abriste, enviaste ni
editaste; «Solo a los siguientes» deja los de hoy como están. «Usar la de siempre» vuelve al mensaje original. La sesión del panel ya no se cierra cada hora: se renueva sola hasta
«Cerrar sesión» o 30 días sin entrar. En «Historial», el embudo de cada cargo dice en qué etapa se pierden más vacantes
y «Qué hacer».

Los apartados siguientes describen también el scraper heredado y sus consultas técnicas en Supabase. **Con panel activo,
los cargos son configurables y role_id adopta cargo:<UUID>; no hay que buscar siempre role_id=qa.** Las vistas antiguas
no calculan los filtros privados del panel; consultar las asignaciones desde la nueva interfaz.

## 1. Dónde consultar resultados

En Supabase, abrir el proyecto correcto y el esquema `public`. En Table Editor pueden verse tablas y vistas;
SQL Editor permite consultar las vistas si no aparecen en el listado. No compartir claves administrativas.

| Objeto | Uso |
|---|---|
| `catalogo_vacantes` | Registro principal por oportunidad, descripción, tiempos y verificación |
| `entregas_diarias` | Selección histórica por fecha y rol, sin contar cada enlace como otra vacante |
| `seleccion_estado_actual` | Selección cruzada con catálogo, afinidad y enlace vigentes; `estado_actual=lista` es la consulta operativa |
| `resumen_entregas_actual` | Seleccionadas, listas ahora, pendientes, retiradas y afinidad por revisar, agrupadas por fecha y rol |
| `ofertas` | Una fila operativa por vacante reconocida tras SQL 005, con los enlaces alternativos asociados |
| `ofertas_enlaces_historicos` | Copias anteriores por URL conservadas íntegramente, con referencia al registro principal |
| `entrega_de_hoy` | Última fecha existente en el histórico v1; puede corresponder a un día anterior |
| `estado_operativo` | Tareas administrativas pendientes y recuperación; no es un listado para clientes |
| `apify_reservas` | Reservas duraderas del presupuesto de Apify; no borrar para liberar crédito |
| `adaptia_migraciones` | Versiones SQL instaladas; uso administrativo |

Para QA, filtrar `role_id=qa` en la selección o `search_tag=QA` en el histórico. Sus títulos también pueden ser
Tester, SDET o variantes pertinentes. Dos enlaces de la misma vacante se asocian a una sola fila. SQL 005 archiva las copias antiguas sin perder sus datos
y evita que un reintento las recree. Las filas con vínculo ambiguo se conservan y se informan como sin identificar;
no se eliminan por compartir título. Consultar [Identidad v5](CONTRATO_DATOS_v5.md).

## 2. Estados, fechas y límites

`ofertas.status=active` es histórico. En el catálogo, `active` tampoco certifica disponibilidad por sí solo.
La vista actual exige catálogo activo, perfil correspondiente y enlace de esa ficha comprobado hace menos de seis
horas. `closed` significa cierre observado; `archived` puede ser antigüedad, calidad u otra retirada. `por_verificar`
indica falta de evidencia vigente; `fuera_de_perfil` indica que la clasificación actual no corresponde al rol;
`afinidad_por_confirmar` requiere la siguiente actualización de clasificación.

Los bloqueos, CAPTCHA o respuestas incompletas quedan pendientes y se reintentan automáticamente dentro del
presupuesto. No requieren configurar una contraseña por vacante. Cierres, enlaces rotos y otras causas de rechazo
se apartan conservando sus referencias. No se comprueba una postulación completa ni se autentica a toda empresa.

Publicación, primera detección, última observación y comprobación del enlace son momentos distintos. Detectada hoy
no significa publicada hoy. Las horas terminadas en Z se expresan en UTC; Colombia está cinco horas atrás.

Mientras no exista una versión vigente del panel, la meta heredada es veinte nuevas por cada uno de seis roles: Product Designer, UX/UI Designer, Product Owner,
Product Manager, AI Engineer y QA. Las capturas horarias no crean otro lote ni reponen automáticamente cierres del
histórico. La cifra seleccionada no equivale a oportunidades disponibles ahora. Un déficit debe mostrarse, no
rellenarse con repeticiones, pendientes o cargos ajenos. Las ubicaciones con confianza baja quedan fuera de nuevas
entregas hasta confirmarse; una etiqueta remota no acredita que se pueda aplicar desde cualquier país. Se conservan variantes pertinentes del mapa de cargos.

En el modo heredado la cobertura es LATAM y España; con el panel, también los países que necesitan los perfiles (residencia, mudanza, permiso y ciudades, contratos v23–v24). Siempre solo vacantes escritas en español o inglés. Desde el 12 de noviembre, Brasil solo cuenta dentro de remotas abiertas a varios países: no llegan vacantes en portugués ni locales, híbridas o remotas solo para Brasil (contrato v12). Entre ofertas pertinentes se priorizan las remotas que permitan trabajar
desde esa cobertura, incluidas las mundiales. Las presenciales e híbridas necesitan una ubicación local identificada;
las remotas limitadas a países ajenos se excluyen. País desconocido, simple coincidencia horaria o texto comercial
sobre un equipo global no son prueba de elegibilidad. Si falta evidencia, no se completa la meta con ese aviso.
La sede de la empresa puede estar en otro país si el puesto permite realmente trabajar desde la cobertura.
Las fichas externas pueden contener errores: estas reglas no equivalen a una garantía absoluta sobre cada anuncio.

## 3. Ejecuciones y horarios

En GitHub → Actions se revisan Bodega nocturna, Captura horaria, Preparar Supabase, Búsqueda profunda, Diagnóstico
y Pruebas. La búsqueda diaria solicita inicio a las 6:30 a. m. Colombia (segunda pasada 8:30; respaldos 7:15, 7:50 y 9:30 si GitHub se salta un horario) y la captura al minuto 23 de cada hora. GitHub puede
retrasar o saltar horarios; comprobar que la tarea se ejecutó y terminó, no solo que el código fue fusionado.

La captura horaria no consume Apify. La búsqueda nocturna y la profunda pueden usarlo con presupuesto compartido de
hasta USD 5/mes para este programa. Revisar el gasto global de la cuenta, que puede incluir otros trabajos.
P-21.38 (plan gratis): lo del día se reparte solo con lo que queda del mes (nunca se pasa de USD 5) y va primero a
seguir a los reclutadores en español del registro privado. Para descubrir reclutadores nuevos hay una búsqueda única,
a mano, **Semilla de reclutadores** (ya se hizo el 1 dic: 30 reclutadores; como mucho USD 1,5; se puede
repetir una vez al mes, desde el 21 dic): ver
[SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#semilla-de-reclutadores).
Las fuentes y variantes rotan; no se recorren todos los títulos de todos los países en cada ejecución.

### La búsqueda a su hora: el «Reloj» (contrato v51, 27 nov)

- Desde el 17 nov GitHub lanza sus horarios con muchas horas de retraso: la búsqueda de las 6:30 a. m. arrancaba por
  la tarde. El «Reloj» la pide a su hora desde dentro de GitHub, sin servicios externos, y también la captura de cada
  hora. Se activa una vez: [ACTIVAR_RELOJ.md](ACTIVAR_RELOJ.md).
- Si una búsqueda falla, el Reloj no la repite sola: se revisa y se usa «Buscar ahora».
- El reporte de cada búsqueda dice ahora por qué no respondió un portal y cuántos enlaces se comprobaron de verdad en
  toda la corrida, por sitio. El embudo por cargo separa español e inglés.

### Vacantes en español (contrato v50, 26 nov)

- Quien acepta español (solo o junto con inglés) recibe búsquedas con los nombres en español de su cargo.
- Los nombres en español que conocemos de cada cargo **se usan solos**: no hay que añadirlos. En el diálogo del cargo
  aparecen en «En español, se usan solos»; toca uno para dejar de usarlo (pasa a «Excluir estos términos»).
  Si las funciones del aviso no acompañan, la vacante va al final con «Funciones por confirmar» o a «Por confirmar».
- Los avisos en español casi siempre son de un solo país: a cada persona le sirven los de su país y los que dicen que
  aceptan su país, LATAM o todo el mundo. Un cargo en un país da de 2 a 4 vacantes nuevas en español al día.
- En el reporte de cada búsqueda, `embudo_idioma` dice cuántas vacantes en español hay guardadas y cuántas tienen el
  enlace comprobado.
- Portales locales en español además de Computrabajo: Elempleo y Magneto (Colombia), Hireline (México y Colombia) y,
  desde v50, Bumeran (Argentina, México, Perú y Venezuela), Laborum (Chile), Multitrabajos (Ecuador) y Konzerta
  (Panamá). Sus avisos son casi todos presenciales o híbridos: le llegan a quien tiene esa ciudad en su perfil.
- Torre (torre.ai, desde el 28 nov): avisos en español e inglés de cualquier país, muchos remotos abiertos a varios
  países de LATAM. Se postula en Torre.
- Jobgether (desde el 30 nov): un sitio que junta avisos de otros. Solo se usa para encontrar el aviso original de la
  empresa (por ejemplo, en Pandapé de Computrabajo); el enlace que llega es siempre el de la empresa, nunca el de
  Jobgether. Trae sobre todo atención al cliente, ventas y cobranza remotas en español.
- España: Tecnoempleo (tecnología) e InfoJobs (v50). InfoJobs trae pocos avisos porque su sitio pide captcha a partir
  de la sexta página; si el reporte dice `bloqueada`, ese día no dejó leer. Para que rinda, activa su API oficial:
  [ACTIVAR_INFOJOBS_API.md](ACTIVAR_INFOJOBS_API.md).

### Personas que solo hablan español (contrato v44)

- Al crear un cargo, «Buscar denominaciones afines» muestra los nombres **en español** que no se usan solos y, si el
  cargo es un oficio con un añadido («AI Product Manager»), también el oficio **más amplio** («Product Manager»,
  «Gerente de Producto»). Añade con un clic solo los que le sirvan a la persona. Desde v50, los nombres en español
  del mapa y del glosario ya se usan solos (ver arriba).
- En Historial → «Cobertura por persona», quien no llega a su meta muestra **qué hacer** y cuántas vacantes más le
  llegarían con cada ajuste. Esos ajustes no se aplican solos: tú decides en el cliente o en el cargo.
- Si la persona vive en un país donde casi no hay fuentes, lo dice («Cobertura limitada…»): recibirá sobre todo
  remotas abiertas a su país.

### «Buscar ahora» desde el panel (18 nov)

**Desde el 30 nov (P-21.11), «Buscar ahora ▾» te deja elegir para quién:**

- **Para todos:** si hoy todavía no corrió la búsqueda, hace la del día (alrededor de una hora y media). Si ya corrió,
  no la repite: repasa los cargos de todos sin repetir lo ya buscado ni lo ya entregado (unos 45 minutos). Nadie pasa
  de su meta.
- **Solo los que van bajos (N):** solo para quienes hoy no llegan a su meta (unos 30 minutos). Si N es 0, está
  apagada y te dice por qué.
- **Para un perfil…:** escribe el nombre de la persona o el cargo y elige entre las sugerencias (como mucho 8; si hay
  más, escribe un poco más). Busca solo para ese perfil, aunque ya haya llegado a su meta (unos 15 a 20 minutos, no es
  instantáneo); ese día no recibe más de su meta y lo nuevo queda guardado para los días siguientes. Útil para buscarle
  rápido a un posible cliente: créalo con «Añadir cliente» (queda en uso al momento) y luego búscale.
- En el detalle de cada cliente, cada perfil tiene **«Buscar solo para este perfil»**.

Mientras una búsqueda está en cola o corriendo, el botón dice «En cola/Buscando desde …» y no deja pedir otra.

Desde v45, **«Buscar ahora» decide solo**: si hoy no corrió la búsqueda, hace la del día; si ya corrió y alguien no llega a su meta, busca solo para esas personas (el diálogo te muestra quiénes); si todos cumplen, te lo dice. Desde v47 esa búsqueda tarda unos 30 minutos: no repite lo ya buscado hoy (usa otros nombres del cargo o la página siguiente) y no relee los portales de empresas.

Si la búsqueda del día no arrancó, en el Resumen está **«Buscar ahora»**, junto a «Confirmar y aplicar». Lanza la
misma búsqueda diaria: si hoy ya hubo una, completa lo que falte sin repetir lo entregado. Tarda alrededor de una hora y
media; mientras tanto el botón dice «Buscando desde …» y no deja lanzar otra. Si otra tarea larga (una búsqueda
profunda, una copia de seguridad, un traspaso) está corriendo o esperando turno, el botón dice que esperes: GitHub
solo deja una tarea esperando y lanzar ahora cancelaría una de las dos.

Para que aparezca, el servidor del panel necesita una llave de GitHub, una sola vez:
1. En GitHub: foto de perfil → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** →
   Generate new token.
2. Nombre: «Panel · Buscar ahora». Expiration: la que prefieras. Con **No expiration** no hay que renovarla; con
   1 año es más prudente y GitHub avisa por correo antes de que venza. Se puede borrar cuando se quiera desde la
   misma página.
3. Repository access: **Only select repositories** → este repositorio.
4. Permissions → Repository permissions → **Actions: Read and write**. Nada más.
5. Generate token y copiarlo (GitHub lo muestra una sola vez).
6. En el alojamiento del panel, junto a SUPABASE_URL y los demás valores privados, crear `GITHUB_ACCIONES_TOKEN` con
   el token y `GITHUB_REPOSITORIO` con `dueño/nombre` del repositorio. Reiniciar el panel.

La llave solo sirve para las tareas de GitHub Actions de este repositorio: puede lanzarlas, verlas y cancelarlas (el
panel solo lanza la búsqueda diaria). No da acceso a la cuenta ni a Supabase, no cambia el código y nunca llega al
navegador. Guárdala como las demás claves del alojamiento. Al traspasar el proyecto, el cliente crea la suya y borra la anterior.

Una búsqueda a pedido se inicia en Actions → Búsqueda profunda → Run workflow, rama main, con cargo y país opcional.
No crea otra entrega diaria ni acredita la vigencia de todas las ofertas encontradas.

## 4. Rutina y mantenimiento

Antes de usar vacantes, consultar fecha del último reporte, sincronización sin pendientes y disponibilidad por rol.
Abrir una muestra de los enlaces comprobados y revisar restricciones de país, idioma y experiencia. Si la captura
falla, conservar su enlace, mensaje y cantidades; seguir [Operación](OPERACION_Y_RECUPERACION.md).

El reporte técnico está en `publicado/datos/salud.json`; es una foto de la ejecución, no un estado de enlaces en
vivo. La rama histórica `publicado` conserva inventario y memoria: no eliminarla por haber retirado la web.
Las vistas de Supabase calculan caducidad con la hora de la base.

La instalación preferida es [automática](INSTALACION_AUTOMATICA.md). Las migraciones se preparan con respaldo cifrado
previo; no copiar SQL 002/003/004 cada vez. Un respaldo previo a migraciones no equivale a una copia periódica diaria.
Para cambiar propietario seguir [Traspaso](TRASPASO.md); para aceptar la entrega, [Estado y aceptación](ACEPTACION_Y_ESTADO.md).
El envío automático por WhatsApp (API oficial) y el seguimiento de candidaturas requieren una ampliación separada.
