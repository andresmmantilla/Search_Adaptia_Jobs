# Traspaso paso a paso (día de la entrega)

Lista de comprobación para el **miércoles 2 de diciembre de 2026, desde las 16:00 (hora de Bogotá), en una sola
reunión**. Ese día Oscar entrega el proyecto a Andrés (cuenta de GitHub `andresmmantilla`). Al terminar, **Andrés es el
dueño y el contacto principal de todo** y Oscar conserva solo accesos limitados (colaborador en GitHub, Developer en
Supabase y operador del panel), para corregir errores cuando Andrés se lo pida.

Se usa el camino de **ceder sin copiar**: la base de Supabase se **transfiere** (no se copia), el repositorio cambia de
dueño y el panel se crea de nuevo en la cuenta de Render de Andrés. Para este día, esta lista manda sobre
[CEDER_EL_PROYECTO.md](CEDER_EL_PROYECTO.md) (que es la explicación general) y sobre la sección 6 de
[ENTREGA_AL_CLIENTE.md](ENTREGA_AL_CLIENTE.md) (que es para *copiar* a un Supabase nuevo, y **no** se usa).

**Cómo leerla:** cada paso dice **quién** lo hace (Oscar o Andrés) y **cuánto tarda**. Marca la casilla al terminar.
Si un paso sale mal, **para** y mira la sección 9. Los nombres de los menús de Supabase, GitHub y Render pueden cambiar
un poco con el tiempo.

**Duración total:** unas **3 h 25 min**, todo el miércoles en la misma videollamada (de 16:00 a ≈ 19:30) (si Andrés ya tiene creadas sus
cuentas, unos 30 minutos menos). Mucho es esperar a que algo termine.

**Reglas que valen para todo el traspaso:**

- **Nunca** se pegan claves en el chat, en un correo ni en un documento. Se pasan solo por el gestor de contraseñas.
- **No** se desactiva ningún flujo de GitHub salvo que un paso lo pida (es fácil olvidar volver a activarlo).
- **No** se hace privado el repositorio: el Reloj dejaría de funcionar (ver [ACTIVAR_RELOJ.md](ACTIVAR_RELOJ.md)).

---

## 1. Preparación: copia, cuentas y llaves (≈ 45 min)

Se empieza por la copia de seguridad, porque tarda unos minutos y mientras corre se hace todo lo demás de este paso.

- [ ] **Oscar (3 min) — lanzar la copia de seguridad:** GitHub → pestaña **Actions** → a la izquierda **Bodega
  nocturna** y **Captura horaria**: si alguna tiene una corrida **en marcha** (círculo amarillo girando), espera a que
  termine antes de lanzar la copia (comparten la misma fila de espera y la copia podría quedar cancelada). Después:
  a la izquierda **Copia de seguridad semanal** → **Run workflow** → **Run workflow**.
- [ ] **Andrés (mientras corre la copia; ≈ 30 min si falta alguna) — cuentas propias, con su correo** (no uno
  personal de Oscar):
  - GitHub `andresmmantilla`, con el correo **verificado** (GitHub → foto de perfil → Settings → Emails).
  - Supabase, con su **organización en plan Pro** (la de su página web sirve: el proyecto entra como uno más).
  - Render (el plan gratuito basta).
  - Apify.
- [ ] **Andrés (10 min) — gestor de contraseñas** (por ejemplo Bitwarden, ver
  [CREDENCIALES_Y_ACCESOS.md](CREDENCIALES_Y_ACCESOS.md)), con una colección compartida «Adaptia Jobs» en la que Oscar
  pueda dejarle entradas.
- [ ] **Oscar (5 min) — entregar la llave de las copias:** dejar `SUPABASE_BACKUP_KEY` en el gestor de Andrés (nunca
  por chat). Sin ella no se pueden abrir las copias de seguridad. Dejar también, en el gestor, la contraseña de la base
  de datos y la conexión completa `SUPABASE_DB_URL`.
- [ ] **Oscar (2 min) — revisar Supabase:** que su organización no tenga facturas vencidas (Organization → Billing).
- [ ] **Oscar (2 min) — comprobar la copia:** la corrida de **Copia de seguridad semanal** terminó en **verde**. Abrirla
  y anotar, del resumen, cuántas filas tiene cada tabla: sirve para comparar en el paso 3. Si sale en rojo, **no
  seguir**: la copia es la red de seguridad del día (ver sección 9).
- [ ] **Los dos:** tener a mano el usuario de GitHub de Oscar (`oscargarciaux-maker`) y el correo de su cuenta de
  Supabase.

---

## 2. Ventana: ¿se puede empezar? (Oscar, 5 min)

- [ ] GitHub → **Actions**. A la izquierda, abrir **Bodega nocturna** y después **Captura horaria**.
- [ ] Seguir **solo si ninguna** de las dos tiene una corrida **en marcha** (círculo amarillo girando) o **en cola**.
  - La segunda pasada de la mañana puede arrancar **hasta las 12:00** de Bogotá. Si hay una corriendo, **esperar a que
    termine** (puede tardar más de media hora).
  - Lo mejor es empezar justo cuando acaba una **Captura horaria**: así queda casi una hora sin otra.
  - Una corrida del **Reloj** «Waiting» (esperando) es normal: no hay que hacer nada con ella.
- [ ] No desactivar ningún flujo.

---

## 3. Supabase: transferir la base (≈ 25 min)

La base **no se copia: cambia de organización**. No cambian la dirección (URL), el identificador del proyecto, las
claves de API, la cadena de conexión ni la región (sigue en `us-east-1`, que no se puede cambiar). Por eso **no hay
que tocar ningún secreto** en GitHub ni en Render, y no hay corte de servicio al pasar de Free a Pro.

Requisito de Supabase: quien transfiere debe ser **Owner** de la organización de origen y tener un rol (Owner,
Administrator o Developer) en la de destino **con la misma cuenta**. Por eso Andrés invita primero a Oscar.

- [ ] **Andrés (3 min):** supabase.com → entrar → elegir **su organización Pro** → **Organization settings** →
  **Team** → **Invite** → escribir el correo de la cuenta de Supabase de Oscar → rol **Developer** → **Invite**.
- [ ] **Oscar (2 min):** abrir el correo de Supabase y aceptar la invitación.
- [ ] **Oscar (3 min) — quitar lo que impide la transferencia:**
  - Abrir el proyecto → **Project Settings** → **Integrations** → si aparece **GitHub** conectado, pulsar
    **Disconnect**. (No hace falta reconectarlo: el sistema no lo usa.)
  - En **Organization settings → Team** de su organización, comprobar que nadie tiene un rol **solo de proyecto**.
- [ ] **Oscar (5 min) — transferir:** en el proyecto → **Project Settings** → **General** → **Transfer project** →
  elegir la organización de Andrés → confirmar. Si la organización de Andrés no aparece en la lista, Andrés le sube
  el rol a **Administrator** (Team → rol de Oscar) y Oscar lo intenta otra vez.
  **⚠️ No tiene botón de deshacer.**
- [ ] **Andrés (5 min) — comprobar:**
  - En su organización aparece el proyecto. Abrirlo → **Table Editor**: se ven las tablas (`catalogo_vacantes`,
    `entregas_diarias`, `panel_configuracion`…) y sus filas son parecidas a las anotadas en el paso 1 (las vacantes
    cambian cada hora; los clientes no).
  - Abrir el panel actual (el de Oscar, sigue funcionando) e iniciar sesión: se ven los clientes.
  - GitHub → Actions → **Diagnóstico** → **Run workflow** → marcar **solo_conexion_db** → **Run workflow**: verde.
- [ ] **Oscar (2 min) — decirle al Vigía que ahora es Pro** (mientras aún es dueño del repositorio): GitHub →
  **Settings** → **Secrets and variables** → **Actions** → pestaña **Variables** → **New repository variable** →
  nombre `SUPABASE_PLAN`, valor `pro` → **Add variable**. Desde ahí el Vigía mide la base contra 8 GB y las copias
  contra 100 GB, y la copia semanal guarda las **8 últimas** en lugar de 2 (las más viejas se borran solas). Si se
  olvida o se escribe mal, avisa antes de tiempo contra 500 MB y 1 GB y la copia siguiente deja solo las 2 últimas
  semanales (borra las más viejas): no rompe nada, pero se pierden semanas de copias.
- [ ] **Andrés (1 min):** si había subido a Oscar a Administrator, bajarlo de nuevo a **Developer**
  (Organization settings → Team → rol de Oscar → Developer).
- [ ] **Andrés (1 min):** comprobar que el correo de facturación es el suyo (Organization settings → **Billing**).
- [ ] **Si hoy se fusiona un PR con una migración nueva** (por ejemplo SQL 026 de la P-21.34): «Preparar Supabase»
  corre solo al fusionarlo y la aplica (con su copia cifrada antes). No fusionarlo **durante** la transferencia (entre
  «Transfer project» y la comprobación de Andrés); antes o después da igual, porque el proyecto y sus claves no
  cambian. Comprobar en Actions que **Preparar Supabase** quedó en verde. Mientras no se aplique, el panel funciona
  como antes.

Datos de la documentación oficial (consultada el 28–29 nov 2026; puede cambiar):
[project-transfer](https://supabase.com/docs/guides/platform/project-transfer),
[access-control](https://supabase.com/docs/guides/platform/access-control),
[regions](https://supabase.com/docs/guides/platform/regions).

---

## 4. GitHub: transferir el repositorio (≈ 30 min)

Con el repositorio viajan el código, el historial, la rama `publicado`, los issues, los PR y los **secretos**. La
dirección vieja redirige sola a la nueva. Oscar queda como **colaborador** (puede escribir código, pero no ve ni cambia
secretos ni ajustes).

- [ ] **Oscar (3 min):** en el repositorio `Search_Adaptia_Jobs` → **Settings** → **General** → bajar hasta
  **Danger Zone** → **Transfer** → en «new owner» escribir `andresmmantilla` → escribir el nombre del repositorio para
  confirmar → **I understand, transfer this repository**.
- [ ] **Andrés (2 min):** abrir el correo de GitHub y pulsar **aceptar** (el enlace vale **1 día**). El repositorio
  queda en `github.com/andresmmantilla/Search_Adaptia_Jobs`.
- [ ] **Andrés (15 min) — comprobar en el repositorio nuevo.** GitHub dice que los secretos viajan, pero no dice nada
  de las variables, los entornos ni las reglas: **hay que mirarlos**.
  - **Settings → Secrets and variables → Actions → pestaña Secrets:** están `SUPABASE_URL`, `SUPABASE_SECRET_KEY`,
    `SUPABASE_DB_URL`, `SUPABASE_BACKUP_KEY` y `APIFY_TOKEN` (y los optativos que hubiera). Si falta alguno: **New
    repository secret** y pegarlo desde el gestor.
  - **Misma página, pestaña Variables:** están `CAPTURA_HORARIA_ACTIVA` (en `true`), `SUPABASE_PLAN` (en `pro`, del
    paso 3) y `AVISO_GITHUB_USUARIO` (`ESTADO_SUPABASE_ACTIVO` hoy no existe y no hace falta: «Preparar Supabase» lo
    deduce de la base). Editar `AVISO_GITHUB_USUARIO` (lápiz) para que diga
    exactamente `andresmmantilla, oscargarciaux-maker` (Andrés primero: es el contacto principal) → **Update
    variable**. Si falta alguna, **New repository variable**.
  - **Settings → Environments → `reloj`:** tiene **Wait timer** marcado con `30`. Si no existe o no lo tiene, seguir
    los pasos 1 a 3 de [ACTIVAR_RELOJ.md](ACTIVAR_RELOJ.md).
  - **Settings → Rules → Rulesets:** si antes había reglas, que sigan.
  - **Settings → Actions → General:** que no esté marcado «Disable actions».
  - **Pestaña Actions:** si sale un aviso para activar los flujos, pulsar el botón verde para activarlos.
  - **El Reloj sigue en marcha:** Actions → **Reloj** → debe haber **una** corrida «Waiting». Si no hay ninguna:
    **Run workflow** → **Run workflow**.
  - **Settings → Collaborators:** aparece Oscar con permiso **Write**. Si no aparece: **Add people** → su usuario →
    **Write**.
  - **Settings → Pages:** desactivado (no se usa). Si aún aparece «Your site is live» con la dirección
    `….github.io/Search_Adaptia_Jobs`, pulsar **«…» → Unpublish site** (o, quien tenga `gh`:
    `gh api -X DELETE repos/andresmmantilla/Search_Adaptia_Jobs/pages`). Después: **Settings → Environments →
    `github-pages`** → **Delete environment**, y en **Secrets and variables → Actions → Variables** borrar
    `PAGES_POR_ACTIONS` (papelera). Ningún flujo ni código los lee; el entorno `reloj` **no** se toca. Mejor si lo
    hace **Oscar antes de transferir** (en la orden, `oscargarciaux-maker` en vez de `andresmmantilla`); si no, Andrés
    ahora. Detalle en
    [CREDENCIALES_Y_ACCESOS.md](CREDENCIALES_Y_ACCESOS.md#tabla-de-credenciales-y-accesos).
- [ ] **Andrés (5 min) — recibir los avisos por correo:**
  - GitHub → foto de perfil → **Settings** → **Notifications**: en «Participating, @mentions and custom» dejar marcado
    **Email** (así le llegan los avisos del issue «Atención: Adaptia»). En **System → Actions** marcar **Email** y
    **Only notify for failed workflows**.
  - **Que el correo de «el Vigía no pudo avisar» le llegue a él:** Actions → a la izquierda **Vigía de avisos** →
    botón **«…»** arriba a la derecha → **Disable workflow**, y enseguida, en la franja que aparece, **Enable
    workflow**. GitHub manda el correo de «Run failed» de un horario a quien activó el flujo por última vez: si no se
    hace, le seguiría llegando a Oscar. Es la única vez que se desactiva un flujo, y se vuelve a activar en el acto.

Importante para Oscar: **nunca** crear en su cuenta un repositorio nuevo llamado `Search_Adaptia_Jobs`, porque rompería
la redirección.

Datos oficiales (28–29 nov 2026): [transferring-a-repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/transferring-a-repository),
[permission-levels-for-a-personal-account-repository](https://docs.github.com/en/account-and-profile/setting-up-and-managing-your-personal-account-on-github/managing-personal-account-settings/permission-levels-for-a-personal-account-repository),
[notifications-for-workflow-runs](https://docs.github.com/en/actions/concepts/workflows-and-actions/notifications-for-workflow-runs).

---

## 5. Render: el panel nuevo en la cuenta de Andrés (≈ 45 min)

Render **no permite pasar un servicio a otra cuenta**, y la región de un servicio no se puede cambiar después. Por eso
Andrés crea el panel de nuevo en su cuenta, **en la región Virginia (US East)**, la misma de Supabase: así el panel
responde más rápido, sin costo extra.

No se usa **New → Blueprint**, porque `render.yaml` no dice la región y Render lo crearía en Oregon.

- [ ] **Andrés (5 min) — crear la llave de «Buscar ahora»** (`GITHUB_ACCIONES_TOKEN`, sustituye a la de Oscar, que deja
  de servir): GitHub → foto de perfil → **Settings** → **Developer settings** → **Personal access tokens** →
  **Fine-grained tokens** → **Generate new token**.
  - Nombre: `Adaptia panel`. **Expiration: Custom → 2 de diciembre de 2027** (un año). Es la fecha que vigila el
    Vigía (`datos/caducidades.yaml`): avisa 30 días antes. Si eliges otra, hay que cambiar esa fecha en el archivo.
  - **Repository access → Only select repositories →** `Search_Adaptia_Jobs`.
  - **Permissions → Repository permissions → Actions → Read and write.** Nada más.
  - **Generate token**, copiarla y guardarla **primero en el gestor** (GitHub no la vuelve a mostrar).
- [ ] **Andrés (5 min) — clave nueva de Supabase `sb_secret_…`** (Supabase retira las claves antiguas `service_role`
  a principios de 2027; como el panel se crea hoy, es el momento de cambiarla y así el Vigía no avisa mañana):
  - Supabase → el proyecto → **Project Settings** → **API Keys** → en **Secret keys**, **Add new secret key** (nombre,
    por ejemplo, `adaptia`). Si ya hay una que empieza por `sb_secret_`, sirve esa. Copiarla y guardarla **primero en
    el gestor**.
  - **En el mismo momento**, GitHub → repositorio → **Settings → Secrets and variables → Actions** →
    `SUPABASE_SECRET_KEY` → lápiz → pegar la clave nueva → **Update secret**. En el servicio nuevo de Render (abajo)
    se pega **esa misma** clave.
  - **No** desactivar ni borrar la clave antigua en Supabase: el panel viejo de Oscar todavía la usa. Se desactiva
    (Project Settings → API Keys → claves antiguas → **Disable**) solo cuando el panel viejo esté **suspendido** y todo
    lleve unos días funcionando con la nueva.
  - La comprobación es la del paso 8: «Buscar ahora» en verde y el panel nuevo mostrando los clientes. Si algo falla,
    volver a pegar en GitHub la clave antigua (está en el gestor).
- [ ] **Andrés (15 min) — crear el servicio:** render.com → **New** → **Web Service** → conectar GitHub y dar acceso a
  `andresmmantilla/Search_Adaptia_Jobs` → elegirlo. Rellenar:
  - **Name:** `adaptia-panel`. **Language:** Docker. **Branch:** `main`.
  - **Region: Virginia (US East).** ⚠️ Revisarlo dos veces: no se puede cambiar después.
  - **Instance Type:** Free.
  - **Environment Variables** (los valores salen del gestor o de Supabase; ver
    [CREDENCIALES_Y_ACCESOS.md](CREDENCIALES_Y_ACCESOS.md)):
    - `SUPABASE_URL`: Supabase → el proyecto → Project Settings → Data API → Project URL.
    - `SUPABASE_SECRET_KEY`: la clave nueva `sb_secret_…` del paso anterior (la misma que acabas de poner en GitHub).
    - `PANEL_ORIGIN`: de momento `https://adaptia-panel.onrender.com` (se corrige en el paso siguiente).
    - `PANEL_OPERATOR_EMAILS`: el correo con el que Andrés entra al panel **y** el de Oscar (que sigue de operador),
      separados por coma.
    - `GITHUB_ACCIONES_TOKEN`: la llave recién creada.
    - `GITHUB_REPOSITORIO`: `andresmmantilla/Search_Adaptia_Jobs`.
  - **Advanced → Health Check Path:** `/api/health`. **Auto-Deploy:** Yes.
  - **Deploy Web Service** y esperar (5–10 min la primera vez).
- [ ] **Andrés (3 min) — dirección del panel:** arriba en el servicio aparece su dirección (`https://…onrender.com`).
  Como el nombre `adaptia-panel` lo usa aún el servicio de Oscar, lo normal es que tenga otro final. Copiarla →
  **Environment** → cambiar `PANEL_ORIGIN` por esa dirección exacta (sin `/` al final) → **Save changes**. Render
  reinicia el panel solo.
- [ ] **Andrés (3 min) — su usuario del panel:** Supabase → **Authentication → Users**. Si su correo no está:
  **Add user → Create new user** → su correo y una contraseña → marcar **Auto Confirm User**. El usuario de Oscar se
  queda como está.
- [ ] **Andrés (5 min) — probar:** abrir la dirección nueva (la primera vez tarda ~1 min en despertar) → iniciar sesión
  → se ven los clientes → abrir un cliente → aparece el botón **«Buscar ahora»** (la prueba completa es el paso 8).
- [ ] **Oscar (2 min) — apagar el panel viejo:** en su Render → el servicio viejo → **Settings** → **Suspend Web
  Service**. Dejarlo suspendido una semana y después **Delete Web Service** (borrarlo no tiene vuelta atrás).
- [ ] **Oscar (1 min):** borrar su llave vieja: GitHub → Settings → Developer settings → Fine-grained tokens → la del
  panel → **Delete**.

Si Andrés no tiene el plan Pro de Render, **Oscar no necesita entrar a Render**: los arreglos de código que Oscar haga
en GitHub se instalan solos en el panel (Auto-Deploy). Invitar a otra persona a Render exige plan Pro.

Datos oficiales (28–29 nov 2026): [team-members](https://render.com/docs/team-members),
[projects](https://render.com/docs/projects), [regions](https://render.com/docs/regions).

---

## 6. Apify: la llave de Andrés (Andrés, 5 min)

El token de Apify pasa a ser **el de la cuenta de Andrés**.

- [ ] console.apify.com → **Settings** → **API & Integrations** → copiar su token (o crear uno nuevo) y guardarlo en
  el gestor.
- [ ] En Apify, fijar el límite de gasto mensual (el proyecto usa USD 5 al mes) en **Billing → Limits**.
- El proyecto ya está configurado para el plan gratis: **USD 5 al mes y USD 0,16 al día** (`datos/config.yaml`,
  `apify.tope_mensual_usd` y `ritmo_diario_usd`). No hay que cambiar nada. El 1 dic ya se gastó parte del mes (la
  semilla y una prueba de la tarde): el sistema reparte solo lo que queda entre los días del mes, así que nunca pasa
  de 5. Si la cuenta de Andrés fuera de pago (Starter, USD 19), se puede subir con un PR: tope 19 y ritmo 0,61.
- [ ] GitHub → repositorio → **Settings → Secrets and variables → Actions** → `APIFY_TOKEN` → lápiz → pegar →
  **Update secret**.
- [ ] Quien tenía el token viejo lo borra en su cuenta de Apify cuando el nuevo ya funcione (paso 8).

## 7. Claude: la suscripción de Andrés para «Revisar con Claude» (paso único, ≈ 10 min, Oscar con Andrés)

`CLAUDE_CODE_OAUTH_TOKEN` es hoy de la suscripción personal de Oscar. Los dos flujos que revisaban PR con IA
(«Claude Code» y «Claude Code Review») **ya se quitaron del repositorio** (1 dic, P-21.28): la revisión de cada PR la
hace el flujo **Pruebas** sin IA. El secreto **no se borra**: lo usa **un solo flujo**, «Por confirmar con Claude»
(`por_confirmar_claude.yml`, P-21.30: el botón «Revisar con Claude» del panel), y pasa a ser el de **Andrés**, que
necesita una suscripción de Claude (Pro, Max, Team o Enterprise; no se usa la API de pago). Se hace **una sola vez**;
después el uso diario es un clic. La búsqueda y el resto del panel no lo usan.

- [ ] En un computador con Claude Code instalado (el de Oscar sirve), en una terminal: `claude setup-token`. Se abre el
  navegador: **Andrés entra con SU cuenta de Claude** y acepta. La terminal muestra un token largo: copiarlo al gestor
  (es como una contraseña: no se envía por chat ni se guarda en el repositorio).
- [ ] GitHub → repositorio → **Settings → Secrets and variables → Actions** → `CLAUDE_CODE_OAUTH_TOKEN` → lápiz →
  pegar el token de Andrés → **Update secret** (se reemplaza el de Oscar; si no existe: **New repository secret** con
  ese nombre).
- [ ] Actions → **Por confirmar con Claude** → **Run workflow** → **Run workflow**. Al terminar en verde, el panel
  muestra el botón «Revisar con Claude» en «Por confirmar» (sin el token el flujo termina en verde sin hacer nada y el
  botón no aparece). Ojo: esta prueba ya **revisa de verdad** las pendientes del día y cuenta como 1 de las 2 del día.
- **Cómo trabaja el botón desde el 1 dic:** revisa hasta **80** pendientes y **deja la bandeja vacía**: reparte a sus
  clientes las que sirven (hasta la meta del día de cada uno, sin repetir) y descarta las que no. Antes de decir
  «sirve» comprueba lugar, idioma y funciones del día a día; si Claude no está seguro, la vacante **no** pasa a un
  cliente (se descarta). Lo que decide queda anotado «Claude (Andrés)». Consumo medido el 1 dic: ≈ 1,5 min por
  revisión y el equivalente a ≈ USD 0,3–0,4 del uso incluido en la suscripción (no se cobra aparte). Recomendación
  para los primeros días: mirar un rato lo marcado «Claude (Andrés)» para confirmar que acierta.
- Si un día el panel dice «Claude no pudo revisar» dos veces seguidas, el token venció o se revocó: repetir los dos
  pasos del token. Para dejar de usarlo: borrar el secreto (el botón desaparece tras la siguiente corrida).

**InfoJobs (opcional, no se hace en la reunión):** hoy no hay secretos de InfoJobs (`INFOJOBS_CLIENT_ID` /
`INFOJOBS_CLIENT_SECRET`): InfoJobs tiene cerrado el registro de aplicaciones nuevas (visto el 29 nov 2026). Sin ellos,
InfoJobs se sigue leyendo por su página, como hasta hoy. Si un día InfoJobs vuelve a abrir el registro, Andrés puede
seguir [ACTIVAR_INFOJOBS_API.md](ACTIVAR_INFOJOBS_API.md) **con su propia cuenta**. No es una tarea pendiente ni tiene
fecha.

---

## 8. Comprobación final (≈ 45 min, casi todo esperando)

- [ ] **Andrés:** en el panel nuevo, abrir un cliente → **«Buscar ahora»**. En GitHub → Actions → **Bodega nocturna**
  aparece una corrida nueva. Debe terminar en **verde**: tanto COMPLETA como CORTA son verde (CORTA = hoy hubo menos
  vacantes de las pedidas). Solo una AVERÍA es rojo.
- [ ] **Andrés:** Actions → **Vigía de avisos** → **Run workflow** → **Run workflow** → verde. Dentro de la corrida no
  debe salir el aviso amarillo «Falta la variable AVISO_GITHUB_USUARIO».
- [ ] **Los dos:** si hay un issue abierto «Atención: Adaptia» (pestaña **Issues**), su último comentario menciona
  primero a `@andresmmantilla` y después a `@oscargarciaux-maker`. Si no hay ninguno (todo en orden), Oscar escribe en
  cualquier issue un comentario con `@andresmmantilla` para probar.
- [ ] **Andrés:** le llega el correo de GitHub de esa mención (mirar también en spam).
- [ ] **Andrés:** los correos de cobro le llegan a él: Supabase (Organization settings → Billing), Render (Workspace
  Settings → Billing) y Apify (su cuenta).
- [ ] **Andrés (1 min):** Actions → **Repo vivo** → **Run workflow** con **«prueba»** marcada → verde (no cambia nada: es
  el flujo que evita que GitHub apague los horarios a los 60 días; si sale desactivado, **Enable workflow**. Si el
  cliente protege la rama `main`, la regla debe permitir a `github-actions[bot]`).
- [ ] **Oscar (2 min, a viva voz):** explicarle a Andrés que LinkedIn público trae cerca del 80 % de las vacantes, que
  su `robots.txt` no lo permite y que se usa como riesgo conocido; si deja de traer, que lea la sección «LinkedIn deja
  de traer vacantes» de [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#linkedin-sin-vacantes) (no iniciar sesión, no poner cookies, no
  subir el ritmo) y llame a un desarrollador.
- **Semilla de reclutadores: NO se lanza en la reunión (ya está hecha).** Corrió la madrugada del 1 dic (terminó en
  verde a las 2:00 de Bogotá): el registro privado tiene **30 reclutadores** y vive en la base de Supabase, así que se
  va con la base del paso 3. Desde el día siguiente la Bodega los sigue sola. Si se lanzara hoy sin «forzar», no
  haría nada (no se repite antes de 20 días); con «forzar» gastaría hasta USD 1,5 de los 5 del mes para sumar pocos.
  Oscar solo le cuenta a Andrés que existe y que **desde el 21 dic** puede repetirla si quiere más reclutadores (con
  su cuenta de Apify; ver [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#semilla-de-reclutadores)).
- [ ] **Antes de despedirse (Andrés, 20 min; Oscar acompaña):** leer con Claude la guía de qué hacer si algo falla,
  [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#pedir-ayuda-a-claude): pegársela a Claude con el mensaje que trae esa sección y
  responder sus 5 preguntas. Queda claro que: (1) si no llega ningún correo de «Atención: Adaptia», no hay nada que
  hacer; (2) cada aviso trae un enlace a su sección de la guía y una línea que recuerda que se puede leer con Claude;
  (3) nunca se pegan claves en Claude ni en un aviso.
- [ ] **Al día siguiente (Andrés, 2 min):** en Actions, la **Bodega nocturna** corrió entre las 6:30 y las 7:00 a. m. y
  hay **Capturas horarias** en verde.

### Tras el cambio a Supabase Pro

- Los límites ya no son los del plan gratuito (500 MB de base y 1 GB de copias en Storage). El plan Pro incluye 8 GB
  de disco por proyecto y 100 GB de Storage; lo que pase de ahí **se cobra** (o se limita, si la organización tiene el
  tope de gasto activado), en vez de cortarse
  ([disk-size](https://supabase.com/docs/guides/platform/manage-your-usage/disk-size),
  [storage-size](https://supabase.com/docs/guides/platform/manage-your-usage/storage-size), consultadas el 29 nov 2026).
- Con la variable `SUPABASE_PLAN=pro` (paso 3), el Vigía mide contra esos límites y sus avisos dicen «empieza a
  cobrar el exceso» ([SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#base-pro)).
- La nota de [ENTREGA_AL_CLIENTE.md](ENTREGA_AL_CLIENTE.md) §8 sobre capturas que fallan por saturación era del plan
  gratuito.
- Con la clave `sb_secret_` del paso 5, el Vigía ya no avisa de la «Clave antigua service_role». Si aun así lo hace,
  falta cambiarla en GitHub: sigue
  [su sección](SI_ALGO_FALLA.md#caduca-clave-antigua-service-role-de-supabase-supabase-secret-key).
- Cuando el panel viejo de Oscar esté suspendido y todo lleve unos días bien, Andrés desactiva la clave antigua en
  Supabase (Project Settings → API Keys → claves antiguas → **Disable**).

---

## 9. Si un paso falla

Regla: **parar**, no improvisar, y no borrar nada. El sistema sigue funcionando mientras tanto en casi todos los casos.

| Paso | ¿Se puede volver atrás? | Qué hacer si falla |
|---|---|---|
| 1. Preparación | Sí (no cambia nada) | Si la copia sale en rojo, no seguir con el paso 3: abrir la corrida y mirar el paso en rojo; volver a lanzarla una vez. Si falta una cuenta, se crea con calma: el resto puede esperar |
| 2. Ventana | Sí (no cambia nada) | Esperar a que termine la corrida y volver a mirar |
| 3. Supabase | **No tiene botón de deshacer.** Si falla *antes* de transferir, no cambió nada | Si no deja transferir, leer el mensaje: casi siempre es la integración de GitHub, un rol de proyecto, una factura vencida o que Oscar no está en la organización de Andrés. Si ya se transfirió y el panel no abre, no tocar las claves: avisar a Oscar. La variable `SUPABASE_PLAN` se puede borrar o cambiar cuando se quiera |
| 4. GitHub | Sí: Andrés puede transferirlo de vuelta a Oscar del mismo modo | Si el correo no llega, Andrés mira en spam o en github.com/notifications; caduca en 1 día y Oscar puede repetir el envío. Si falta un secreto, crearlo desde el gestor. Si el Vigía quedó desactivado, **Enable workflow** |
| 5. Render | Sí, mientras el panel viejo solo esté **suspendido** (Settings → Resume Web Service). La clave `sb_secret_`: sí, volviendo a pegar la antigua (no se desactivó) | Si el despliegue sale en rojo, abrir **Logs** y revisar las variables (nombre exacto, sin espacios). Si dice origen o sesión rechazada, revisar `PANEL_ORIGIN`. Si «Buscar ahora» da error, revisar la llave y `GITHUB_REPOSITORIO` |
| 6. Apify | Sí (volver a pegar el token anterior) | Sin token válido el rescate con Apify se salta y la búsqueda sigue igual |
| 7. Claude | Sí, los flujos (**Enable workflow**). El secreto borrado no vuelve, pero la búsqueda no lo usa | Nada urgente |
| 8. Comprobación | — | Si la búsqueda sale en rojo: abrir la corrida, pulsar el paso en rojo y seguir [OPERACION_Y_RECUPERACION.md](OPERACION_Y_RECUPERACION.md) |

**Cómo pedirle ayuda a Oscar:** abrir la corrida en rojo en Actions, copiar la dirección de la página (la barra del
navegador) y mandársela con una captura de pantalla del paso en rojo. Oscar, como colaborador, puede ver las corridas
y volver a lanzarlas. **Nunca mandar claves ni contraseñas**: si hace falta cambiar una, la cambia Andrés.

---

## 10. Accesos que le quedan a Oscar al final

Andrés es el dueño y el contacto principal de todo: los avisos le llegan primero a él y los cobros solo a él.

| Servicio | Rol de Oscar | Qué puede | Qué no puede | Cómo se lo quita Andrés |
|---|---|---|---|---|
| GitHub (repositorio) | Colaborador, **Write** | Corregir código, abrir y fusionar PR, ver y lanzar corridas en Actions | Ver o cambiar secretos y variables, cambiar ajustes, invitar personas, transferir o borrar el repositorio | Settings → Collaborators → **Remove** junto a Oscar |
| Supabase (organización de Andrés) | **Developer** | Ver las claves, ver las tablas, usar el SQL Editor | Cambiar la facturación, los ajustes, la contraseña de la base o los miembros | Organization settings → Team → «…» junto a Oscar → **Remove**. Como Developer ve las claves, después conviene crear una `SUPABASE_SECRET_KEY` nueva ([CEDER_EL_PROYECTO.md](CEDER_EL_PROYECTO.md), Fase 4) |
| Render | **Ninguno** (salvo que Andrés tenga Pro y lo invite) | — (sus arreglos de código se instalan solos) | Ver registros, reiniciar o cambiar variables | Nada que quitar |
| Apify y Claude | Ninguno | — | — | Nada que quitar |
| Panel | **Operador** (su correo en `PANEL_OPERATOR_EMAILS`) | Entrar al panel y ver y gestionar clientes | Cambiar las variables de Render | Render → Environment → borrar su correo de `PANEL_OPERATOR_EMAILS` → Save; y Supabase → Authentication → Users → borrar su usuario |
| Avisos del Vigía | Segundo mencionado en el issue | Recibir el correo de los avisos | — | Settings → Secrets and variables → Actions → Variables → `AVISO_GITHUB_USUARIO` → dejar solo `andresmmantilla` |
