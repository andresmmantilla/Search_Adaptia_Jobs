# Si algo falla: guía para quien no es programador

Esta guía es para la persona que recibe los avisos del Vigía. No hace falta saber programar. Cada aviso del Vigía
termina con «Qué hacer: docs/SI_ALGO_FALLA.md#…»: ese enlace te trae directo a su sección.

Si acabas de recibir el proyecto, los pasos del día de la entrega están en
[TRASPASO_PASO_A_PASO.md](TRASPASO_PASO_A_PASO.md); esta guía es para lo que pase después.

Los nombres de los menús de GitHub, Supabase, Apify y Render pueden cambiar un poco con el tiempo. Si un botón no está
exactamente donde dice, busca uno con un nombre parecido.

<a id="como-funciona"></a>
## Cómo funciona esto en 5 líneas

1. Cada mañana, hacia las 6:30 de Bogotá, la **Bodega nocturna** busca vacantes y elige las de cada cliente.
2. Cada hora, la **Captura horaria** comprueba que los enlaces sigan abiertos.
3. El **Reloj** se encarga de que todo eso arranque a su hora, y los domingos se hace una **copia de seguridad**.
4. Tú (o el operador) abres el panel, revisa «Por confirmar» y envía los WhatsApp **a mano**. Nada se envía solo.
5. Una vez al día, el **Vigía** revisa que todo lo anterior esté bien. Si algo no lo está, abre en GitHub un aviso
   llamado **«Atención: Adaptia»** que te menciona, y te llega un correo de GitHub.

Dos palabras que verás: un **flujo** es cada una de esas tareas automáticas (en GitHub → pestaña **Actions**, la
lista de la izquierda). Una **rama** es una versión guardada del proyecto: **main** es la del código y **publicado** es
la memoria de las búsquedas. No hace falta tocar ninguna, salvo lo que diga esta guía.

<a id="regla-de-oro"></a>
### La regla de oro

**Si no te llega ningún aviso del Vigía, no hay que hacer nada.** No hay revisiones diarias, semanales ni mensuales.
Cuando todo vuelve a estar en orden, el propio Vigía escribe «todo en orden» y cierra el aviso.

Lo único fuera de esta regla es el **uso normal del panel**: «Por confirmar», enviar los WhatsApp y entrar al panel al
menos una vez cada 30 días. Eso es trabajo del día a día, no mantenimiento. Además están las fechas del
[calendario](#calendario), que se deciden con calma.

<a id="pedir-ayuda-a-claude"></a>
## Leer esta guía con Claude

No hace falta memorizar esta guía. Lo recomendable es:

1. **Una vez, el día de la entrega (≈ 20 min):** abrir Claude (claude.ai o la app) y pegarle esta guía completa
   (o adjuntar el archivo) con este mensaje: *«Soy quien recibe los avisos de este sistema y no soy programador.
   Explícame en sencillo qué avisos pueden llegar, cuáles son urgentes y qué haría en cada caso. Luego hazme 5
   preguntas para comprobar que lo entendí.»*
2. **Cada vez que llegue un correo de «Atención: Adaptia»:** abrir el aviso, copiar su texto y la sección de esta guía
   a la que enlaza («Qué hacer: …»), pegarlos en Claude y pedirle: *«Llegó este aviso. Guíame paso a paso, uno a la
   vez, y espérame entre pasos.»*

Reglas: **nunca** pegues en Claude claves, contraseñas ni tokens (la guía nunca los necesita); si Claude propone algo
que esta guía no dice (borrar algo, cambiar código), no lo hagas: sigue la guía o [llama a un
desarrollador](#llamar-desarrollador).

<a id="como-leer"></a>
## Cómo leer un aviso

- El aviso está en GitHub, en el repositorio, en la pestaña **Issues**, con el título **«Atención: Adaptia»**. Solo hay
  uno abierto a la vez. Si aparece algo nuevo, el Vigía añade un comentario abajo.
- Cada línea empieza por **URGENTE** o **AVISO**. URGENTE quiere decir «no lo dejes para después»: según el aviso,
  puede ser hoy mismo (una búsqueda en rojo) o en unos días (una fecha que caduca dentro de 30 días o menos). Cada
  sección dice cuánto margen hay.
- Cada línea dice **qué pasa**, **el paso que hay que dar** («Paso: …») y **dónde está la explicación** («Qué hacer: …»).
- **No cierres el aviso a mano.** Se cierra solo cuando el problema se arregla, normalmente al día siguiente.
- El repositorio es **público**: todo el mundo puede leer el aviso. No escribas en él nombres de clientes, teléfonos,
  correos ni claves.

<a id="llamar-desarrollador"></a>
### Cuando la guía dice «llamar a un desarrollador»

Pásale (por correo o chat privado, no en el aviso público):

1. El **enlace del aviso** «Atención: Adaptia» (cópialo de la barra del navegador).
2. El **enlace de la corrida en rojo**, si la hay: GitHub → pestaña **Actions** → a la izquierda, el flujo que nombra
   el aviso (por ejemplo «Bodega nocturna») → la primera corrida con la ✗ roja → copia el enlace de la barra del
   navegador.
3. La **fecha y la hora** en que viste el aviso y lo que ya probaste (por ejemplo «pulsé Buscar ahora a las 9:10 y
   volvió a salir en rojo»).

**Nunca le pases claves ni contraseñas** por chat o correo. Si necesita una, se la das desde el gestor de contraseñas
([CREDENCIALES_Y_ACCESOS.md](CREDENCIALES_Y_ACCESOS.md)) o le das acceso a la cuenta.

---

## Los avisos, uno por uno

### La Bodega nocturna (la búsqueda de cada mañana)

<a id="rojo-bodega"></a>
#### «Bodega nocturna» terminó en rojo

- **Qué significa:** la búsqueda de hoy se averió. No es que encontrara pocas vacantes (eso termina en verde): algo
  se rompió.
- **¿Afecta al cliente?** Sí, **hoy**: si no se arregla, hoy no llegan vacantes nuevas.
- **El paso:** abre el panel → **Resumen** → pulsa **«Buscar ahora»** una sola vez. Tarda alrededor de una hora y
  media. Si termina bien, mañana el aviso se cierra solo.
- Si vuelve a salir en rojo (en el panel lo verás en el aviso de arriba del Resumen, o en GitHub → Actions → Bodega
  nocturna), [llama a un desarrollador](#llamar-desarrollador). No la lances una tercera vez.
- Si el sistema ya la reintentó solo con la versión anterior, mira también [esta sección](#version-anterior).
- Si el error dice **«La reconciliación de ofertas únicas no está confirmada… (57014)»**: Supabase tardó demasiado en ordenar las copias de las ofertas. Desde el 1 dic el sistema ya lo reintenta solo cuatro veces con trozos más pequeños y pausas de hasta 80 s; si aun así sale en rojo, no se perdió nada ni se repite ninguna vacante. Pulsa «Buscar ahora» una vez cuando no esté corriendo otra búsqueda ni la captura horaria; si vuelve a fallar igual, [llama a un desarrollador](#llamar-desarrollador).

<a id="parado-bodega"></a>
#### «Bodega nocturna» lleva más de 30 horas sin terminar bien

- **Qué significa:** hace más de un día que la búsqueda no termina bien. Puede que ni siquiera haya arrancado.
- **¿Afecta al cliente?** Sí: ayer u hoy no hubo vacantes nuevas.
- **El paso:** abre el panel → **Resumen** → **«Buscar ahora»**. Si el botón no aparece o da error, mira
  [«Buscar ahora» no aparece](#buscar-ahora). Si en el mismo aviso aparece el Reloj parado o un flujo desactivado,
  resuelve eso primero.
- Si después de eso sigue sin terminar bien, [llama a un desarrollador](#llamar-desarrollador).

<a id="desactivado-bodega"></a>
#### «Bodega nocturna» está desactivado en GitHub

- **Qué significa:** GitHub apagó la búsqueda. Pasa casi siempre porque el repositorio estuvo 60 días sin cambios.
- **¿Afecta al cliente?** Sí, desde el día siguiente: no habrá búsquedas.
- **El paso:** GitHub → **Actions** → a la izquierda, **Bodega nocturna** → arriba sale una franja amarilla → pulsa
  **«Enable workflow»**. Haz lo mismo con cualquier otro flujo que salga desactivado. Después da el paso del aviso
  [días sin cambios](#commit), para que no vuelva a pasar.

### La Captura horaria (comprobación de enlaces cada hora)

<a id="rojo-captura"></a>
#### «Captura horaria» terminó en rojo

- **Qué significa:** las dos últimas capturas fallaron seguidas. Una sola suelta es normal en el plan gratuito de
  Supabase y el Vigía no avisa por ella.
- **¿Afecta al cliente?** Poco y no enseguida: las vacantes de hoy ya están elegidas. Si sigue así más de un día, los
  enlaces se comprueban menos y llegan algo menos de vacantes «listas».
- **El paso:** espera a mañana. Si el aviso sigue al día siguiente, [llama a un desarrollador](#llamar-desarrollador).

<a id="parado-captura"></a>
#### «Captura horaria» lleva más de 6 horas sin terminar bien

- **Qué significa:** hace horas que no corre la captura. Casi siempre es porque el Reloj está parado.
- **¿Afecta al cliente?** Poco, igual que el anterior.
- **El paso:** GitHub → **Actions** → a la izquierda, **Reloj** → **Run workflow** → botón verde **Run workflow**. Si
  mañana sigue el aviso, [llama a un desarrollador](#llamar-desarrollador).

<a id="desactivado-captura"></a>
#### «Captura horaria» está desactivado en GitHub

- **El paso:** GitHub → **Actions** → **Captura horaria** → **«Enable workflow»**. Después da el paso de
  [días sin cambios](#commit). Lo demás es igual que en [la Bodega desactivada](#desactivado-bodega).

### El Reloj (el que hace que todo arranque a su hora)

<a id="rojo-reloj"></a>
#### «Reloj» terminó en rojo

- **Qué significa:** las tres últimas vueltas del Reloj fallaron.
- **¿Afecta al cliente?** Puede que sí, mañana: sin Reloj, GitHub lanza la búsqueda con muchas horas de retraso.
- **El paso:** GitHub → **Actions** → **Reloj** → **Run workflow** → **Run workflow**. Si vuelve a salir en rojo,
  [llama a un desarrollador](#llamar-desarrollador).

<a id="parado-reloj"></a>
#### «Reloj» lleva más de 3 horas sin terminar bien

- **Qué significa:** el Reloj se detuvo. Es normal que una vuelta esté «Waiting» (esperando) unos 30 minutos.
- **¿Afecta al cliente?** Igual que el anterior.
- **El paso:** GitHub → **Actions** → **Reloj** → **Run workflow** → **Run workflow**.

<a id="desactivado-reloj"></a>
#### «Reloj» está desactivado en GitHub

- **El paso:** GitHub → **Actions** → **Reloj** → **«Enable workflow»** y después **Run workflow**. Luego da el paso
  de [días sin cambios](#commit).

### La copia de seguridad semanal

Cada domingo se guarda una copia cifrada en el bucket privado `respaldos` de Supabase. Con Supabase Pro (variable
`SUPABASE_PLAN` en `pro`) quedan las **8 últimas** (unas 8 semanas, ~0,8 GB de los 100 GB del plan); en el plan
gratuito, las 2 últimas. Las más viejas se borran solas al subir la nueva; nunca se borra la última buena.

<a id="rojo-respaldo"></a>
#### «Copia de seguridad semanal» terminó en rojo

- **Qué significa:** la copia de los domingos falló.
- **¿Afecta al cliente?** No, pero si se pierde la base no habría una copia reciente para recuperarla.
- **El paso:** GitHub → **Actions** → **Copia de seguridad semanal** → **Run workflow** → **Run workflow**. Si vuelve
  a salir en rojo, [llama a un desarrollador](#llamar-desarrollador). Si a la vez hay un aviso de
  [espacio de las copias](#storage), resuelve ese primero.

<a id="parado-respaldo"></a>
#### «Copia de seguridad semanal» lleva más de 192 horas sin terminar bien

- **Qué significa:** hace más de 8 días que no hay una copia buena.
- **El paso:** el mismo de [la copia en rojo](#rojo-respaldo).

<a id="desactivado-respaldo"></a>
#### «Copia de seguridad semanal» está desactivado en GitHub

- **El paso:** GitHub → **Actions** → **Copia de seguridad semanal** → **«Enable workflow»**. Luego da el paso de
  [días sin cambios](#commit).

### Espacio y límites

El Vigía mide contra el plan de Supabase que dice la variable `SUPABASE_PLAN` de GitHub (Settings → Secrets and
variables → Actions → pestaña **Variables**): sin ella, o con `free`, usa los límites del plan gratuito (500 MB y
1 GB); con `pro`, los del plan Pro (8 GB y 100 GB). Si el proyecto ya está en Pro y te llega un aviso de «sus 500 MB»
o «1 GB», falta poner esa variable en `pro`: Variables → **New repository variable** (o el lápiz si ya existe) →
nombre `SUPABASE_PLAN`, valor `pro`.

<a id="base"></a>
#### La base de Supabase ocupa el N % de sus 500 MB (plan gratuito)

- **Qué significa:** la base de datos se está llenando. El plan gratuito de Supabase permite 500 MB.
- **¿Afecta al cliente?** Todavía no. Si llega al 95 % o más, Supabase la deja en «solo lectura»: la búsqueda falla y
  el cliente se queda sin vacantes.
- **El paso (una decisión con costo):** pasar a **Supabase Pro**, unos **USD 25 al mes** (8 GB de base y copias
  diarias). Supabase → arriba a la izquierda, tu organización → **Billing** → **Change plan** → **Pro**. Hace falta
  una tarjeta. Si el proyecto se va a pasar a una cuenta Pro del cliente, [llama a un
  desarrollador](#llamar-desarrollador) para el traspaso ([ENTREGA_AL_CLIENTE.md](ENTREGA_AL_CLIENTE.md)).
- Con **AVISO** tienes unas semanas; con **URGENTE**, hazlo esta misma semana.

<a id="storage"></a>
#### Las copias de seguridad ocupan el N % de 1 GB de Storage (plan gratuito)

- **Qué significa:** las copias cifradas se guardan en Supabase, que en el plan gratuito da 1 GB.
- **¿Afecta al cliente?** No directamente. Si se llena, la copia semanal falla y además puede fallar la instalación de
  una actualización, y entonces la búsqueda sale en rojo.
- **El paso:** el mismo que el de [la base llena](#base): pasar a Supabase Pro (incluye 100 GB).
- **Solo si no puedes pagar Pro y está en URGENTE:** Supabase → **Storage** → **respaldos** → carpeta **semanal**.
  Dentro hay carpetas con nombre de fecha (`AAAA-MM-DD_…`). Normalmente hay solo dos y entonces **no borres nada**.
  Si hay **tres o más**, borra **solo la de fecha más antigua**, para que queden al menos dos. Nunca borres nada fuera de `semanal`.
  Si dudas, [llama a un desarrollador](#llamar-desarrollador).

<a id="base-pro"></a>
#### La base de Supabase ocupa el N % de los 8 GB que incluye el plan Pro

- **Qué significa:** la base crece. El plan Pro incluye 8 GB de disco por proyecto. Al pasarlos, el disco **crece
  solo** y Supabase **empieza a cobrar** lo que pase de 8 GB (unos USD 0,125 por GB al mes, según su
  [documentación](https://supabase.com/docs/guides/platform/manage-your-usage/disk-size), consultada el 29 nov 2026).
  Si en la organización está activado el **tope de gasto** («Spend Cap», en Organization → Billing → Cost Control),
  en vez de cobrar Supabase avisa por correo y, si se sigue pasando, **limita el proyecto**.
- **¿Afecta al cliente?** Con AVISO, no. Lo que cambia es la factura (o, con el tope de gasto, el riesgo de que el
  proyecto quede limitado).
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) para ver si se puede liberar espacio. Si no, decide si
  aceptas el costo extra. Con **AVISO** tienes semanas; con **URGENTE**, hazlo esta semana.

<a id="storage-pro"></a>
#### Las copias de seguridad ocupan el N % de los 100 GB de Storage que incluye el plan Pro

- **Qué significa:** el plan Pro incluye 100 GB de Storage. Al pasarlos, Supabase **empieza a cobrar** el exceso
  (unos USD 0,021 por GB al mes, [documentación](https://supabase.com/docs/guides/platform/manage-your-usage/storage-size),
  consultada el 29 nov 2026), o limita el proyecto si el tope de gasto está activado.
- **¿Afecta al cliente?** No directamente. Las copias crecen unos 23 MB por semana: este aviso no debería llegar en
  muchos años. Si llega, algo raro pasa con las copias.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador). **No borres copias** por tu cuenta.

<a id="publicado"></a>
#### El archivo más grande de la rama «publicado» ocupa el N % de los 100 MB que admite GitHub

- **Qué significa:** la memoria de las búsquedas crece. GitHub no acepta archivos de más de 100 MB.
- **¿Afecta al cliente?** Todavía no. Si se pasa del 100 %, todas las búsquedas salen en rojo.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador). Con AVISO tiene semanas; con URGENTE, días.
  **No borres ni edites la rama `publicado`.**

<a id="commit"></a>
#### Hace N días que no hay cambios en «main»

- **Qué significa:** en un repositorio público, GitHub apaga las tareas programadas a los 60 días sin cambios. El
  Vigía avisa a los 30 (urgente a los 50). Además, el Reloj y el Vigía reactivan solos cualquier flujo que GitHub
  apague por inactividad (aviso [no se pudo reactivar](#reactivar-fallo) si fallan). **Normalmente esto se hace solo** (flujo **Repo vivo**, días 1 y 15, y el
  Reloj lo pide si hace falta); **si te llega este aviso, el flujo Repo vivo falló.** Mira primero Actions → **Repo
  vivo**: si está en rojo o desactivado, avisa a un desarrollador (no tiene prisa: tienes días) y haz el paso de
  abajo, que es el de siempre.
- **¿Afecta al cliente?** Si llega a los 60 días, sí: se apaga todo, también el Reloj y el propio Vigía.
- **El paso (2 minutos):**
  1. GitHub → pestaña **Code** → carpeta **datos** → archivo **caducidades.yaml**.
  2. Arriba a la derecha del archivo, el **lápiz** («Edit this file»).
  3. Cambia la fecha de la línea `revisado:` por la de hoy, con el mismo formato (por ejemplo `revisado: 2027-01-15`).
     No cambies nada más.
  4. Pulsa **Commit changes…**, deja marcado **Commit directly to the main branch** y pulsa **Commit changes**.
  5. Si GitHub no te deja hacerlo directo, elige **Create a new branch…**, pulsa **Propose changes**, después
     **Create pull request** y por último **Merge pull request**. Este es el único cambio que puedes aceptar tú
     solo, porque lo hiciste tú y solo cambia esa fecha.

### Fechas que caducan (datos/caducidades.yaml)

El aviso dice el nombre, la fecha y el paso. Aquí está cada fecha que se vigila hoy. Quien añada una fecha nueva al
archivo tiene que añadir aquí su sección (las pruebas del proyecto lo exigen). Si faltara, vale el paso que trae el
propio aviso.

<a id="caduca-python-3-12"></a>
#### «Python 3.12» caduca el 2028-10-31

- **Qué significa:** se acaba el soporte de seguridad del lenguaje en el que está escrito el buscador. El aviso llega
  6 meses antes (hacia mayo de 2028).
- **¿Afecta al cliente?** No ese día: todo sigue funcionando. Es un riesgo de seguridad que crece con el tiempo.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) para que pase el proyecto a una versión nueva. Tiene
  6 meses.

<a id="caduca-node-24"></a>
#### «Node 24» caduca el 2028-04-30

- Lo mismo que Python, pero para el panel. El aviso llega hacia noviembre de 2027.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador). Tiene 6 meses.

<a id="caduca-debian-12-bookworm-del-panel"></a>
#### «Debian 12 (bookworm) del panel» caduca el 2028-06-30

- Lo mismo, para el sistema sobre el que corre el panel en Render. El aviso llega hacia enero de 2028.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador). Tiene 6 meses.

<a id="caduca-otra"></a>
#### Cualquier otra fecha de la lista

- Da el paso que trae el propio aviso. Si no lo entiendes, [llama a un desarrollador](#llamar-desarrollador) con la
  fecha que dice el aviso.

<a id="caduca-clave-antigua-service-role-de-supabase-supabase-secret-key"></a>
#### «Clave antigua service_role de Supabase (SUPABASE_SECRET_KEY)» caduca el 2027-01-01

- **Qué significa:** Supabase retira las claves antiguas (`service_role`) «a principios de 2027», sin día exacto
  ([documentación](https://supabase.com/docs/guides/api/api-keys), consultada el 29 nov 2026). Por prudencia se toma
  el 1 de enero. El Vigía **solo** muestra este aviso si la clave que usa el sistema todavía es de las antiguas (las
  nuevas empiezan por `sb_secret_`); si ya es nueva, no sale nunca.
- **¿Afecta al cliente?** Ese día, **sí, y mucho**: la búsqueda y el panel dejan de poder leer la base. Antes, nada.
- **El paso (unos 15 minutos, con calma):**
  1. Supabase → el proyecto → **Project Settings** → **API Keys** → pestaña de las claves nuevas → en **Secret keys**,
     **Add new secret key** (o copia la que ya exista, que empieza por `sb_secret_`). Guárdala **primero en el gestor**.
  2. GitHub → **Settings** → **Secrets and variables** → **Actions** → `SUPABASE_SECRET_KEY` → **Update** → pega la
     clave nueva.
  3. Render → el servicio del panel → **Environment** → `SUPABASE_SECRET_KEY` → pega la **misma** clave → **Save
     changes**. Las dos tienen que ser iguales: si cambias solo una, falla la otra parte.
  4. Comprueba: abre el panel (se ven los clientes) y, en GitHub → Actions → **Vigía de avisos** → **Run workflow**:
     al terminar, este aviso ya no sale. **Ojo:** el Vigía solo mira la clave de GitHub. El aviso se va aunque en
     Render siga la antigua, así que no te saltes el paso 3.
  5. **No desactives** la clave antigua en Supabase hasta que todo lleve unos días funcionando con la nueva.
  Si algo no va bien, vuelve a pegar la clave anterior (la tienes en el gestor) y
  [llama a un desarrollador](#llamar-desarrollador).

<a id="caduca-llave-de-buscar-ahora-github-acciones-token"></a>
#### «Llave de Buscar ahora (GITHUB_ACCIONES_TOKEN)» caduca el 2027-12-02

- **Qué significa:** es la llave de GitHub que usa el botón **«Buscar ahora»** del panel. Se creó el día de la
  entrega con caducidad de un año. Además, GitHub borra cualquier llave que pasa un año sin usarse
  ([documentación](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/token-expiration-and-revocation)).
  El aviso llega 30 días antes y ya sale como URGENTE (es una clave).
- **¿Afecta al cliente?** Poco: solo deja de funcionar «Buscar ahora». La búsqueda de cada mañana sigue igual.
- **El paso (10 minutos):** crea una llave nueva con los pasos de [«Buscar ahora» no aparece](#buscar-ahora)
  (caducidad: un año) y pégala en Render. Después cambia la fecha de esta línea en `datos/caducidades.yaml` por la
  nueva fecha de caducidad, igual que se cambia `revisado` en [días sin cambios](#commit) (lápiz → cambia solo la
  línea `fecha:` debajo de «Llave de Buscar ahora» → **Commit changes**). Si no cambias la fecha, el aviso sigue
  saliendo.

### «No se pudo comprobar…»

El Vigía no pudo medir algo. No quiere decir que esté roto, sino que nadie lo está vigilando. Si sale **un solo día**,
suele ser un fallo pasajero de GitHub o de Supabase: espera a mañana. Si sale **dos días seguidos**, da el paso de
abajo.

<a id="no-medido-corridas"></a>
#### No se pudo comprobar el estado de las corridas

- **El paso:** si se repite, [llama a un desarrollador](#llamar-desarrollador). Mientras tanto, mira tú mismo en
  GitHub → **Actions** que «Bodega nocturna» tenga una corrida verde de hoy.

<a id="no-medido-flujos"></a>
#### No se pudo comprobar si los flujos están activos

- **El paso:** mira GitHub → **Actions**: un flujo apagado sale en gris con «disabled». Si alguno lo está, pulsa
  **«Enable workflow»**. Si se repite, [llama a un desarrollador](#llamar-desarrollador).

<a id="no-medido-base"></a>
#### No se pudo comprobar el tamaño de la base

- **Qué puede ser:** que el proyecto de Supabase esté **pausado** (el plan gratuito lo pausa tras una semana sin uso)
  o que haya cambiado la contraseña de la base.
- **El paso:** entra en Supabase y abre el proyecto. Si dice **«Project is paused»**, pulsa **«Restore project»** y
  espera unos minutos. Si no está pausado y el aviso se repite, [llama a un desarrollador](#llamar-desarrollador).

<a id="no-medido-storage"></a>
#### No se pudo comprobar el espacio de las copias

- **El paso:** el mismo que el anterior: revisa si el proyecto de Supabase está pausado. Si no lo está y se repite,
  [llama a un desarrollador](#llamar-desarrollador).

<a id="no-medido-publicado"></a>
#### No se pudo comprobar el tamaño de la rama «publicado»

- **El paso:** si se repite, [llama a un desarrollador](#llamar-desarrollador). No toques la rama `publicado`.

<a id="no-medido-commit"></a>
#### No se pudo comprobar el último cambio de «main»

- **El paso:** si se repite, haz de todos modos el paso de [días sin cambios](#commit) una vez al mes hasta que un
  desarrollador lo revise.

<a id="no-medido-caducidades"></a>
#### No se pudo comprobar la lista de caducidades

- **Qué puede ser:** alguien editó `datos/caducidades.yaml` y dejó una fecha mal escrita o un texto con «@», «/» o un
  enlace (no se permiten porque el aviso es público).
- **El paso:** GitHub → **Code** → **datos** → **caducidades.yaml** → botón **History**: mira qué cambió en el último
  cambio y déjalo como estaba. Si no lo ves claro, [llama a un desarrollador](#llamar-desarrollador).

<a id="no-medido-fuentes"></a>
#### No se pudo comprobar las vacantes de cada fuente

- **Qué significa:** el Vigía no pudo leer el resumen de la última búsqueda (cuántas vacantes trajo cada portal).
- **El paso:** si se repite dos días, [llama a un desarrollador](#llamar-desarrollador). No toques la rama
  `publicado`.

<a id="fuente-en-cero"></a>
### La fuente «…» no trajo ninguna vacante en las últimas N búsquedas, sin dar error

- **Qué significa:** un portal de empleo (por ejemplo «Torre» o «Computrabajo») lleva al menos 3 búsquedas completas
  seguidas sin traer ni una vacante, y sin dar error. Casi siempre es que **el portal cambió** su página y el sistema
  ya no la entiende. El Vigía mira una vez al día la última búsqueda completa (no cuenta «Buscar ahora» para quien
  falta), así que el aviso llega a los 3 días, más o menos. Si el portal la bloqueó o dio error, no cuenta: eso no es
  «en cero sin error».
- **¿Afecta al cliente?** Poco y poco a poco: los demás portales siguen funcionando. Afecta más a los clientes del
  país de ese portal.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) esta semana y dile el nombre de la fuente. Él usa
  las herramientas `diagnostico` o `nueva-fuente`. Si el portal vuelve a traer vacantes, el aviso se va solo.
- **Si la fuente se apagó a propósito** (su presupuesto en 0 en `datos/config.yaml`, como Jobgether desde el 24 dic),
  el Vigía la olvida y el aviso se va solo tras la siguiente Bodega completa (P-24.2). Una fuente que se detiene por
  falta de crédito (Apify) no se olvida: conserva su cuenta.
- **Si la fuente es LinkedIn:** lee antes [LinkedIn deja de traer vacantes](#linkedin-sin-vacantes): hay cosas que no
  se deben hacer.
- **Desde el 1 dic (P-21.33)** el Vigía lee la salud de la **Bodega completa** (`datos/salud_bodega_completa.json`; la
  segunda pasada y «Buscar ahora» para unos perfiles no la pisan) y cuenta como mucho **una búsqueda por día**. También
  vigila por separado partes de una fuente, con el nombre entre paréntesis:
  - «Portales de empresas (hiringroom)», «(gupy)», «(breezy)»… — cada sistema de portales de empresas (ver
    [HiringRoom, Gupy o Breezy dejan de leerse](#portales-ats)). Un sistema con menos de 3 portales leídos no cuenta
    como cero: unas pocas empresas pueden no tener vacantes ese día.
  - «Computrabajo (barrido remoto)» y «Bumeran y portales hermanos (barrido remoto)» — ver
    [Barridos remotos](#barridos-remotos). ZonaJobs va dentro de «Bumeran y portales hermanos»: no se nombra aparte en
    el aviso porque diría en qué país hay clientes (el issue es público).
- Si la fuente da error o la bloquean, el aviso es otro: [dio error o quedó bloqueada](#fuente-con-error).

<a id="fuente-con-error"></a>
### La fuente «…» dio error o quedó bloqueada en las últimas N búsquedas

- **Qué significa:** un portal (o una parte suya, con el nombre entre paréntesis) lleva al menos **2 búsquedas
  completas seguidas, en días distintos,** fallando: el código dio error, el portal la bloqueó (403/429, un desafío
  anti-bot) o fallaron **todas** sus peticiones. Un error de una sola noche no avisa (pasa a veces y se arregla solo).
  Si un día vuelve a traer vacantes, la cuenta empieza de cero y el aviso se va solo.
- **¿Afecta al cliente?** Poco y poco a poco: los demás portales siguen. Afecta más a los clientes del país de ese
  portal.
- **Qué mirar:** en la rama `publicado`, `datos/salud_bodega_completa.json` → `fuentes` → el nombre de la fuente:
  `error` (solo el tipo, por ejemplo `ConnectTimeout`), `bloqueada`, `descartadas` → `bloqueos` mayor que 0 con
  `avisos` en 0 (P-24.2), o `fallidas` igual a `busquedas` (en Jobgether `consultas_fallidas` igual a `consultas`; en Portales de empresas `por_sistema` → el sistema → `leidos` en 0 y
  `fallidos` > 0; en un barrido, `barrido_remoto` → `fallidas` igual a `peticiones` o `paginas`).
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) esta semana y dile el nombre de la fuente. **Nunca se
  intenta saltar un bloqueo** (ni cookies, ni sesión, ni otro ritmo): si el portal prohíbe el uso en su robots.txt o
  pone un desafío anti-bot permanente, esa fuente se apaga desde `datos/config.yaml` (cada sección de abajo dice cómo).
- **Si es Computrabajo, Elempleo o Bumeran:** mira antes [la cobertura profunda](#cobertura-profunda) (se puede bajar
  el ritmo sin tocar mucho código). **Si es LinkedIn:** [LinkedIn deja de traer vacantes](#linkedin-sin-vacantes).

<a id="linkedin-sin-vacantes"></a>
### LinkedIn deja de traer vacantes

LinkedIn público es la fuente que más vacantes trae (cerca del 80 % de lo que se entrega). Es la que más pesa y la que
más puede fallar.

- **Cómo se reconoce:**
  - Te llega el aviso del Vigía [«La fuente … no trajo ninguna vacante»](#fuente-en-cero) con el nombre **LinkedIn**.
  - O en el panel los clientes reciben **muchas menos vacantes** que de costumbre, varios días seguidos, sin ningún
    aviso rojo.
- **Qué significa:** LinkedIn nos bloqueó o cambió su página. Su `robots.txt` no permite este uso; Oscar decidió
  seguir usándola igual, sabiendo que podía pasar (riesgo conocido). Los demás portales siguen funcionando, pero traen
  menos, sobre todo para quien solo acepta español.
- **Qué NO hacer:**
  - **No inicies sesión** en LinkedIn con ninguna cuenta para «arreglarlo».
  - **No pongas cookies** ni claves de LinkedIn en ningún sitio (GitHub, Render, Supabase).
  - **No subas el ritmo** ni acortes las esperas del sistema: eso empeora el bloqueo. Desde el 30 nov hay una
    **prueba** de un ritmo más rápido en la Bodega: si LinkedIn deja de traer vacantes, lo primero es apagarla
    (`activo: false`, ver [LinkedIn nos bloqueó o trae menos de 400](#linkedin-ritmo)).
  - No lances la Bodega una y otra vez esperando que vuelva.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) y dale **la fecha en que empezó** y **el enlace de la
  corrida** de la Bodega (Actions → Bodega nocturna → la última). Con eso decide.
- **Opciones que tendrá el desarrollador:** un respaldo automático con Apify (de pago, pensado para después del
  traspaso), sumar más fuentes en español, o esperar si el bloqueo es pasajero.

<a id="linkedin-ritmo"></a>
### LinkedIn nos bloqueó del todo, o trajo menos de 400 vacantes varios días seguidos

Desde el 30 nov, por decisión de Oscar, la Bodega pide a LinkedIn al ritmo de la captura horaria: ante un freno (un
«429») espera 5–10 segundos en vez de un minuto, y tras 4 frenos seguidos descansa 2 minutos y medio. Con este ritmo
un día normal trae unas 1.000 vacantes; uno frenado, unas 250; el ritmo viejo traía unas 455 de media. Si en una
corrida LinkedIn frena mucho, la Bodega vuelve sola al ritmo de antes el resto de esa corrida y al día siguiente
prueba otra vez el nuevo. **Esa vuelta atrás suelta es normal y no avisa** (P-24.2, 24 dic).

- **Cuándo avisa el Vigía (no es urgente):**
  - «LinkedIn nos bloqueó del todo (bloqueo duro)»: en la última Bodega LinkedIn respondió con un **bloqueo duro**
    (código 999, un captcha o la página de iniciar sesión). Avisa aunque el ritmo nuevo ya esté apagado.
  - «LinkedIn trajo menos de 400 vacantes en cada una de las últimas N búsquedas»: varias Bodegas seguidas (3, en
    `datos/config.yaml` → `vigia_linkedin`) por debajo del ritmo viejo.
- **Regla de vuelta atrás de Oscar (24 dic, P-24.4):** desde el 24 dic el ritmo nuevo solo se devuelve tras 60 peticiones
  (`devolver_desde: 60` en `datos/config.yaml`; antes 20). Vuelve a **20** si ocurre cualquiera de estas tres cosas:
  un bloqueo duro; en la semana siguiente, algún día LinkedIn trae menos avisos que un día frenado de antes (~250) sin
  haberse devuelto; o `por_idioma.es` baja dos días seguidos. Un bloqueo duro sigue devolviendo el ritmo al momento.
- **¿Afecta al cliente?** Algo: llegan menos vacantes de LinkedIn mientras dure.
- **Qué mirar** (en la rama `publicado`, archivo `datos/salud_bodega_completa.json`, dentro de `fuentes` →
  `LinkedIn`):
  - `bloqueos_duros`: debe ser **0**.
  - `avisos`: cuántas trajo; `ritmo_devuelto` y `ritmo_motivo` dicen si volvió al ritmo de antes y por qué.
  - `peticiones` y `bloqueos_429`: si `bloqueos_429` pasa de la mitad de `peticiones`, LinkedIn está frenando mucho.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) con el enlace del issue. **Solo** si los bloqueos
  duros se repiten o LinkedIn sigue por debajo de ~400 vacantes varios días, el ritmo nuevo se apaga sin tocar código:
  1. GitHub → el repositorio → carpeta `datos` → `config.yaml` → el lápiz (editar).
  2. Busca la sección `linkedin_ritmo:` y cambia `activo: true` por `activo: false`.
  3. Pulsa **«Commit changes»**. Desde la siguiente Bodega todo vuelve exactamente a como era antes del 30 nov.
  Un día frenado suelto **no** es motivo para apagarlo: apagado, todos los días serían como el ritmo viejo (~455).
- **No hagas:** no bajes `espera_429` ni `descanso`, ni pongas cookies o sesión de LinkedIn. Para volver a probar el
  ritmo nuevo más adelante, [llama a un desarrollador](#llamar-desarrollador).

<a id="posts-sin-leer"></a>
### La Bodega no pudo leer los posts de LinkedIn en las últimas N búsquedas

Al final de cada búsqueda, a quien sigue por debajo de su meta se le completan vacantes con posts de LinkedIn que ya
están guardados en la base. Si esa lectura falla, ese día **nadie recibe posts** (las vacantes normales sí llegan y la
Bodega termina en verde). Un fallo suelto no avisa; dos búsquedas completas seguidas, sí (P-24.8, 24 dic).

- **¿Afecta al cliente?** Algo: quien va corto recibe menos ese día.
- **Qué mirar:** en la rama `publicado`, archivo `datos/salud_bodega_completa.json`, el campo `posts_fallidos` (1 =
  falló). En el registro de la Bodega, la línea `[aviso] ejecutor:334 …` dice la causa: `HTTP 500 57014` es que
  Supabase cortó la consulta por tiempo (el índice de la migración 027 lo evita; si vuelve, la tabla creció mucho).
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) con el enlace del issue y esa línea del registro.
- **No hagas:** no borres posts ni vacantes de la base para que la lectura vaya más rápido.

<a id="agregador-jobgether"></a>
<a id="semilla-de-reclutadores"></a>

### Semilla de reclutadores: cómo relanzarla (opcional, una vez al mes como mucho)

- **Qué es (P-21.38):** Apify está en el plan gratis (USD 5 al mes). Cada día la Bodega sigue los posts de los
  reclutadores y empresas que ya publicaron ofertas en español (lo más rentable: unos 6 de cada 10 de sus posts son
  ofertas). La **semilla** es una búsqueda única que descubre muchos de esos reclutadores (hasta 300 en el registro).
- **Estado al entregar:** ya corrió el 1 dic (registro con 30 reclutadores, guardado en la base). La próxima, si
  hace falta, desde el 21 dic.
- **Cuándo relanzarla:** solo si quieres sumar reclutadores nuevos (p. ej. llegaron clientes de otros países o
  cargos). No hace falta: los reclutadores nuevos también entran solos con la búsqueda de cada día.
- **El paso:** GitHub → Actions → **Semilla de reclutadores** → **Run workflow** (dejar `tope_usd` vacío = USD 1,5)
  → **Run workflow**. Debe terminar en **verde**. Si corrió hace menos de 20 días, no repite (sale el aviso; marcar
  «forzar» solo si de verdad quieres repetirla).
- **Cuánto cuesta:** como mucho USD 1,5, dentro de los USD 5 del mes. El resto del mes se reparte solo entre los días
  que quedan (el seguimiento diario baja un poco esos días), así que nunca se pasa del mes ni bloquea la cuenta.
- **Avisos posibles (verde, no son averías):** «Apify no tiene más saldo este mes» (la cuenta ya gastó: se para
  sola y guarda lo encontrado), «ya corrió una semilla hace menos de 20 días», «no hay una versión vigente del panel».
  **Rojo** solo si Apify rechaza la llave (`APIFY_TOKEN`: cambiarla en los secretos) o Supabase no responde (reintentar
  más tarde; si sigue, [llama a un desarrollador](#llamar-desarrollador)).

### Jobgether (agregador de la lista blanca) deja de traer vacantes o se bloquea

> **Apagado desde el 24 dic (P-24.2):** `jobgether_fichas: 0`. Desde el 12 dic su ficha `/offer/` responde con el
> desafío anti-bot de Cloudflare (también fuera de GitHub) y su API no trae el enlace original; aun cuando funcionaba
> traía 0–3 vacantes al día. No hay que vigilarlo. Se reactiva (p. ej. `jobgether_fichas: 80`) solo si un desarrollador
> comprueba que su API trae el enlace original o que la ficha vuelve a abrir sin desafío. Lo de abajo vale entonces.

- **Qué es:** Jobgether es un sitio que junta avisos de otros. Solo se usa para **descubrir** el aviso original de la
  empresa (Pandapé de Computrabajo, Workable, Gupy…); nunca se entrega su enlace. Trae sobre todo atención al cliente,
  ventas y cobranza remotas en español (Perú, Colombia, México).
- **Cómo se reconoce:** el aviso del Vigía [«La fuente … no trajo ninguna vacante»](#fuente-en-cero) con el nombre
  **Jobgether**, o en la salud de la Bodega (`reportes/salud_bodega.json` → «Jobgether») `consultas_fallidas` igual a
  `consultas`, o `descartadas.bloqueos` alto y `avisos` en 0.
- **¿Afecta al cliente?** Poco: las demás fuentes siguen. Si se cae, se pierden unas pocas vacantes en español al día.
- **Qué hace el sistema solo:** ante 4 bloqueos seguidos (403/429) deja de abrir fichas esa noche, sin avería; la
  noche siguiente vuelve a intentar. Una oferta ya abierta no se reabre en 45 días.
- **El paso:** no hay que hacer nada si pasa un día. Si sigue 3 días o más, [llama a un desarrollador](#llamar-desarrollador):
  debe mirar si su robots.txt sigue permitiendo `/astroapi/ai/jobs.json` y `/offer/`, y si la ficha sigue trayendo el
  enlace original (`data-offer` → `applyUrl`). **Si el robots.txt ya no lo permite o aparece un desafío anti-bot, se
  apaga** poniendo `jobgether_fichas: 0` en `datos/config.yaml` (no se intenta saltar el bloqueo).
- **IxDF** (otro agregador aprobado) no se lee: su robots.txt prohíbe el camino al aviso original. No hay nada que
  vigilar ahí.

<a id="portales-ats"></a>
### Portales de empresas: HiringRoom, Gupy o Breezy dejan de leerse

- **Qué es:** desde la P-21.18 «Portales de empresas» también lee los portales de empleo de empresas de LATAM en
  HiringRoom, Gupy y Breezy (Stefanini, BancoEstado, Clarín, Alsea, Topaz…). HiringRoom y Gupy no tienen API: se lee
  la página pública del portal, y si esos sistemas cambian su página puede dejar de entenderse.
- **Cómo se reconoce:** desde el 1 dic (P-21.33) el Vigía avisa solo: [«La fuente … dio error»](#fuente-con-error) o
  [«… no trajo ninguna vacante»](#fuente-en-cero) con el nombre «Portales de empresas (hiringroom)», «(gupy)» o
  «(breezy)». A mano: en `datos/salud_bodega_completa.json` de la rama `publicado` → «Portales de empresas» →
  `por_sistema` (ahora es público: solo el nombre del sistema y cifras), el sistema tiene `leidos` en 0 y `fallidos`
  > 0, o `avisos` en 0, varias noches seguidas. Si solo `omitidos` sube, es el tope de tiempo (no es avería).
- **¿Afecta al cliente?** Poco: son unas 5 vacantes nuevas al día en español entre los tres; las demás fuentes siguen.
  Un portal que no se lee no da nada por cerrado.
- **Qué hace el sistema solo:** un portal que no responde o no se entiende cuenta como fallido esa noche y se reintenta
  la siguiente. Si un portal de HiringRoom tiene más de 300 avisos, se lee en parte y no se toma como completo.
- **El paso:** si pasa 3 noches o más, [llama a un desarrollador](#llamar-desarrollador): debe mirar si el portal
  cambió de forma (HiringRoom: `let totalVacancies` o el JSON-LD `ItemList`; Gupy: `__NEXT_DATA__` → `jobs`) y si el
  robots.txt de ese sistema sigue sin prohibir esas páginas. **Si el robots.txt lo prohíbe o aparece un desafío
  anti-bot, ese sistema se deja de leer** (no se intenta saltar el bloqueo).

<a id="barridos-remotos"></a>
### Barridos remotos (Bumeran, ZonaJobs, Computrabajo) traen cero o fallan

- **Qué es:** desde la P-21.21, antes de buscar por cargo, Bumeran y sus hermanos (también ZonaJobs en Argentina) y
  Computrabajo leen la lista de **todas** las vacantes remotas del país (sin palabra clave) y se quedan con las de los
  cargos buscados. Solo se hace en los países donde alguien acepta remoto.
- **Cómo se reconoce:** desde el 1 dic (P-21.33) el Vigía avisa solo con el nombre «Computrabajo (barrido remoto)» o
  «Bumeran y portales hermanos (barrido remoto)» ([error](#fuente-con-error) o [en cero](#fuente-en-cero)). A mano: en
  la salud de la Bodega (`datos/salud_bodega_completa.json`) → «Bumeran y portales hermanos» o «Computrabajo» →
  `barrido_remoto`: `fallidas` igual a `peticiones` (o `paginas`) varias noches, o
  `avisos` en 0 cuando antes había decenas. `del_cargo` en 0 con `avisos` altos no es avería: ese día no hubo remotas
  de los cargos buscados.
- **¿Afecta al cliente?** Poco: son unas pocas remotas al día por país; las búsquedas por cargo siguen igual y un fallo
  del barrido no deja al portal en descanso.
- **El paso:** si pasa 3 noches o más, [llama a un desarrollador](#llamar-desarrollador): debe mirar si cambió la API
  (`/api/avisos/searchV2` con `query` vacía) o la página `/empleos-en-remoto`, y si el robots.txt sigue permitiéndolo.
  **Si el robots.txt lo prohíbe o aparece un desafío anti-bot, el barrido se apaga** (no se intenta saltar).

<a id="cobertura-profunda"></a>
### Computrabajo, Elempleo o Bumeran se bloquean tras la cobertura profunda (P-21.26)

- **Qué es:** desde el 1 dic la Bodega pide más en esas fuentes (Computrabajo ~400 páginas y 600 fichas, Elempleo ~90
  páginas, Bumeran 6 nombres por combinación, Indeed hasta 1.000 búsquedas), con las mismas pausas.
- **Cómo se reconoce:** en `datos/salud_bodega_completa.json` de la rama `publicado` (la salud de la última Bodega
  completa; ya no la pisa la segunda pasada) → la fuente → `fallidas` cerca de `busquedas`, o `busquedas` muy por
  debajo del presupuesto con pocos segundos (se cortó tras 4 bloqueos seguidos). En Computrabajo, `sin_visitar` alto
  dice cuántas combinaciones quedaron sin visitar esa noche. Si una fuente pasa de ~40 min (`segundos` > 2.400), empieza
  a alargar la Bodega.
- **¿Afecta al cliente?** Ese día llegan menos vacantes de esa fuente; las demás siguen. Un bloqueo nunca se salta.
- **El paso — bajarlo sin tocar mucho código:** si pasa 2 noches seguidas, [llama a un desarrollador](#llamar-desarrollador)
  para bajar en `panel/ejecutor.py` el presupuesto de esa fuente al de antes (Computrabajo 90, Elempleo 30, Bumeran
  240, Indeed 400) o, en `buscador/fuentes/jobint.py`, `NOMBRES, NOMBRES_ES = 3, 6`. Las fichas se bajan en
  `datos/config.yaml` (`computrabajo_fichas: 300`, `elempleo_fichas: 80`) y el refuerzo de esas fuentes se apaga
  poniendo a 0 `computrabajo_busquedas`, `jobint_busquedas` o `elempleo_busquedas` dentro de `refuerzo:`.

### Trabajando.com o Tecoloco dejan de traer vacantes

- **Qué es:** dos portales donde se postula en el mismo sitio (P-21.22): Trabajando.com (Chile) y Tecoloco (El
  Salvador, Guatemala, Honduras, Nicaragua, Costa Rica y República Dominicana). Se leen como Hireline: la lista de
  avisos que el portal publica (sitemap) y la ficha de cada uno.
- **Cómo se reconoce:** el aviso del Vigía [«La fuente … no trajo ninguna vacante»](#fuente-en-cero) con el nombre
  **Trabajando** o **Tecoloco**, o en la salud de la Bodega (`reportes/salud_bodega.json`) `sitemaps_fallidos` igual al
  número de países (1 en Trabajando, 6 en Tecoloco) o `candidatas` alto con `avisos` en 0.
- **¿Afecta al cliente?** Poco: las demás fuentes siguen (Computrabajo y Laborum también cubren Chile y Centroamérica).
- **Qué hace el sistema solo:** una ficha que no responde se salta; tras 4 bloqueos seguidos (403/429) deja de abrir
  fichas esa noche y vuelve a intentar la siguiente. Tecoloco está detrás de Cloudflare: si pone un desafío, se respeta.
- **El paso:** si pasa 3 noches o más, [llama a un desarrollador](#llamar-desarrollador): debe mirar si cambió la
  dirección del sitemap (Trabajando `sitemap-ofertas.xml`, Tecoloco `empleos.xml`), si la ficha sigue trayendo el
  `JobPosting` y si el robots.txt sigue permitiéndolo. **Si el robots.txt lo prohíbe o aparece un desafío anti-bot
  permanente, se apaga** poniendo `trabajando_fichas: 0` o `tecoloco_fichas: 0` en `datos/config.yaml` (no se intenta
  saltar el bloqueo).

<a id="vigia-callado"></a>
### Si el Vigía deja de funcionar (correo «Run failed: Vigía de avisos»)

- **Qué significa:** el Vigía no consiguió escribir su aviso en GitHub. Para que su silencio no parezca «todo bien»:
  - si no puede abrir ni comentar el aviso, su corrida termina **en rojo** y GitHub manda un correo «Run failed» a
    quien activó el flujo por última vez (en la entrega se deja a Andrés, ver
    [TRASPASO_PASO_A_PASO.md](TRASPASO_PASO_A_PASO.md));
  - si lleva **más de 2 días** sin terminar bien, el Reloj lo vuelve a pedir solo, a cualquier hora, hasta 3 veces al
    día, y lo deja anotado en su registro.
- **¿Afecta al cliente?** No directamente, pero mientras tanto nadie vigila: un fallo de la búsqueda podría pasar sin
  aviso.
- **El paso:** GitHub → **Actions** → **Vigía de avisos**. Si sale gris con «disabled», pulsa **«Enable workflow»**.
  Si no, pulsa **Run workflow** → **Run workflow**. Si vuelve a salir en rojo,
  [llama a un desarrollador](#llamar-desarrollador) con el enlace de esa corrida.
- Mientras tanto, mira tú en **Actions** que «Bodega nocturna» tenga una corrida verde cada mañana.

<a id="version-anterior"></a>
### La Bodega volvió a la versión anterior porque la nueva falló

- **Qué significa:** un cambio reciente del código rompió la búsqueda. El sistema, solo, la repitió **una vez** con la
  última versión que funcionó, y esa vez terminó bien.
- **¿Afecta al cliente?** Casi nada: sigue recibiendo sus vacantes, solo que unas horas más tarde ese día.
- **Cómo funciona el reintento:** cuando la búsqueda del día termina en rojo, el sistema la repite **una sola vez**
  ese día, nunca dos. Si el fallo vino de un cambio de código, la repite con la versión anterior. Si no se puede
  volver atrás sin riesgo (porque el cambio tocó la base de datos), o si el fallo no vino del código (un portal caído,
  un tropiezo de GitHub o de Supabase), la repite con la versión de hoy. Si ese reintento también sale en rojo, ese
  día no hay más intentos: verás el aviso [«Bodega nocturna» terminó en rojo](#rojo-bodega).
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) esta semana para que revise el último cambio. Mientras
  no se arregle, cada mañana la búsqueda falla primero y se repite después con la versión anterior (las vacantes
  llegan más tarde), y las mejoras nuevas no se usan.
- **Para el desarrollador** (P-23.2): con la versión anterior, «Preparar base y estado automáticamente» no aplica
  migraciones: solo comprueba que la base tiene las mismas que esa versión; si no, la corrida para con «Versión
  anterior (etiqueta ultima-buena): las migraciones instaladas en la base no coinciden…» y no busca. Este arreglo solo
  funciona cuando `ultima-buena` apunta a un commit que ya lo tiene (desde la primera búsqueda buena tras fusionar
  la P-23.2); antes, el reintento con la versión anterior falla en ese paso con «La preparación real solo se ejecuta
  desde main» (3 dic).

<a id="version-buena-sin-marca"></a>
### La Bodega no está guardando su última versión buena

- **Qué significa:** cada vez que la búsqueda termina bien, el sistema apunta cuál fue la versión que funcionó (una
  marca llamada `ultima-buena`). Ese apunte no existe o lleva más de 7 días sin actualizarse aunque la búsqueda sí
  termina bien.
- **¿Afecta al cliente?** Hoy no: sigue recibiendo sus vacantes. El riesgo es para el futuro: si un cambio rompe la
  búsqueda, el sistema no podrá volver solo a la versión anterior y el cliente se quedaría sin vacantes ese día.
- **El paso:** [llama a un desarrollador](#llamar-desarrollador) (no es urgente: esta semana). Pásale también el
  enlace de la última corrida verde de «Bodega nocturna»: en ella, el paso «Marcar la última versión buena» dice por
  qué no se pudo apuntar.
- **No** crees, borres ni cambies tú la marca `ultima-buena` en GitHub.

<a id="reactivar-fallo"></a>
### «…» estaba apagado por GitHub por falta de actividad y no se pudo reactivar solo

- **Qué significa:** GitHub apaga las tareas programadas de un repositorio público tras 60 días sin actividad. Desde la
  P-18.8 el Reloj y el Vigía miran cada hora y cada día el estado real de **todos** los flujos y **reactivan solos** los
  que GitHub apagó por inactividad (dejan una línea en su registro). Este aviso sale cuando **no pudieron** (por
  ejemplo, un permiso que cambió o GitHub caído en ese momento). Un flujo que **tú o alguien apagó a propósito**
  nunca se reactiva solo: ese sale como «está desactivado en GitHub».
- **¿Afecta al cliente?** Sí, desde el día siguiente si el flujo es la Bodega, el Reloj o la copia semanal: esa tarea
  no correrá.
- **El paso (1 minuto):** GitHub → **Actions** → a la izquierda, el flujo que dice el aviso → **«Enable workflow»**.
  Si hay más de uno apagado, haz lo mismo con cada uno. Después da el paso de [días sin cambios](#commit), y si el aviso
  vuelve a salir [llama a un desarrollador](#llamar-desarrollador) con el enlace del issue.

<a id="otro-aviso"></a>
### Cualquier otro aviso

Si un aviso no tiene sección propia aquí, o dice «el Vigía encontró algo que no sabe describir», da el paso que trae
el propio aviso. Si no hay ninguno claro, [llama a un desarrollador](#llamar-desarrollador).

---

<a id="calendario"></a>
## Calendario de límites conocidos

Fechas aproximadas, calculadas el 28 nov 2026. El Vigía avisa antes de cada una, pero conviene decidir con tiempo.

| Cuándo (aprox.) | Qué pasa | Qué decidir | Costo |
|---|---|---|---|
| **~mediados de enero 2027** (solo en el plan gratuito) | Las copias de seguridad llenan 1 GB de Storage | Pasar a Supabase Pro (resuelve también la fila siguiente). Con el traspaso a la organización Pro del cliente ya está resuelto: en Pro son 100 GB | USD 25/mes |
| **~16 de enero 2027** (solo en el plan gratuito) | La base llega a 500 MB (crece unos 23 MB por semana) | Lo mismo. En Pro el límite incluido es 8 GB: a ese ritmo, muchos años | USD 25/mes |
| **Principios de 2027** (se toma el 1 ene) | Supabase retira las claves antiguas `service_role`. Si `SUPABASE_SECRET_KEY` es de ese tipo, todo deja de funcionar | El Vigía avisa desde diciembre **solo si** la clave es antigua: [ver su sección](#caduca-clave-antigua-service-role-de-supabase-supabase-secret-key) | Gratis |
| **Cada mes** | Se repone solo el crédito de Apify (USD 5 en la cuenta gratuita). Al acabarse, el sistema deja de pedir posts de LinkedIn hasta el mes siguiente, sin romperse | Si quieres más posts para quien va corto: Apify Starter | USD 19/mes |
| **Cada vez que pasan 30 días sin cambios** | Aviso de [días sin cambios](#commit); a los 60 GitHub apaga todo | Dar ese paso (2 minutos) | Gratis |
| **1 dic 2027** (y cada año) | Caduca la llave de «Buscar ahora» (`GITHUB_ACCIONES_TOKEN`); GitHub también la borra si pasa un año sin usarse | El Vigía avisa 30 días antes: [ver su sección](#caduca-llave-de-buscar-ahora-github-acciones-token) | Gratis |
| **Nov 2027 – oct 2028** | Fin de soporte de Node 24 (abr 2028), Debian 12 (jun 2028) y Python 3.12 (oct 2028) | Un desarrollador actualiza las versiones, una vez | Horas de desarrollador |

---

<a id="sin-aviso"></a>
## Problemas que el Vigía no avisa

Estos no los detecta nadie solo. Así se reconocen desde el panel y esto es lo que se hace.

<a id="fuente-rota"></a>
### Un portal de empleo cambia y trae menos vacantes (pero no cero)

- Si un portal deja de traer **ninguna** vacante, el Vigía ya avisa: [fuente en cero](#fuente-en-cero). Lo que no
  avisa es cuando trae **menos** de lo normal.
- **Cómo se nota:** en el panel → **Historial** → **«Cobertura por persona»**, una o varias personas del mismo país
  llegan a menos vacantes de lo normal varios días seguidos, sin que hayas cambiado sus perfiles.
- **Qué hacer:** no es urgente: el resto de portales sigue funcionando. [Llama a un desarrollador](#llamar-desarrollador)
  y dile el país y desde qué día lo notas. Él usa las herramientas `diagnostico` o `nueva-fuente`. Los nombres de los
  clientes, solo por un canal privado.

<a id="comprobando-enlace"></a>
### Una vacante sigue en «Comprobando el enlace…» o dice «no se pudo comprobar el enlace al confirmar»

- **Qué es:** al pulsar «Sirve» en «Por confirmar», el panel responde al momento y comprueba el enlace después, en unos
  segundos. Mientras tanto la vacante dice «Comprobando el enlace…» y no entra al WhatsApp (a propósito: sin
  comprobación no se comparte).
- **Si después dice «no se pudo comprobar el enlace al confirmar: …»:** el portal no respondió bien en ese momento. No
  se pierde nada: la vacante queda asignada como «por confirmar» y la Captura horaria la vuelve a comprobar sola; si
  queda bien, pasa a lista.
- **Si sigue «Comprobando…» más de 2 minutos:** recarga la página. Si el servidor se reinició en medio, queda «por
  confirmar» y la Captura horaria la comprueba. No hace falta llamar a nadie.
- **Me equivoqué al pulsar «Sirve» o «No sirve»:** durante 5 segundos aparece un aviso con **«Deshacer»**; púlsalo y
  la vacante vuelve a la lista sin que se haya enviado nada.

<a id="egress"></a>
### El tráfico de salida de Supabase («Egress»)

- **Qué es:** cuántos datos salen de Supabase hacia el panel y la búsqueda. El Vigía **no** lo mide: haría falta una
  clave nueva de la cuenta de Supabase, y se decidió no pedirla.
- **Límites** ([documentación](https://supabase.com/docs/guides/platform/manage-your-usage/egress), consultada el
  29 nov 2026): 5 GB al mes en el plan gratuito; 250 GB en Pro, y lo que pase se cobra (unos USD 0,09 por GB).
- **Dónde mirarlo, si quieres:** Supabase → tu organización → **Usage** (o directamente
  `supabase.com/dashboard/org/_/usage`) → elige el proyecto → sección **Egress**. No hace falta mirarlo de forma
  regular: Supabase manda un correo al de facturación cuando una organización se acerca a su límite.

<a id="cliente-sin-vacantes"></a>
### Un cliente dice que no le llegan vacantes

Revisa en este orden:

1. **¿Se le envió el mensaje?** Nada se envía solo. Panel → **Mensajes**: si su mensaje sigue ahí, pulsa **«Abrir en
   WhatsApp»** y envíalo.
2. **¿Le llegaron al panel?** Panel → **Resumen** → su tarjeta: «recibidas hoy» de su meta. Abre su detalle y mira sus
   últimos 7 días.
3. **¿Tiene vacantes en «Por confirmar»?** Las que no se confirman no se entregan. Revísalas en su detalle.
4. **¿Su perfil es muy estrecho?** Panel → **Historial** → **«Cobertura por persona»**: dice qué le falta y cuántas
   vacantes más le llegarían con cada ajuste. Tú decides si lo cambias.
5. **¿Hoy hubo búsqueda?** Si en el Resumen sale arriba un aviso de que la última búsqueda falló, sigue
   [la Bodega en rojo](#rojo-bodega).

<a id="panel-caido"></a>
### El panel no abre (Render dormido o caído)

- **Dormido:** en el plan gratuito, el panel se duerme si nadie lo usa. La primera visita tarda **alrededor de un
  minuto**. Espera y recarga.
- **Caído:** si tras 3 minutos sigue sin abrir, entra en **dashboard.render.com** → el servicio del panel → pestaña
  **Events**. Si dice «Deploy failed», [llama a un desarrollador](#llamar-desarrollador). Si no, pulsa **Manual Deploy**
  → **Restart service** (o **Deploy latest commit**).
- **«Suspended»:** se acabaron las horas gratuitas del mes (750 horas por cuenta, compartidas con otros servicios
  gratuitos de esa cuenta) o hay un problema de pago. Revisa **Billing** en Render.
- **La búsqueda no depende del panel:** aunque el panel esté caído, las vacantes se siguen buscando y guardando.
- **Pide iniciar sesión otra vez:** es normal tras 30 días sin entrar o tras «Cerrar sesión».

<a id="buscar-ahora"></a>
### «Buscar ahora» no aparece o da error

- **Qué es:** el panel usa una llave de GitHub (`GITHUB_ACCIONES_TOKEN`) que caducó o que GitHub revocó.
- **Qué hacer:** crea una nueva siguiendo los 6 pasos de [GUIA_CLIENTE.md](GUIA_CLIENTE.md), sección «"Buscar ahora"
  desde el panel». Después: Render → el servicio del panel → **Environment** → `GITHUB_ACCIONES_TOKEN` → pega la
  nueva → **Save changes**. Guárdala antes en el gestor de contraseñas.
- Mientras tanto, la búsqueda automática de cada mañana sigue funcionando.

<a id="whatsapp"></a>
### WhatsApp no abre o abre un chat equivocado

- El panel solo prepara el mensaje: **«Abrir en WhatsApp»** abre el chat con el texto escrito y tú lo envías.
- Si abre un chat equivocado o ninguno, revisa en el cliente que el número tenga el país correcto (el prefijo).
- Si WhatsApp Web pide escanear un código, abre WhatsApp en tu teléfono y escanéalo.
- No hay envío automático, por diseño. No instales herramientas que envíen solas.

<a id="linkedin"></a>
### LinkedIn bloquea (días con menos vacantes)

- **Cómo se nota:** un día llegan menos vacantes a varios clientes, sobre todo de LinkedIn, y la búsqueda termina en
  verde con «CORTA».
- **Qué hacer:** nada. Solo se entregan vacantes con el enlace comprobado y al día siguiente suele normalizarse.
  **Nunca** pongas en el sistema tu sesión ni tu cookie de LinkedIn, ni la de nadie.

<a id="dependabot"></a>
### PR de Dependabot (actualizaciones de librerías) que quedan abiertos

- **Qué es:** una vez al mes Dependabot propone las actualizaciones de librerías como PR (uno por ecosistema: Python, npm y acciones; los avisos de seguridad llegan aparte). El flujo **«Dependabot
  automático»** (`.github/workflows/dependabot_auto.yml`, desde el 1 dic) fusiona **solo** los de versión de
  **parche o menor**, y solo cuando las cinco suites de «Pruebas» (`pruebas`, `pruebas-windows`, `panel`, `sql`,
  `auditoria`) terminaron en verde sobre ese mismo cambio. Espera hasta 60 minutos.
- **Quedan abiertos, a propósito:** las versiones **mayores**, los que tienen alguna suite en rojo y los que tardaron
  más de 60 minutos. Si el PR cambia flujos de GitHub (actualizaciones de «actions»), GitHub puede no dejar que se
  fusione solo: el flujo deja un comentario en el PR y lo deja abierto. Si una suite salió en rojo y alguien la
  relanzó hasta verde, el flujo no vuelve a intentarlo: ese PR también se fusiona a mano. Tras cada fusión automática
  vuelve a correr «Pruebas» sobre `main`: si esa corrida sale en rojo, [llama a un desarrollador](#llamar-desarrollador).
- **Qué hacer:** no es urgente. Cuando llegue el PR mensual, mira GitHub → **Pull requests**. Un PR de Dependabot con todo en verde
  y el comentario «No se pudo fusionar solo» se puede fusionar a mano (**Squash and merge**). Uno en rojo o de versión
  mayor: [llama a un desarrollador](#llamar-desarrollador); no lo fusiones.
- **Para apagarlo:** Actions → **Dependabot automático** → **«…»** → **Disable workflow**. Los PR volverán a quedar
  todos abiertos, como antes.
- **Si un día se quiere usar el auto-merge nativo de GitHub** (Settings → General → «Allow auto-merge» y un ruleset en
  `main` que exija las cinco suites): ese ruleset rechazaría el commit directo de **«Repo vivo»** (ver
  [días sin cambios](#commit)), así que antes hay que darle a ese flujo otra forma de hacer su commit. Hoy no hace
  falta ningún ajuste en GitHub.

<a id="correos-proveedores"></a>
### Correos de Supabase, Apify, Render o GitHub

- Supabase avisa por correo **antes de pausar** un proyecto gratuito y cuando hay un **problema de pago**: ábrelo y
  pulsa el botón que indique (por ejemplo «Restore project») o actualiza la tarjeta en **Billing**.
- GitHub puede mandar correos de «Run failed» de algunos flujos. Si el Vigía no dice nada, no hay que hacer nada: el
  Vigía es el que manda. **La excepción es «Run failed: Vigía de avisos»:** quiere decir que el propio Vigía no pudo
  avisar. Sigue [esta sección](#vigia-callado).

---

<a id="nunca"></a>
## Qué no hacer nunca

- **No cierres ni borres el aviso «Atención: Adaptia»** ni la etiqueta `vigia`. Se cierra solo.
- **No cambies ni borres secretos** de GitHub o Render sin guardar antes el valor nuevo (y el viejo) en el gestor de
  contraseñas. GitHub no deja volver a verlos.
- **Nunca cambies `SUPABASE_BACKUP_KEY`:** sin ella no se pueden abrir las copias de seguridad.
- **No desactives el Reloj ni el Vigía**, ni ningún flujo de Actions.
- **No edites ni borres la rama `publicado`:** es la memoria de las búsquedas.
- **No hagas privado el repositorio:** el Reloj deja de funcionar y GitHub empieza a cobrar los minutos.
- **No borres tablas ni ejecutes órdenes en Supabase → SQL Editor**, ni pauses el proyecto.
- **No borres copias de seguridad**, salvo lo que dice [la sección del Storage](#storage).
- **No pulses «Buscar ahora» ni «Re-run» más de dos veces seguidas** ni canceles una búsqueda en curso para
  «reiniciarla».
- **No aceptes («Merge») cambios de código** que no haya revisado un desarrollador. La única excepción es tu propio
  cambio de la fecha `revisado` ([días sin cambios](#commit)).
- **No pegues claves, contraseñas ni datos de clientes** en los avisos, en issues, en chats ni en documentos.
- **No pongas la sesión ni la cookie de LinkedIn** de nadie.

Para lo técnico (restaurar copias, migraciones, recuperación), la guía para desarrolladores es
[OPERACION_Y_RECUPERACION.md](OPERACION_Y_RECUPERACION.md).
