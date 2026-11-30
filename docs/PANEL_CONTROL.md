# Panel de control — uso, arquitectura e instalación

Revisión v6, preparada el 6 de noviembre de 2026. Este es un manual operativo y técnico, no un documento comercial.
El propietario solicitó una interfaz nueva para dirigir la búsqueda por clientes. Reemplaza la decisión anterior de
operar únicamente desde Supabase; la antigua web de Pages/Cloudflare continúa retirada.

## Estado y alcance

La demostración funciona con datos ficticios. Se han probado interfaz, API, filtros y persistencia en PostgreSQL aislado.
**El inicio de sesión y el despliegue privado real se configurarán más adelante**, por decisión del propietario.
No se han creado usuarios, invitado personas ni enviado WhatsApp. La demostración no utiliza la base real.
Fusionar código no acredita una primera corrida dirigida real: falta configurar el servidor, habilitar al operador,
programar sus criterios y comprobar la captura siguiente. La captura heredada sigue funcionando mientras no exista
una versión de panel vigente. SQL 008 repara la reconciliación por timeout y SQL 009 instala las tablas privadas.
Ambas se aplican por el instalador automático tras el respaldo; no hace falta copiar SQL al editor.

## 1. Cómo preparar la búsqueda del siguiente día

Panorama corto y vigente: [COMO_FUNCIONA_AHORA.md](COMO_FUNCIONA_AHORA.md).

**Navegación (13 nov, actualizada el 15 nov).** El panel no tiene menú propio: será una opción («Scraper») dentro de
Adaptia. El **Resumen** muestra el bloque verde de clientes (una tarjeta por cliente con lo recibido frente a su meta;
dos columnas desde 9 clientes; al tocarla se abre su detalle) y las tarjetas Techo del día, Vacantes, Por confirmar,
Mensajes de hoy y Actividad; cada una abre su sección y «Volver al resumen» regresa. El botón sol/luna cambia el modo
claro/oscuro (por defecto sigue al computador; `?tema=oscuro|claro` en la dirección lo fija sin guardarlo). Cada sección tiene su dirección (`#clientes`, `#cargos`, `#vacantes`,
`#por-confirmar`, `#mensajes`, `#actividad`), así que el botón atrás del navegador funciona y se puede enlazar directo.

1. Abrir **Cargos y metas**. Definir el **techo del día** (120 por defecto, el máximo para cuidar los consumos) y
   añadir los cargos necesarios. Ya no se reparten cupos: el cupo de cada cargo es la suma de las metas diarias de sus
   perfiles (contrato v21). Se puede programar cuando las metas de los clientes reales caben en el techo; el cliente
   «Comunidad» recibe después, con lo que sobre.
2. En cada cargo, revisar sus «Nombres del cargo» y, en «Opciones avanzadas», las funciones del cargo (con
   «Proponer funciones», contrato v25), los cargos cercanos y las exclusiones. **Buscar denominaciones afines** ofrece
   variantes y vocabulario disponible. Al guardar un cargo nuevo sin términos, primero se muestran sugerencias para
   revisarlas; después se confirma. Se puede escribir cualquier cargo y añadir términos sin modificar código.
3. En **Clientes → Nuevo cliente**, usar un nombre o referencia interna. Para varios a la vez, **Importar clientes**
   sube un CSV (plantilla en `/api/clientes/plantilla.csv`, una fila por perfil, listas con «|»): vista previa sin
   guardar, errores por fila y luego importación todo o nada en el borrador. Quien ya existe (mismo nombre o
   `nombre_anterior`) se actualiza conservando su id y el de sus perfiles del mismo cargo; los clientes que no están en
   el archivo se mantienen, se archivan o se borran del todo (escribiendo BORRAR). Borrar del todo quita cliente, perfiles, contacto y mensajes
   preparados; `panel_versiones`, `panel_asignaciones` y `ofertas` no se tocan (historial). No se necesita teléfono ni contraseña del cliente.
4. Añadir uno o más perfiles y elegir el cargo, su **meta diaria**, **el país donde vive** (cualquiera, v23), **las
   modalidades que acepta** (remoto, híbrido, presencial; una o varias), plazo de publicación, idioma del aviso, años
   de experiencia con su margen, inglés, prioridades y restricciones (v22), ciudades, permiso de trabajo y horarios
   aceptados (v23–v24). Remoto incluye toda vacante
   remota abierta a su país (LATAM, Latinoamérica, mundial, España abierta a LATAM, listas que lo nombran); híbrido y
   presencial, solo con oficina en su país o en los opcionales «También se mudaría a…». Reglas: CONTRATO_DATOS_v8.md.
   Un cliente puede tener varios perfiles.
   Debajo de cada perfil aparece una **estimación**: cuántas vacantes ya guardadas y aún no entregadas cumplirían hoy
   ese perfil, y qué ajuste sumaría más (con «Aplicar» para admitir datos no informados). En **Cargos y metas** cada
   cargo muestra «alcanza para el cupo», «puede quedar corto» o «probable faltante». Usa las mismas reglas de la
   selección, no busca en internet ni guarda nada; un cargo nuevo empieza bajo porque todavía no se ha buscado.
   **Rescate hasta 5 (contrato v11):** si aun así falta, se admiten avisos con hasta 2 años de diferencia, hasta 4 por empresa, vacantes de días anteriores que esa persona nunca recibió y búsquedas de Apify dirigidas a ella. Como último recurso,
   posts de LinkedIn de quien contrata ese cargo, con la etiqueta «Post» y el botón «Contactar a quien publicó».
   **Por confirmar (contrato v16):** las vacantes que le servirían a un cliente pero cuyo país no se pudo confirmar
   (ni por el texto ni por la ficha) aparecen en la sección «Por confirmar», como mucho 10 al día, para decidir con un
   clic. Las confirmadas se asignan ese día; «aplicar a las iguales» deja una regla que resuelve sola esa ubicación.
   «Cargar todas las dudosas de la base» (contrato v17) llena la bandeja al momento con todas las del catálogo, para
   depurar la base: cada decisión cambia el catálogo en el acto, vale en todas las búsquedas y la limpieza de `ofertas`
   borra lo descartado. Desde el 29 nov (P-15.1) la bandeja se limpia sola: lo que ya cumple todo se asigna solo, lo que
   tiene el enlace cerrado se descarta solo y lo demás vence como siempre a los 7 días; no hace falta revisarla a diario.
   **Mínimo por perfil (contrato v9):** si un cliente no llega a 5 vacantes en el día, se completa dentro del cupo con avisos que no dicen años o inglés y luego con los «Cargos cercanos» del cargo (o remotas abiertas a su país si solo pidió presencial). En «Vacantes» se marcan «Ampliada» (lista y ficha); el mensaje de WhatsApp las incluye después de las demás vacantes, sin la marca. Dos cargos con los mismos términos se reparten las vacantes: la estimación lo avisa.
   **Estimar con búsqueda en vivo** hace, solo al pulsarlo, una búsqueda corta (hasta 30 s) en LinkedIn público y
   Get on Board, sin Apify ni cookies, aplica los mismos filtros y descuenta las ya entregadas. Es una muestra: la
   búsqueda nocturna revisa más páginas y portales. Para no exponer la IP del servidor a bloqueos de LinkedIn, solo
   corre una a la vez y el mismo perfil espera 2 minutos entre repeticiones; ante un bloqueo no insiste.
5. **Aplicar cambios** (26 nov, contrato v49) guarda y deja la configuración vigente: la próxima búsqueda la usa. Es
   el único botón; «Guardar borrador» y «Programar para mañana» se retiraron. El botón de los formularios de cliente y
   de cargo aplica de verdad. Si otra ventana aplicó antes, se rechaza la revisión antigua: recargar y volver a aplicar.
6. Si no se puede aplicar (las metas pasan del techo, o un cargo con meta no tiene un perfil activo), los cambios
   quedan guardados y el panel dice qué corregir. En el detalle de cada cliente, **Buscar ahora** lanza la búsqueda
   solo para sus perfiles que no llegan a su meta (o la búsqueda completa del día si hoy aún no corrió).
7. **Mensajes**: cada mañana cada cliente con WhatsApp y aceptación tiene su mensaje (al menos 5 vacantes cuando existen, sin repetir). «Abrir en WhatsApp» abre su chat con el texto escrito; se revisa, se envía y se marca «enviado». El número y el nombre para saludar se añaden en la ficha del cliente.
8. En **Actividad**, comprobar la captura y sus faltantes (los avisos por correo se retiraron del panel; GitHub avisa al dueño si un flujo falla). «Dónde se pierden las vacantes de cada cargo» muestra el embudo: encontradas → con descripción → país e idioma confirmados → nuevas → enlace comprobado → cumplen filtros → entregadas, con la mayor pérdida. No se inventan vacantes ni se completan cupos con duplicados,
   ubicaciones ajenas o enlaces pendientes. Si las fuentes no ofrecen suficientes resultados, se indica el déficit.

Archivar un cliente o cargo lo retira de la siguiente configuración que se programe. Conserva versiones, asignaciones
y resultados anteriores. Se puede reactivar desde el listado archivado.
Editar un borrador no modifica una versión ya confirmada ni los criterios de la corrida que comenzó.

## 2. Qué significan los filtros

| Campo | Regla aplicada |
|---|---|
| Cargo | Términos principales/afines, exclusiones y coincidencia textual; ver explicación por resultado |
| Ubicación | Remota abierta a su país, al mundo o a un país con permiso; horario aceptado; presencial/híbrida en su país, mudanza o ciudades (v23–v24); país desconocido no cuenta |
| Modalidad | Remoto, híbrido, presencial o cualquiera; remoto extranjero restringido no pasa por ser remoto |
| Publicación | Edad de la fecha real de publicación, entre 1 y 30 días configurables; fecha desconocida/estimada no pasa |
| Idioma del aviso | Español, inglés o ambos; es distinto del nivel de inglés solicitado |
| Experiencia | Años exigidos dentro de ±3 o ±4 de los del perfil; con 5+ años no llegan junior/prácticas; con 2 o menos no se filtra (v20, v22) |
| Restricciones | Salario menor (en cualquier moneda con margen del 10 %, v26), palabras o tipo de contrato. Desde v27 no descartan: ordenan y dejan una etiqueta, solo con evidencia clara y nunca por lo «deseable» (v22) |
| Prioridades | Sectores y palabras preferidas: solo ordenan cuando hay más candidatas que la meta (v22) |
| Inglés requerido | Hasta el nivel del cliente; se rechaza un nivel obligatorio superior, no uno solamente deseable |
| Datos no informados | Si se filtra experiencia/inglés, solo se admiten sin evidencia si se marca expresamente la opción |

El filtro de experiencia no evalúa un CV ni certifica seniority. La clasificación del inglés depende de lo que diga
el anuncio; no todos publican niveles CEFR. Un filtro estricto puede dejar pocos resultados. El plazo usa publicación,
no primera detección: encontrada hoy no significa publicada hoy. Todas las fuentes tienen límites de acceso y cobertura.

Entre resultados pertinentes se priorizan remotos. Dentro del mismo grado y prioridad remota, se favorece a los
clientes menos cubiertos y se diversifican empresas, idiomas y fuentes. No existe un mínimo individual garantizado.
Una vacante válida para tres clientes cuenta una sola vez en el cupo del cargo; cada cliente puede ver un subconjunto
diferente. El techo del día cuenta oportunidades distintas, no vacantes por persona ni enlaces repetidos.

## 3. Cómo revisar y compartir

En **Vacantes**, escoger cliente y fecha de captura. Los perfiles nuevos empiezan a recibir resultados cuando se ejecute
su versión programada; editar sus filtros no vuelve a generar resultados históricos. **Por qué coincide** muestra términos
 y reglas aplicadas. Exacta/afín describe el cargo, no una probabilidad personal de contratación.

- **Verificada:** catálogo activo, criterios vigentes y al menos un enlace de esa ficha comprobado hace menos de seis horas.
- **Por confirmar:** falta evidencia vigente o ya no cumple los criterios; no se incluye en el mensaje.
- **Retirada:** el catálogo registra la oferta cerrada o archivada; se conserva para consulta histórica.

**Actualizar estado** relee la base y vuelve a contrastar los filtros. No lanza un scraper ni evita CAPTCHA; la captura
horaria renueva evidencias dentro de su presupuesto. **Copiar WhatsApp** vuelve a consultar el catálogo, prepara el saludo
 y la lista de títulos/enlaces utilizables, permite previsualizar y copia al portapapeles. No envía ni registra un envío.
Si el navegador bloquea el portapapeles, se puede seleccionar el texto y copiarlo manualmente. Una oferta compatible
con varios perfiles del mismo cliente aparece una sola vez cuando alguno sigue cumpliendo sus filtros.

Un enlace puede cerrar después de comprobarse. No se promete disponibilidad eterna, autenticidad absoluta de empresas,
ni acceso tras autenticarse en un portal. La evidencia caduca; las comprobaciones pendientes nunca se anuncian válidas.
El historial puede seguir sumando 120 mientras algunas oportunidades ya no están listas para compartir.

## 3b. Fuente nueva el mismo día (sección 8.1)

Puede haber clientes en cualquier país. Un perfil que recibe **menos de 10** (la meta: `cobertura.aviso_bajo` en
`datos/config.yaml`, decisión de Oscar del 28 nov; o menos que su propia meta si es menor, P-11.3b) es un hueco, y la fuente nueva debe quedar
añadida **el mismo día**, para que la siguiente búsqueda ya la use. Todo esto lo ve solo el operador: el cliente no
recibe avisos de cobertura, y nada de esto va a los mensajes, a los registros de Actions, a `publicado` ni a `reportes/`.

| Paso | Qué hacer | Cuánto tarda (aprox.) |
|---|---|---|
| 1. Aviso | Al pulsar «Aplicar cambios» (o al importar clientes), si un perfil nuevo o editado vive, o acepta híbrido o presencial, en un país sin fuente local (solo lo buscan LinkedIn, Portales de empresas y Get on Board), el mensaje del panel termina con «Aviso de cobertura: <país>: sin fuente local; riesgo de quedar bajo 10». No impide guardar. La remota en cualquier parte no crea país | Al momento |
| 2. Copiar pedido | En **Historial → Cobertura por persona → Huecos por país**, la fila del país (estado «Riesgo» o «Hueco») tiene **Copiar pedido de fuente nueva**. El texto lleva solo el país, los idiomas, las familias de cargo y las modalidades: ni nombres, ni clientes, ni conteos | 1 min |
| 3. Chat con la skill | Abrir un chat de Claude Code en una carpeta de trabajo propia (`git worktree add`) y pegar el pedido. La skill `nueva-fuente` busca portales locales donde se postula ahí mismo y sin sesión, escribe la fuente con sus pruebas y la prueba en vivo | 1 a 3 h |
| 4. PR | El chat abre el PR; nunca se activa sola. Revisar que la prueba en vivo trae avisos **de ese país** y que el enlace es de un portal donde se postula | 15 a 30 min |
| 5. Fusionar | Fusionar el PR. La siguiente búsqueda (también la de «Buscar ahora») ya la usa: el código se lee de `main` | 1 min |
| 6. Buscar ahora | En el detalle del cliente, **Buscar ahora**: busca solo para sus perfiles bajo la meta, sin esperar a la Bodega de mañana | unos 30 min |

**Riesgo o hueco.** «Riesgo» es el aviso temprano: el país no tiene fuente local, aunque aún no se haya medido nada.
«Hueco» es lo medido: tras la última búsqueda, alguien de ese país quedó bajo 10 (o bajo su meta, si es menor) y la causa es la falta de vacantes en
las fuentes. No cuenta como hueco si le faltan por su cargo (no hay vacantes del cargo en ningún sitio: revisar el
cargo), si tiene vacantes listas que aún no recibió o enlaces por comprobar, ni si lo frena un ajuste de su perfil
(modalidad, plazo, idioma, ciudad): para eso está «Qué hacer». Sí cuenta cuando todas las vacantes del cargo son de
otro país. Un hueco marca los países del perfil sin fuente local; si todos la tienen, el país donde vive (sus fuentes
locales no alcanzan). Una fila de región (Europa, LATAM…) se busca como región y no crea países sueltos.

**Si el país no tiene ningún portal que pase la prueba en vivo** (se lista, trae descripción, se postula ahí mismo y su
aviso se puede comprobar, contrato §9): no se añade una fuente que no la pase. El perfil sigue con las fuentes
genéricas (LinkedIn, portales de empresas y remotas de Get on Board), con el doble de turnos de búsqueda, y con Apify
para perfiles con déficit (sección 8.2). Anotar el país y el motivo en el PR o en el informe, y revisar en «Qué hacer»
si ampliar sus ubicaciones o modalidades le daría más.

## 3c. «Para que le lleguen más»: ampliar el cargo (P-19.2)

A veces una persona va corta porque, simplemente, no se publican bastantes vacantes nuevas de su cargo. Entonces, en
**Historial → Cobertura por persona**, en su fila, aparece el bloque **«Para que le lleguen más»**.

- **Cuándo aparece:** quedó bajo su meta en 3 o más de sus últimos 7 días y el motivo es el mercado («Pocas vacantes
  nuevas en las fuentes» o «Aún no hay vacantes de este cargo»). Si el motivo es otro (tiene listas que aún no recibió,
  enlaces por comprobar o un ajuste de su perfil), no aparece: para eso está «Qué hacer».
- **Qué propone:** hasta 8 nombres de cargo que ya están en el mapa de cargos y que su cargo todavía no usa (oficios
  muy parecidos y oficios vecinos). No inventa nada ni usa IA.
- **Qué significan las cifras:** «+6» = 6 vacantes que ya están guardadas, le servirían (su lugar, su idioma, publicadas
  hace menos de 30 días, enlace no cerrado) y nunca recibió. «Unas 0,2 al día» = cuántas le llegarían de media cada día.
  Van de la que más suma a la que menos.
- **El botón «Añadir al cargo»:** escribe ese nombre en el cargo (en «similares» si es casi el mismo oficio, en
  «cercanos» si es un oficio vecino) y aplica los cambios: la próxima búsqueda ya lo usa. **Ojo:** vale para **todas**
  las personas de ese cargo, no solo para esta. Si no convence, se quita editando el cargo en «Cargos y metas». Si
  tienes otros cambios sin aplicar, el panel te pide aplicarlos o deshacerlos antes.
- **El techo del mercado (P-19.4):** arriba del bloque, una frase como «Con este perfil entran unas 1,3 nuevas al día
  (media de 7 días); para llegar a 10 hay que ampliar el perfil». Son las vacantes de su cargo **publicadas en los
  últimos 7 días** que pasan su lugar e idioma, divididas entre 7, la reciba ya o no: es lo que el mercado da, no lo
  que falta entregar. Cada término propuesto dice cuánto lo sube («sube el techo en 0,4 nuevas al día»). Si el techo
  ya alcanza la meta, la frase lo dice y el problema no es el mercado. Es una guía, no una promesa: las fechas son las
  de publicación y las nuevas de mañana pueden ser más o menos.
- Nada de esto lo ve el cliente.

## 4. Qué hace cada componente

| Componente | Función |
|---|---|
| web/src | Interfaz React/TypeScript, formularios, resultados, actividad y portapapeles; sin claves administrativas |
| panel/api.py | Servidor FastAPI, acceso privado, validación, endpoints y archivos compilados de la interfaz |
| panel/modelos.py | Reglas de configuración y límites: referencias, países, rangos, cupos y publicación |
| panel/terminos.py | Variantes ortográficas, términos editables y consulta opcional al vocabulario público ESCO |
| panel/afinidad.py | Comprobaciones explicables de país, modo, publicación, idioma, experiencia e inglés |
| panel/servicio.py | Resultados según catálogo actual, texto WhatsApp, estimación previa por perfil/cargo y estimación en vivo (fuentes públicas, sin Apify); excluye enlaces/criterios vencidos |
| panel/repositorio.py | Lectura/escritura Supabase; repositorio ficticio separado exclusivamente para demo |
| panel/ejecutor.py | Carga la versión diaria, prepara búsquedas dirigidas, ejecuta el motor y asigna por perfil |
| buscador | Fuentes, extracción, identidad, comprobación de enlaces, presupuesto y sincronización |
| .github/workflows | Nocturna, captura horaria, pruebas, instalación y diagnóstico |
| supabase/migraciones | Evoluciones SQL registradas por hash, sin editar las ya instaladas |

No hace falta IA para ejecutar. Para cargos conocidos se aprovecha el vocabulario existente; para otros se consulta
ESCO si está disponible y hay una correspondencia fiable. Solo se envía el nombre del cargo, nunca los clientes/perfiles.
Si no hay equivalentes fiables se señala y el operador añade términos desde la interfaz. No existe una forma puramente
algorítmica de garantizar todos los títulos afines de cualquier profesión sin vocabulario o revisión humana.

## 5. Tablas privadas nuevas y relación con las anteriores

| Tabla | Qué guarda y por qué |
|---|---|
| panel_configuracion | Un borrador y su número de revisión; permite editar sin cambiar búsquedas ya confirmadas |
| panel_versiones | Copias inmutables de configuraciones confirmadas y su día de entrada en vigor |
| panel_ejecuciones | Una ejecución por fecha, versión utilizada, estado, cantidades y faltantes |
| panel_asignaciones | Vínculo vacante canónica–cliente–perfil, grado, explicación y copia de filtros/cargo utilizados |
| catalogo_vacantes | Contenido y disponibilidad actuales; las asignaciones apuntan aquí para comprobar vigencia |
| entregas_diarias | Selección histórica por cargo/día; evita duplicar entregas al reintentar |
| ofertas / ofertas_enlaces_historicos | Compatibilidad del contrato histórico y archivo íntegro de enlaces fusionados |
| estado_operativo / apify_reservas | Recuperación y presupuesto duradero; no son vacantes para compartir |
| adaptia_migraciones | Versiones SQL instaladas y hashes; lo administra el instalador |

Los identificadores UUID enlazan entidades sin depender del nombre. role_id de un cargo nuevo usa cargo:<UUID>.
Las vistas heredadas de seis cargos no evalúan todos los filtros privados; para v6 se utiliza el panel.
Los nombres/perfiles no se escriben en la rama de reportes del scraper. Esta revisión no borra historial de vacantes.
Los respaldos automáticos incluyen once tablas y dos secuencias; Auth/Storage del proveedor se recuperan por separado.

## 6. Ejecutar en demostración

Desde la raíz, con Python 3.12 y Node 24:

```bash
pip install -r requirements.txt
npm --prefix web ci
npm --prefix web run build
python -m panel.api --demo --port 8000
```

Abrir http://localhost:8000. Es una muestra de cinco clientes ficticios con cupos 50/40/30. Los cambios persisten en
/tmp/adaptia-panel-demo/config.json y los resultados simulados representan una captura anterior independiente del borrador.
PANEL_DEMO_FILE permite escoger otro archivo ficticio. No introducir clientes reales en este modo sin autenticación.
No se requiere ninguna contraseña, API key ni gasto para explorar la demo. En desarrollo se puede usar npm --prefix web
run dev con API en el puerto 8000; para revisar el producto completo basta el servidor anterior.

## 7. Instalación privada posterior — administrador, una sola vez

Esta sección queda **pendiente** hasta que el propietario configure el login y elija alojamiento. No es una tarea
que deba repetirse por cada cliente ni al cambiar criterios. No se eligió ni contrató un proveedor de alojamiento.

1. Fusionar la revisión aprobada. Comprobar Preparar Supabase: instala 008/009 de forma automática tras respaldo cifrado.
2. Elegir un servidor o alojamiento de contenedores con HTTPS, almacenamiento de secretos y soporte para un proceso Python.
   GitHub Pages no ejecuta este backend privado. Un dominio/origen HTTPS debe dirigir tráfico al puerto interno 8000.
3. Crear más adelante el usuario del operador en Supabase Auth y confirmar su correo. No habilitar registro público.
   Si requiere invitación o correo, el propietario decide y la realiza; esta revisión no envía invitaciones.
4. Guardar en el alojamiento SUPABASE_URL, SUPABASE_SECRET_KEY, PANEL_ORIGIN y PANEL_OPERATOR_EMAILS. El ejemplo sin valores
   está en panel/.env.example. PANEL_ORIGIN es el origen HTTPS exacto; PANEL_OPERATOR_EMAILS es el correo autorizado.
   La clave de servicio solo está en el servidor. No se necesita contraseña PostgreSQL ni token Apify en el servidor web.
   Opcional, para «Buscar ahora» (18 nov): GITHUB_ACCIONES_TOKEN (token fino de GitHub solo de este repositorio, permiso
   «Actions: Read and write» y nada más) y GITHUB_REPOSITORIO (dueño/nombre). Sin ellos el botón no aparece. La llave solo
   la usa el servidor (`panel/acciones.py`): nunca va al navegador, a las respuestas ni a los registros.
5. Compilar/ejecutar con Docker o el procedimiento Python/Node anterior, **sin --demo**. El servidor rechaza arrancar sin
   origen HTTPS y operador autorizado. La API verifica la sesión y el correo confirmado antes de devolver datos.
6. Probar rechazo sin sesión, acceso del operador, guardado/recarga y programación de una versión. Comprobar que secretos
   no aparezcan en archivos del navegador ni en respuestas. Verificar exclusión de otros usuarios.
7. Revisar la captura del siguiente día y sus asignaciones. Confirmar presupuesto, filtros, identidad y enlaces con una
   muestra real por cargo. Solo entonces acreditar operación dirigida en producción.

```bash
docker build -t adaptia-control .
# Archivo de variables privado fuera del repositorio, con valores propios del alojamiento.
docker run --env-file /ruta/privada/panel.env -p 127.0.0.1:8000:8000 adaptia-control
# Demostración local con la misma imagen, sin credenciales:
docker run --rm -p 127.0.0.1:8000:8000 adaptia-control python -m panel.api --demo --host 0.0.0.0 --port 8000
```

La imagen corre como usuario sin privilegios. Los proxy CA montados como secretos de compilación son opcionales para
entornos administrados; no se incluyen en capas. Las sesiones usan cookie HttpOnly/Secure/SameSite Strict y se comprueban
contra Supabase; no se almacena la clave administrativa en el navegador. Cada API protegida verifica el acceso real.
El alojamiento debe conservar HTTPS y el origen correcto; no abrir CORS global ni desactivar autorización para probar.

## 8. Automatización, costes y límites operativos

La búsqueda diaria solicita 6:30 a. m. Colombia (segunda pasada 8:30; respaldos 7:15, 7:50 y 9:30 si GitHub se salta un horario); la captura gratuita solicita minuto 23 de cada hora. GitHub puede retrasar o
omitir horarios. La horaria actualiza catálogo y asignaciones existentes, sin generar otras 120. Los reintentos conservan
la versión diaria y no multiplican asignaciones. El historial de actividad distingue completa, parcial y fallida.
Las fuentes públicas pueden devolver resultados más amplios que los filtros; la admisión final es estricta.

Se consultan cargos y lugares activos; no todas las familias históricas. Los portales de empresas se limitan a empresas
asociadas a cargos pertinentes; si aún no se conocen se descubren progresivamente, no se rastrean todos por defecto.
El crédito Apify sigue limitado a USD 5/mes del proyecto: fichas LinkedIn dirigidas a perfiles con déficit y, con lo
que quede del día, posts etiquetados «Post» solo para quien sigue bajo el umbral del rescate (contrato v11; min(meta, 10) desde la P-20.5). El feed general de posts sigue desactivado.
La horaria y las pruebas no consumen Apify. Hosting, GitHub, Supabase y otros servicios tienen sus propios límites/costes.

Pruebas automáticas: pytest, migraciones PostgreSQL aisladas, restauración de once tablas, concurrencia de configuración,
compilación TypeScript/Vite y Playwright con Chromium para CRUD, cuotas, programación, WhatsApp y pantalla móvil.
Un test verde no demuestra 120 resultados reales ni una semana de continuidad. Mantener alertas y revisar las capturas.
