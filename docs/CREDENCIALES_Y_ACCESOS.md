# Dónde guardar los accesos y qué significa cada clave

Actualizada el 1 dic 2026 (escrita el 6 nov; 16 nov: panel en Render, sin Brave ni Cloudflare; 1 dic: tabla
de credenciales y accesos con su dueño para el traspaso).

Para Oscar y el propietario que recibe el proyecto. **Este documento es un índice: no se rellena con contraseñas.**
Los valores privados se guardan en un gestor de contraseñas y se copian a la configuración del programa cuando corresponda.

## Un lugar para consultarlos después

Recomendación: [Bitwarden](https://bitwarden.com/), con una organización y una colección compartida llamada **Adaptia Jobs**.
Si el cliente ya utiliza un gestor con bóvedas compartidas, puede conservarlo; la organización de entradas siguiente sirve igual.

1. Crear la colección compartida con el propietario del proyecto. Revisar las opciones/condiciones del plan del gestor.
2. Cada persona entra con su propia cuenta. Invitar al cliente a la colección mediante el gestor; no compartir la contraseña
   maestra de una cuenta. El propietario del programa debe poder administrar y recuperar los accesos que recibe.
3. Crear las entradas indicadas abajo, con nombres claros y los valores en los campos privados del gestor.
4. Copiar desde el gestor al secreto de GitHub correspondiente. Guardar primero en el gestor: GitHub no devuelve el valor
   después de guardarlo, solo permite sustituirlo o eliminarlo.
5. Comprobar que el cliente puede abrir las entradas, identificar su función y consultar los valores necesarios antes de
   terminar el traspaso. Al cerrar el soporte, revisar los accesos que continúan vigentes según lo acordado.

El gestor es para consultar/compartir accesos entre administradores. GitHub Secrets es para que el programa los use.
El repositorio, la página pública, las tablas de vacantes y este chat no son almacenes de contraseñas.

## Mapa de credenciales

| Nombre de entrada sugerido en el gestor | Qué contiene / para qué sirve | Dónde lo usa el programa |
|---|---|---|
| **Supabase — contraseña de la base** | Contraseña PostgreSQL elegida al crear el proyecto o al restablecerla en Database Settings. Permite construir la conexión administrativa | Está dentro de `SUPABASE_DB_URL`; no tiene un secreto separado en la versión actual |
| **SUPABASE_DB_URL — conexión completa** | URI de Session pooler: incluye usuario, contraseña codificada, servidor, puerto 5432 y nombre de base. Es privada porque contiene la contraseña anterior | GitHub Actions → Repository secrets → `SUPABASE_DB_URL` |
| **SUPABASE_BACKUP_KEY — respaldos** | Clave aleatoria generada de 32 bytes, representada normalmente por 43 caracteres. Cifra/descifra los cortes | Repository secrets → `SUPABASE_BACKUP_KEY` |
| **SUPABASE_SECRET_KEY — API** | Secret key o service_role proporcionada por Supabase. El programa guarda vacantes por REST con ella | Repository secrets → `SUPABASE_SECRET_KEY` |
| **SUPABASE_URL — dirección API** | Dirección del proyecto; no es una contraseña ni una conexión PostgreSQL | Repository secrets → `SUPABASE_URL` |
| **APIFY_TOKEN — LinkedIn** | Token de la cuenta Apify, con permisos para el refuerzo de ofertas formales y su presupuesto | Repository secrets → `APIFY_TOKEN` |
| **InfoJobs — API oficial (optativa)** | Client ID y Client secret de la aplicación registrada en developer.infojobs.net (`docs/ACTIVAR_INFOJOBS_API.md`). Sin ellos InfoJobs se lee por su página | Repository secrets → `INFOJOBS_CLIENT_ID` e `INFOJOBS_CLIENT_SECRET` |
| **Panel — operadores** | Correos que pueden entrar al panel, separados por comas. No es una clave, pero conviene registrarlo | Render → servicio del panel → Environment → `PANEL_OPERATOR_EMAILS` |
| **Panel — dirección** | Dirección HTTPS del panel (por ejemplo, la de Render). No es una clave | Render → Environment → `PANEL_ORIGIN` |
| **Panel — conexión a Supabase** | Las mismas `SUPABASE_URL` y `SUPABASE_SECRET_KEY` de arriba; el panel las usa en el servidor, nunca en el navegador | Render → Environment → `SUPABASE_URL` y `SUPABASE_SECRET_KEY` |
| **Usuarios del panel** | Cada operador entra con su correo y contraseña de Supabase Auth (Authentication → Users). Cada persona guarda la suya | Supabase → Authentication; no va en GitHub ni en Render |

La contraseña de acceso a la cuenta Supabase (o su inicio de sesión con Google/GitHub) es otro acceso personal. No se pega
en `[YOUR-PASSWORD]`. Las cuentas personales GitHub/Supabase/Apify se mantienen con usuarios propios e invitaciones al
proyecto. El cliente recibe propiedad/permisos y credenciales del servicio, sin utilizar la cuenta personal de Oscar.

GitHub genera `GITHUB_TOKEN` para los flujos: no hace falta inventar esa contraseña ni guardarla como secreto del repositorio.
La web antigua de Cloudflare y la búsqueda con Brave se retiraron: sus claves ya no se usan y no hace falta crearlas.

**La contraseña PostgreSQL y `SUPABASE_DB_URL` no son dos contraseñas diferentes:** la segunda es una dirección que lleva
la primera dentro. `SUPABASE_SECRET_KEY` y `SUPABASE_BACKUP_KEY` sí son claves diferentes, con funciones independientes.

## Tabla de credenciales y accesos

Actualizada el 1 dic 2026 (P-21.28, día del traspaso). **Nunca se escriben valores aquí.** Tras el traspaso **el dueño
de todo es Andrés** (cuenta de GitHub `andresmmantilla`); Oscar conserva solo accesos limitados
([TRASPASO_PASO_A_PASO.md](TRASPASO_PASO_A_PASO.md) §10). «Dónde se cambia» es el sitio donde vive el valor: se guarda
primero en el gestor y después se pega allí. Los menús de GitHub, Render, Supabase y Apify pueden cambiar un poco.

### Secretos de GitHub Actions (Settings → Secrets and variables → Actions → Secrets)

| Secreto | Para qué sirve | Dueño | Dónde se cambia | Caduca | Qué se rompe si falta o caduca |
|---|---|---|---|---|---|
| `SUPABASE_URL` | Dirección de la API del proyecto | Andrés | Copiar de Supabase → Project Settings → API; pegar en GitHub **y** en Render | No | Todo: búsqueda, copias y panel sin base |
| `SUPABASE_SECRET_KEY` | Clave de API del servidor (lee y escribe vacantes y estado) | Andrés | Supabase → Project Settings → API Keys; pegar en GitHub **y** en Render, siempre juntas | Una `sb_secret_…` no; las *legacy* `service_role` se retiran a principios de 2027 (el Vigía avisa solo si la clave es de ese tipo) | Búsqueda y panel sin base |
| `SUPABASE_DB_URL` | Conexión directa a PostgreSQL (migraciones, copias, diagnóstico) | Andrés | Supabase → restablecer la contraseña de la base y regenerar la URI ([abajo](#cómo-completar-your-password)) | No, salvo que se cambie la contraseña | Bodega, copias y migraciones en rojo |
| `SUPABASE_BACKUP_KEY` | Cifra y descifra las copias de seguridad | Andrés (la recibe de Oscar en el gestor) | No se renueva: se **custodia** en el gestor | No | Las copias nuevas fallan; sin la clave guardada fuera de GitHub, las ya hechas no se pueden descifrar. Si se cambia, conservar la anterior mientras existan copias con ella |
| `APIFY_TOKEN` | Posts de LinkedIn y rescate pagado con Apify (tope mensual en `datos/config.yaml`) | Andrés (cuenta de Apify propia) | Apify → Settings → API & Integrations; pegar en GitHub | No (Apify admite caducidad opcional al crearlo) | Se saltan los posts y el rescate de Apify; la búsqueda sigue sin ellos |
| `AVISO_NOCTURNA_URL`, `AVISO_CAPTURA_URL`, `AVISO_RESPALDO_URL` (optativos; **hoy no existen**) | Avisos de Healthchecks si la Bodega, la Captura o la copia no corren | Andrés (cuenta de Healthchecks) | Healthchecks → cada chequeo → copiar la URL; pegar en GitHub | **Sí: Healthchecks borra la cuenta si no se entra 1 vez al año** | Nadie se entera de una caída por correo (el Vigía sigue avisando por issue) |
| `INFOJOBS_CLIENT_ID` e `INFOJOBS_CLIENT_SECRET` (optativos; **hoy no existen**) | API oficial de InfoJobs | Andrés, si InfoJobs reabre el registro | developer.infojobs.net ([ACTIVAR_INFOJOBS_API.md](ACTIVAR_INFOJOBS_API.md)) | No | Nada: InfoJobs se lee por su página, con menos datos |
| `SUPABASE_URL_DESTINO`, `SUPABASE_SECRET_KEY_DESTINO`, `SUPABASE_DB_URL_DESTINO` (**hoy no existen**) | Solo para copiar a otro proyecto con `traspaso.yml` (el 1 dic no se usa: la base se transfiere, no se copia) | Andrés | Se crean para ese traspaso y se borran al terminar | No | Solo falla ese traspaso |
| `CLAUDE_CODE_OAUTH_TOKEN` | Flujo «Revisar con Claude» (`por_confirmar_claude.yml`, P-21.30). Los dos flujos de revisión de PR con Claude se quitaron el 1 dic (P-21.28) | Hoy Oscar (suscripción personal); **se reemplaza por el token de Andrés** (P-21.30) | Andrés genera el suyo con `claude setup-token` y lo pega encima (lápiz → Update): [TRASPASO_PASO_A_PASO.md](TRASPASO_PASO_A_PASO.md) §7. **No se borra** | Sí: dura 1 año y va ligado a la suscripción de quien lo creó | Solo falla «Revisar con Claude»; la búsqueda y el panel no lo usan |
| `GITHUB_TOKEN` | Lo pone GitHub en cada corrida. Con él «Dependabot automático» fusiona los PR de parche o menor (permiso de escritura solo en ese trabajo y solo para PR de Dependabot) | GitHub | Nada que hacer | Dura lo que la corrida | — |

### Variables, entornos y Pages de GitHub (Settings → Secrets and variables → Actions → Variables · Settings → Environments · Settings → Pages)

| Nombre | Para qué sirve | Dueño | Dónde se cambia | Caduca | Qué se rompe si falta |
|---|---|---|---|---|---|
| `CAPTURA_HORARIA_ACTIVA` (variable, `true`) | Enciende la captura horaria en instalaciones manuales; con la instalación automática vigente (la de hoy) la captura corre igual. Conservarla en `true` | Andrés | Variables | No | Hoy nada; en una instalación manual, la captura horaria no corre y las vacantes llegan una vez al día |
| `AVISO_GITHUB_USUARIO` (variable) | A quién menciona el Vigía en el issue «Atención: Adaptia» (tras el traspaso: `andresmmantilla, oscargarciaux-maker`) | Andrés | Variables | No | El issue se abre sin mención: nadie recibe el correo |
| `SUPABASE_PLAN` (variable; `pro` tras el traspaso) | Plan contra el que el Vigía y el inventario miden la base y las copias, y cuántas copias semanales se guardan (8 en Pro, 2 en el gratuito) | Andrés | Variables | No | Se mide contra el plan gratuito: avisa antes de tiempo (nunca calla un aviso) y **la copia siguiente borra las semanales viejas y deja solo 2** (también si se escribe mal: solo vale `pro`) |
| `ESTADO_SUPABASE_ACTIVO` (variable; **hoy no existe**) | Solo para instalaciones manuales antiguas | — | — | — | Nada: «Preparar Supabase» lo deduce de la base |
| `PAGES_POR_ACTIONS` (variable) | **Sobra:** era de la web antigua de Pages | — | **Borrarla** (papelera) | — | Nada: ningún flujo ni código la lee |
| Entorno `reloj` (Wait timer 30) | Hace que el Reloj espere 30 min entre relevos | Andrés | Settings → Environments ([ACTIVAR_RELOJ.md](ACTIVAR_RELOJ.md)) | No; **desaparece si el repositorio se hace privado en el plan Free** | El Reloj se para y la búsqueda llega 8–12 h tarde |
| Entorno `github-pages` | **Sobra:** era de la web antigua | — | **Borrarlo** (Delete environment) | — | Nada |
| GitHub Pages | **Sobra:** sigue activo sobre la rama `publicado` y da 404; CLAUDE.md prohíbe reintroducir la web | — | **Desactivarlo:** Settings → Pages → «…» → Unpublish site, o `gh api -X DELETE repos/<dueño>/<repositorio>/pages` | — | Nada. Mientras siga activo, un archivo servible de `publicado` podría volver a publicarse |

### Variables del panel en Render (servicio del panel → Environment)

| Nombre | Para qué sirve | Dueño | Dónde se cambia | Caduca | Qué se rompe si falta |
|---|---|---|---|---|---|
| `SUPABASE_URL` y `SUPABASE_SECRET_KEY` | Las mismas de GitHub; el panel las usa en el servidor, nunca en el navegador | Andrés | Render → Environment (a la vez que en GitHub) | Ver arriba | El panel no carga datos |
| `PANEL_ORIGIN` | Dirección HTTPS del panel (no es una clave) | Andrés | Render → Environment | No | La sesión se rechaza |
| `PANEL_OPERATOR_EMAILS` | Correos que pueden entrar al panel, separados por comas (no es una clave) | Andrés | Render → Environment | No | Nadie entra al panel |
| `GITHUB_ACCIONES_TOKEN` | «Buscar ahora» (lanza `bodega.yml`): token fino solo de este repositorio, permiso «Actions: lectura y escritura» | Andrés (lo crea el 1 dic) | GitHub → Settings → Developer settings → Fine-grained tokens; pegar en Render | **Sí: 1 dic 2027** (el Vigía avisa 30 días antes, `datos/caducidades.yaml`); además **GitHub lo revoca si pasa 1 año sin usarse** | «Buscar ahora» da error (el panel lo explica); la búsqueda automática sigue |
| `GITHUB_REPOSITORIO` | `dueño/nombre` del repositorio (tras el traspaso: `andresmmantilla/Search_Adaptia_Jobs`) | Andrés | Render → Environment | No | «Buscar ahora» da error |

### Cuentas (no son secretos del programa, pero sin ellas no se puede cambiar nada)

| Cuenta | Qué permite | Dueño | Caduca o se pierde | Qué se rompe si se pierde |
|---|---|---|---|---|
| GitHub (dueño del repositorio) | Secretos, variables, flujos, Pages, colaboradores | Andrés (Oscar: colaborador Write) | No | Nadie puede renovar secretos ni reactivar flujos |
| Supabase (organización Pro) | Base, Storage de copias, claves de API, usuarios del panel (Authentication → Users) | Andrés (Oscar: Developer) | La tarjeta o el plan Pro | Pausa, solo lectura o HTTP 402 en toda la API |
| Render | El servicio del panel y sus variables | Andrés | Nada periódico en el plan gratuito | El panel deja de estar en línea |
| Apify | Token y límite de gasto mensual (Billing → Limits) | Andrés | El plan, si se paga | Sin posts ni rescate pagado |
| Healthchecks (cuando se configure) | Avisos por correo de las corridas | Andrés | **Se borra si no se entra 1 vez al año** | Sin avisos por correo |
| Gestor de contraseñas (colección «Adaptia Jobs») | Guarda todos los valores de arriba | Andrés | Según el plan del gestor | Sin copia de las claves (la de las copias no se puede recuperar) |

**Dos caducidades de GitHub que no son un secreto pero apagan todo:**

- Un token personal que no se usa durante **1 año** lo revoca GitHub.
- En un repositorio público, GitHub desactiva los horarios (`schedule`) tras **60 días sin actividad** en el repositorio
  (por ejemplo, sin commits). Se desactiva cada flujo programado, también el Reloj. Para reactivarlos: Actions → elegir el
  flujo → **Enable workflow**. «Repo vivo» y el Vigía lo evitan y avisan ([SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#commit)).

**No hacer privado el repositorio en el plan Free:** el Wait timer del Reloj desaparece y los minutos de Actions dejan de
ser gratis (ver [TRASPASO.md](TRASPASO.md) §6).

## Recuperar los valores que ya se configuraron

GitHub Secrets no permite mostrar el valor guardado. Si todavía no existe una entrada en el gestor, buscar el original
en los registros privados del propietario o en el panel del proveedor. Si ese proveedor ya no permite consultarlo,
hay que sustituirlo coordinadamente y actualizar las configuraciones que lo utilizan; no se obtiene desde el repositorio.

La contraseña PostgreSQL desconocida se restablece desde Supabase. La clave de respaldo requiere atención especial:
si solo quedó en GitHub y no se conservó una copia, no se puede consultar allí después. Antes de regenerarla, revisar
qué cortes existentes dependen de ella y conservar las claves anteriores disponibles. Registrar desde ahora las claves
nuevas en el gestor evita repetir esa pérdida. Este documento no cambia ni recupera los valores de Secrets.

## Cómo completar `[YOUR-PASSWORD]`

En la conexión final, **se sustituye el bloque completo `[YOUR-PASSWORD]`, incluidos sus corchetes**, por la contraseña
PostgreSQL codificada para URI. No dejar corchetes alrededor de la contraseña ni pegar solo la contraseña en `SUPABASE_DB_URL`.
Se conservan el resto de la URI original: usuario, servidor, puerto y base.

En el método de PowerShell de [Instalación automática](INSTALACION_AUTOMATICA.md#contraseña-de-la-base-dentro-de-la-uri):

1. En el primer aviso se pega la URI original de Session pooler **todavía con `[YOUR-PASSWORD]`**.
2. En el segundo aviso se escribe la contraseña vigente de la base, sin añadir corchetes. Ese campo oculta lo escrito.
3. El comando reemplaza el marcador completo, codifica los caracteres especiales y copia la **URI final completa**.
4. Guardar esa URI en la entrada `SUPABASE_DB_URL — conexión completa` del gestor y copiarla al secreto homónimo de GitHub.
   Evitar copiar otro texto entre generar y pegar, porque reemplazaría el portapapeles.

La contraseña guardada en el campo de contraseña de la base del gestor permanece en su forma original. La codificación
solo cambia su representación dentro de la URI, no la contraseña del servidor. La URI completa sigue siendo privada.

## Ficha de cada entrada del gestor

Crear estos campos en el gestor, no en este archivo:

- Nombre claro de la entrada y propósito.
- Valor privado en su campo de contraseña/secreto.
- Servicio y proyecto al que pertenece; enlace del panel para encontrarlo.
- Nombre exacto de secreto de GitHub donde se copia, si corresponde.
- Responsable y personas que deben tener acceso.
- Fecha de cambio y última comprobación válida, con enlace a la ejecución.

Para `Supabase — contraseña de la base`, guardar también como campo de referencia la URI **original** de Session pooler
que contiene el marcador, y distinguirla claramente de la URI **final** de `SUPABASE_DB_URL`. Así no hay que reconstruir
el servidor o el usuario de memoria. Comprobar siempre que corresponda al mismo proyecto que `SUPABASE_URL`.

## Cuando cambia una clave

- **Contraseña PostgreSQL:** actualizar la entrada de contraseña del gestor, regenerar la URI final con el método anterior,
  guardarla en el gestor y reemplazar `SUPABASE_DB_URL` en GitHub. Actualizar también otros consumidores de esa conexión.
- **Clave de API Supabase:** actualizar su entrada y `SUPABASE_SECRET_KEY`; no reemplazar con ella la contraseña de la base.
- **Clave de respaldo:** conservar en el gestor la clave anterior identificada por fecha/cortes mientras existan copias
  cifradas con ella. Cambiarla en GitHub no vuelve descifrables esos cortes con la nueva clave.
- **Token Apify:** actualizar su entrada y `APIFY_TOKEN`, conservando el historial y las reservas de presupuesto.
- **Clave de API Supabase en el panel:** si cambia `SUPABASE_SECRET_KEY`, actualizarla también en Render; si no, el
  panel deja de cargar datos.

Después de corregir `SUPABASE_DB_URL`, ejecutar **Diagnóstico → solo_conexion_db=true**. El éxito confirma la autenticación
y una consulta de solo lectura, sin migraciones. La preparación automática es otra comprobación: importa el corte,
aplica lo pendiente y activa el estado central. Ninguna de ellas se acredita solo por guardar un secreto o fusionar un PR.

## Alcance de esta guía

Esta guía no configura una bóveda ni modifica secretos o bases de datos. El propietario prepara el gestor, la invitación
y los permisos desde sus cuentas. El proyecto conserva esta referencia sin valores privados para
que el cliente entienda qué buscar y dónde actualizarlo. No es necesario fusionar documentación para utilizar un gestor.
