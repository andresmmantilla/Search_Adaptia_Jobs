# Contrato vigente — las reglas de hoy, ya resueltas

**Objetivo del producto (decisión 27 nov):** una persona de cualquier país crea su perfil y recibe vacantes que le
sirven según sus características. Si pide remoto mundial, le llegan de todo el mundo. El idioma lo decide el perfil,
no el país donde vive: si pide español, solo en español aunque viva en un país que no habla español; si pide inglés,
le llegan en inglés aunque viva en un país hispanohablante, en Brasil o en cualquier otro. El origen LATAM/España es
histórico. Los idiomas de aviso aceptados siguen siendo solo español e inglés.

Fuente principal de las reglas del proyecto (estado al 1 dic 2026, hasta v52 y las decisiones del 27 al 30 nov). Cada regla dice cómo es **hoy**; entre
paréntesis va el contrato de donde sale, por si hace falta el detalle. Si una versión posterior corrigió a otra, aquí
solo queda la posterior. Los `docs/CONTRATO_DATOS_vNN.md` son históricos: se conservan porque el código y las pruebas
los citan, pero no se editan ni se crean nuevos.

**Cómo se cambia una regla:** se edita este documento y se añade una línea en `docs/HISTORIAL_CAMBIOS.md`, en el mismo
PR que el código, y se actualiza la fecha de arriba. Un campo nuevo se escribe aquí primero y después en el código.

**Palabras que se usan aquí:** *perfil* = un cliente + un cargo con sus condiciones · *meta* = vacantes al día de un
perfil · *techo* = límite técnico interno de vacantes nuevas del día (600; P-21.37: ya no lo ajusta el operador) · *lote* = las vacantes elegidas del día · *bodega* = todo lo
guardado de los últimos 30 días · *va corto* = está bajo su umbral de aviso · *umbral de aviso* = `cobertura.aviso_bajo` de
`datos/config.yaml` (**10**, la meta) o la meta del perfil si es menor (min(meta, 10), `afinidad.umbral_aviso`; P-11.3b);
para la **Comunidad**, min(su meta, `cobertura.comunidad_bajo`, **5**; opción A de Oscar, 29 nov; hasta la P-20.5 era la cifra del rescate):
bajo él el operador ve avisos de cobertura y la persona va primero en las prioridades (orden de comprobación de
enlaces y de relectura, doble turno y lugares primero, «Por confirmar») · *umbral del rescate pagado* =
min(meta, `cobertura.rescate_bajo`), nunca menos de 5 (`afinidad.umbral_rescate`; **10** desde el 30 nov, P-20.5,
decisión de Oscar con el ritmo de Starter; antes 5): solo bajo él se gastan el refuerzo por perfil, Apify, los posts y
el seguimiento de reclutadores; quien recibe 5–9 sin llegar a su meta también entra; la Comunidad sigue en 5 (las cifras son independientes;
P-11.3, decisión de Oscar del 28 nov) · *mínimo de 5* = el de la selección (ampliadas, Comunidad,
posts asignados, reparto del lote), fijo en el código · *rescate* = completar con vacantes de
la bodega · *ampliación* = último recurso que relaja algo · *exacto / similar / cercano* = qué tan parecido es el
título al cargo · *Comunidad* = el cliente que es el grupo de WhatsApp.

## 1. Modos de trabajo

- **Modo panel** (hay una versión de configuración vigente en Supabase): clientes con perfiles, cargos y metas; la
  captura busca solo los cargos y lugares de esa versión y asigna por perfil (v6, v21).
- **Modo heredado** (sin versión vigente): seis cargos fijos, veinte vacantes por cargo. Solo filtran el cargo (mapa de cargos), 30
  días, que siga abierta, sin repetir, enlace comprobado y que se pueda postular desde el país elegido. Inglés, nivel y
  años solo se muestran como columnas. Nada de lo que sigue cambia este modo salvo que se diga (v6, v24).
- La captura no guarda perfiles ni datos de clientes en su estado público, reportes ni cachés (v6).

## 2. Ubicación y países

- **Cualquier país:** la residencia de un perfil y los lugares donde trabajaría pueden ser de **cualquier país** del
  mundo; una vacante sirve si cumple el perfil, no por ser de LATAM o España (decisión 27 nov; v23, v40).
- **Brasil es un país como cualquier otro:** quien vive en Brasil recibe remotas mundiales y vacantes de Brasil, en
  español o inglés según su perfil. Deja de valer la restricción de v12 (Brasil solo dentro de remotas para varios
  países) (decisiones 27 nov y 1 dic): Brasil es un país cubierto (`cobertura` ya no lo excluye), «Remote - LATAM» /
  «Remoto LATAM» lo incluye y cuenta como país desde el que se aplica. El idioma sigue filtrando aparte: quien solo
  acepta español no recibe avisos en portugués.
- **Dónde trabajaría:** el perfil tiene hasta 10 filas `{países, ciudades, modalidades}`; la primera es donde vive.
  Cada fila necesita un país o una ciudad y al menos una modalidad; las regiones se convierten en sus países al guardar.
  La ubicación cumple si **alguna fila** acepta la vacante; si ninguna, los motivos son los de la primera. Los perfiles
  sin filas se convierten solos con el mismo resultado de antes (`Perfil.filas`); el importador conserva sus columnas
  (v30).
- **Si el aviso nombra un país, manda ese país.** Un país cubierto cuenta solo si está en `paises`; uno de fuera, si el
  aviso lo nombra (`paises_mundo`) (v49).
- **Remota:** sirve si está abierta a un país de la fila, es mundial, o nombra el país de la persona aunque sea en la
  letra pequeña. «Anywhere in <lugar>» o «en cualquier parte de México» no es mundial: manda el lugar nombrado;
  «anywhere in LATAM» sigue siendo LATAM (v49, v50).
- **Un solo país y nada más:** una remota que nombra un único país y no dice nada más de quién puede postular
  («Remote, USA», «Remote · United States») es **solo para ese país** (decisión de Oscar, P-16.5, 28 nov).
- **Horario (P-16.5, decisión de Oscar, 28 nov):** una remota con franja horaria que **no exige residencia, permiso de
  trabajo ni país** («within CET», «GMT-5», «US time zones», «overlap with EST», «9am–5pm EST») sirve a quien vive en
  un huso a **3 h o menos** de esa franja, nombre o no un país el aviso. La zona de la persona es la del país donde vive
  (`datos/paises.yaml`, solo los países cubiertos) más las que marcó en `acepta_horario` (hasta 12 zonas `UTC±H`); sin
  ninguna, la franja no la abre. No abre si el aviso **menciona** residencia, nacionalidad, autorización o contratación
  por país en cualquier parte («residents of», «live in», «citizen», «authorized», «eligible», «outside the US», «hire
  in», «within the EU», «ITAR», «US-based», «radicar», «domicilio»…: mejor perder una apertura que abrir una restricción
  real), permiso de trabajo, visado o «W-2», estar en un país («you must be in the US»), un país pegado a dónde vive o a la ubicación
  («Based in the US», «Location: Remote (US)», «rol con base en Colombia»), «anywhere in <lugar>», «US only» en la
  ubicación o el título, una región en la ubicación o el título («Remote, LATAM / EU timezone overlap»), una lista de la
  letra pequeña («candidates based in the US»), si el portal exige vivir allí (Get on Board `remote_local` o
  `fully_remote` con zona: «Remote - <países o zona>») o si el operador confirmó los países. Solo remotas. Las siglas («EST», «CET») cuentan en
  mayúsculas o, en minúsculas, junto a una hora, «within/during/overlap with» o «time/hours/zone»: «c'est» o «Roma
  est» no son horarios. Se guarda en `franja_utc`
  (la franja tal como la dice el aviso: «EST» es [-5, -5]) solo cuando abre. Sin `franja_utc` (vacantes guardadas antes)
  sigue la regla de v49: la franja solo abre una remota que **no nombra país** y solo para las zonas marcadas, cada una
  ±1 h sobre `zona_utc` (v35, v49).
- **«From anywhere» en la descripción (P-16.5, decisión de Oscar, 28 nov):** «work (remotely) from anywhere», «100%
  remote (from anywhere)», «can be based anywhere (in the world)», «trabajar desde cualquier lugar» o «desde cualquier
  parte del mundo» marcan la remota como de **alcance mundial**, para cualquier residencia (nota «remota desde cualquier
  lugar según el aviso»). Solo si la frase habla de dónde trabaja o vive la persona. No cuenta con negación («this is
  not a work from anywhere role», «… is not possible»), acotada («anywhere in the US», «within your country of
  residence»), como beneficio («work from anywhere 4 weeks a year», «hasta tres meses al año…», «perks»), dicha de la
  empresa, sus clientes o su producto («teams/customers … from anywhere», «ideas can come from anywhere»), ni con las
  mismas restricciones que la franja (residencia, permiso, país, lista, portal u operador; si una observación de la
  vacante es de Get on Board «Remote - <país>» o del operador, ninguna se amplía). La misma mención de residencia o un
  beneficio también impiden que «work from anywhere» abra los países cubiertos por «contratación remota explícita» o
  por la letra pequeña, como hacía antes (Thermos, P-16.5).
- **Residencia obligatoria:** en una remota con frase de residencia, solo valen los países de esa frase. «US-based»
  solo restringe si habla de la persona o del puesto, no de la empresa (v49).
- **Letra pequeña (español e inglés):** frases como «abierto a candidatos de…», «puedes postular desde…», «remote
  Latin America», «100% remote, LATAM only», «candidates based/located/residing in…», «you are based in…», «this role
  will be based remotely in…» o «remotely from anywhere in the world» **suman** los países de la lista que sigue a una
  remota que nombra un país concreto, también si ese país es de fuera (la sede: «Remote, USA» + «open to candidates
  residing in Latin America»); nunca recortan ni pisan una restricción de residencia. «Anywhere in the US» no es el
  mundo, «Eastern Europe» no es España y «… are not eligible» después de la lista no abre. Las frases de la empresa
  («our team based in…», «a fully remote Latin American startup», «clients worldwide»), de
  beneficios o vagas no abren nada (v50; P-16.4).
- **Región escrita en la ubicación** junto a países de fuera: «Remote, Ireland, Europe, United States» o «Remote,
  Canada, EMEA, United States» abren Europa; «Remote - Americas, Remote EU», LATAM y Europa. «EU» solo cuenta en
  mayúsculas («Eu, France» es un pueblo) (P-16.4).
- **Presencial e híbrida exigen ciudad:** la fila necesita ciudades y el aviso debe nombrar una o quedar a 50 km o
  menos. Motivos: «falta la ciudad en el perfil» y «oficina sin ciudad confirmada». Una región no sirve para
  presenciales. La ciudad implica su país (v24, v38, v49).
- **La ciudad no anula el país:** el nombre de una ciudad solo cuenta si el país del aviso es uno de la fila
  (o el de la ciudad, en una fila sin países): «Santiago» de Chile no acepta «Santiago de Cali». Una fila solo con
  ciudades toma el país de esas ciudades si todas apuntan al mismo (v49).
- **Vacante sin modalidad declarada:** solo si el perfil acepta las tres modalidades y su país está entre los de la
  vacante; nunca se inventa la modalidad (v8).
- **Remoto dicho en la descripción** (P-21.25): además de «100% remoto», «modalidad remota», «home office»…, cuentan
  «trabajo/trabajar desde (tu) casa», «desde la comodidad de tu hogar», «esquema remoto», «puesto remoto», «la
  posición/vacante es remota» y el teletrabajo como modalidad («modalidad teletrabajo», «100% teletrabajo»). No
  cuenta si se niega, si se acota a unos días («1 día desde casa», «2 días de teletrabajo», «home office los
  viernes»), si es una posibilidad o un beneficio («posibilidad de trabajo remoto», «vales de home office») ni el
  «teletrabajo» suelto de una lista de beneficios; «híbrido» sigue mandando.
- **Ciudad por su entidad** (P-21.25): un tramo posterior de la ubicación que es un apodo con ciudad de
  `datos/alias_lugares.yaml` y del país del aviso decide la ciudad: «Polanco, DIF, Mexico» (colonia o alcaldía +
  entidad, como escribe Indeed) es la Ciudad de México; el «DF» de Brasil no.
- **Lectura de lugares** (`buscador/paises.py`, sin IA): tabla ISO completa de 249 países (`datos/paises_mundo.yaml`)
  con siglas, nombres y subdivisiones; los nombres ambiguos nunca deciden solos; AR, CO y PA tras una ciudad solo
  cuentan si la ciudad es de ese país; PA es Panamá y PY Paraguay (v13, v14, v15). GeoNames (CC BY 4.0) da el país de
  una ciudad de fuera solo si tiene 5× más habitantes que otro país (20× frente a uno cubierto); si no llega, no se
  adivina. La lista curada de `datos/paises.yaml` siempre manda (v19, v38). La sigla de un estado de EE. UU. manda sobre la ciudad homónima («Panama City, FL» es EE. UU.); códigos
  postales, provincias de Canadá y Australia, «US-Remote» y apodos de `datos/alias_lugares.yaml` (v38). Áreas
  metropolitanas de `datos/areas_metropolitanas.yaml` (v32). Una región como ubicación vale solo si el aviso no es
  presencial ni híbrido; vale la región del título si la ubicación no dice ningún lugar (v19).
- **El país escrito al final manda** en una ubicación de un solo lugar («ciudad, región, país», un único país con su
  nombre): el nombre de un estado o región de otro país en los tramos de antes no suma ese país («Califórnia, Paraná,
  Brasil» es solo Brasil; «Birmingham, Alabama, United States», solo EE. UU.). Los errores conocidos de un portal se
  corrigen por texto exacto en `datos/ubicaciones_corregidas.yaml`, con evidencia del aviso («California, Pará,
  Brasil» de LinkedIn es EE. UU.) (7.E, 27 nov).
- **El cliente ve la ubicación corregida** en todo lo que recibe o puede ver: WhatsApp, Vacantes, ficha, «Por
  confirmar» y los dos CSV («California, United States», no «California, Pará, Brasil»). El operador ve además el
  texto del portal en el detalle («según el portal: …»), para revisarlo. `ofertas` v1 y los resúmenes guardados
  conservan el texto del portal: la corrección se aplica al mostrar, no al guardar. Sin corrección, se ve igual que
  antes (decisión de Oscar, P-7.F, 27 nov).
- «Autorizado para trabajar en el país» se refiere al país del propio aviso (v14). `puede_trabajar_en` admite hasta 60
  países y el importador acepta regiones (v26).
- **Get on Board:** `fully_remote` = cualquier país; `remote_local` = los países de `location_tenants`; sin país,
  «por confirmar» (v18).
- **Admisión y limpieza:** en modo panel se conserva una vacante de fuera si sirve a algún perfil (`_sirve_a_perfiles`;
  por horario, si tiene `franja_utc` y algún perfil que acepta remoto vive o marcó una zona a 3 h o menos, P-16.5; o,
  sin ella, si no nombra país). Una vacante se conserva si sirve a algún perfil, sea del país que sea
  (decisión 27 nov; v24, v40, v49).
- **En caso de duda, no entra.** Un país desconocido nunca completa la meta (excepción: los posts, §10) (v17, v23, v28).

## 3. Idioma

- Solo se entregan avisos en **español o inglés**, y solo los idiomas que acepta el perfil: a quien solo acepta
  español nunca le llega un aviso en inglés (v12, v27, v44). **El idioma lo decide el perfil, no el país donde vive**
  (decisión 27 nov).
- `es` o `en` solo con **evidencia positiva**: palabras exclusivas, proporción mínima y ventaja frente a 14 idiomas de
  referencia. Sin evidencia, el idioma queda vacío y no se entrega (salvo un post, que va «sin dato»: P-20.7, §10).
  Un bilingüe español-inglés pasa (v15).
- Sin descripción no se sabe el idioma y la vacante no se entrega (v40, v50).
- Un título cuenta como español con `datos/titulos_idioma.yaml` (editable); títulos con palabras del portugués no
  cuentan (v44, v49).

## 4. Cargo, afinidad y funciones

- **Grados del cargo:** exacto, similar y cercano; los cercanos entran directo, después de exactos y similares. Los
  grados describen afinidad del cargo, no un puntaje de contratación (v6, v27).
- **Cargo operativo** (`panel/contenido.py::cargo_operativo`): un solo cargo rellenado para clasificar, asignar y
  mostrar: lo que escribió el operador, los sugeridos si no puso ninguno, los títulos aprendidos y, si no tiene
  funciones propias, la huella de su familia del mapa más la calculada de noche (`panel_ajustes.huellas_cargos`) (v49).
- **Evidencia de funciones** (sin IA): `fuerte`, `debil`, `ninguna`, `sin_huella` y `otro_oficio`. `ninguna` y la falta
  del distintivo de un cargo compuesto («No menciona IA») **solo ordenan**: la vacante llega al final con «Funciones por
  confirmar». `otro_oficio` (señal de otro oficio, `datos/oficios_ajenos.yaml`) **no se entrega sola**: va a «Por
  confirmar». Un título que es exactamente un nombre del cargo, o uno aprobado, nunca se retiene (v49).
- **Título genérico + descripción** que nombra el cargo 2 o más veces = similar. **Coincidencia solo por funciones**
  (grado `funciones`) nunca se entrega sola: va a «Por confirmar» (v25).
- **Nombres hermanos en español** (mismo oficio, otro nombre) se usan **solos** para buscar y reconocer (grado
  similar), con el control de funciones: los títulos exactos en español de la familia del mapa y los compuestos del
  glosario (`datos/glosario_cargos.yaml`). Los «similares» del mapa (oficios vecinos) **no** se usan solos: siguen como
  sugerencias. Lo que el operador ponga en «excluidos» no se usa (v50).
- En español solo se busca lo que se reconoce: `consultas_es` = nombres en español del cargo y títulos exactos en
  español de su familia (v49). Plurales cuentan como singular y femenino = masculino (v37, v49).
- Un oficio parecido no se vuelve equivalente solo; no se inventan sinónimos. La expansión usa normalización,
  variantes, ESCO y términos editables; un cargo que solo busca por su nombre lo avisa (v6, v37).
- Una vacante del lote llega también a perfiles de otro cargo que la reconoce exacta o similar (nunca solo cercana);
  cuenta para su meta, no ocupa cupo del lote y nunca llega dos veces a la misma persona (v43). El `match_grade` es el
  del cargo que la recibe (v49).
- El importador añade nombres y funciones a cargos existentes; nunca quita (v27).
- Desarrollo genérico no cuenta como QA ni como IA (v4).
- **El nombre más largo dice el oficio:** un término de una sola palabra del cargo («tester», «qa») no basta si es parte
  del nombre de varias palabras de otro oficio del mapa que trae el título («Penetration Tester» es Ciberseguridad, no
  QA; «QA Tester» o «Software Tester» siguen siendo QA). Un término de varias palabras solo deja de bastar si ese
  nombre más largo trae además un `excluir` de la familia del cargo («analista de pruebas» dentro de «Analista de
  Pruebas de Seguridad», que QA excluye); sin ese `excluir`, sigue valiendo («Product Marketing Manager» es Marketing
  Manager). Vale también en plural y para los títulos en español del mapa. La
  similitud textual no cuenta si el título trae un `excluir` de la familia del cargo en el mapa («Analista de
  Pentesting» no es «analista de testing») (7.E y P-7.F, 27 nov).
- **Probar la seguridad es Ciberseguridad, no QA:** «Technical Security Tester», «Security Tester», «Analista de
  Pruebas de Seguridad» y sus equivalentes («security testing», «pruebas de seguridad») son similares de
  Ciberseguridad y QA los excluye («security tester»,
  «security testing», «pruebas de seguridad»). QA conserva sus tester de verdad (QA Tester, Software Tester, Test
  Engineer, Analista de Pruebas, QA funcional) (decisión de Oscar, P-7.F, 27 nov).

## 5. Qué descarta y qué solo ordena

- **Descartan solo:** (1) la ubicación (§2); (2) el idioma del aviso (§3); (3) las reglas del sistema: que siga abierta,
  enlace donde se postula comprobado, sin repetir, fecha de publicación confirmada y **máximo 30 días** (v27, v33).
- **Solo ordenan y dejan etiqueta** (nunca descartan): años de experiencia, nivel (junior/prácticas), **nivel de inglés
  exigido** («Pide inglés C1»), salario menor, palabras que el perfil no acepta, tipo de contrato, la antigüedad pedida
  por el perfil, la restricción «otra…» y la evidencia de funciones. Cada cosa que no cumple pesa como un grado menos;
  primero llegan las que encajan en todo (v27, v33, v35, v49). En un post, lo que dice y no encaja sí descarta y lo
  que no dice es «sin dato» (P-20.7, §10).
- Lo **no informado** (años, inglés) no descarta ni avisa (v27).
- **Experiencia:** un solo campo «Años de experiencia»; el rango es de N menos a N más con margen 3 o 4 (por defecto 3).
  Los perfiles antiguos sin ese campo conservan su mínimo y máximo. Con 5 años o más se etiqueta lo junior/prácticas;
  con 2 o menos no se mira la experiencia (v20, v22, v27).
- **Salario:** se compara en cualquier moneda con `datos/tasas_cambio.yaml` y margen del 10 %; no se convierte con
  monedas inestables (ARS, VES), monedas fuera de la tabla ni tasas de más de 120 días. Un «$» solo no es moneda. Solo
  decide si aparece la etiqueta (v26, v27). Las tasas se actualizan con `python -m buscador.tasas --actualizar`.
- **Palabras:** lo pedido como deseable («plus», «nice to have», «se valora»…) no cuenta como mención; en el título
  siempre cuenta (v22).
- **Prioridades** (`sectores_preferidos`, `palabras_preferidas`) solo ordenan (v22).
- Orden por calidad en Vacantes y WhatsApp: coincidencia del cargo, lo que no cumple, evidencia y fecha (v49).

## 6. Metas y Comunidad

- **Meta diaria por perfil** (0 a 120; un perfil nuevo empieza con 10; 0 = no busca). El cupo por cargo no se edita: lo
  calcula el servidor con las metas (v21).
- **Sin cupo/techo diario manual (P-21.37, Oscar 1 dic):** lo pedido del día es la **suma de las metas** de los perfiles
  activos (clientes y Comunidad). El operador no ajusta ningún tope: crear o editar un cliente nunca falla por un «cupo
  lleno» (UX A1). Solo queda un límite técnico **interno** de 600 vacantes al día (el lote de SQL 017; tarea 12.8):
  aplicar falla únicamente si las metas de los clientes reales pasan de 600, y la Comunidad recibe lo que quepa hasta
  ese límite. `techo_diario` se conserva en la configuración porque las funciones SQL ya registradas (015, 016, 019) lo
  leen, pero el servidor siempre lo guarda en 600, sea cual sea lo que llegue. Aplicar exige un total de al menos 1 y
  que cada cargo con cupo tenga un perfil activo (v21, SQL 015).
- **Cada persona recibe su meta del día, ni una más (P-21.37):** la suma de **todas** las pasadas del día (la nocturna,
  la segunda, las de cada hora, «Buscar ahora») y de todos los caminos (lote de su cargo, cruce desde otro cargo,
  ampliadas, reutilizadas, rescate, posts, «Por confirmar» —también el «Sirve» del operador—) nunca pasa su meta; una
  meta menor que 5 también es su tope (antes, nunca menos de 5). El número por persona y día es estable; lo que sobra
  hoy queda para mañana (reutilización, §7). Antes, fuera de «Buscar ahora», el lote se asignaba sin tope por persona:
  cada vacante de su cargo, y las de otro cargo que también la aceptaba (v43), le llegaba aunque ya tuviera su meta.
  Con el tope, del lote va primero lo que ya era suyo hoy, después lo de su propio cargo y al final lo del cruce, cada
  grupo por la coincidencia más fuerte. Si no se pudo leer lo asignado hoy, solo hasta min(meta, 5).
- **La madrugada no gasta la meta (P-24.9, 24 dic):** una captura horaria **antes de las 9:00 de Bogotá**
  (`ejecutor.HORA_CAPTURA_SIN_LOTE`) en un día que aún no tiene lote (ni filas del lote de hoy ni búsqueda del día
  registrada) no asigna nada (ni reutilización, ni rescate, ni
  posts, ni «Por confirmar»): la meta del día la llena primero la Bodega de las 6:30 con su lote. Antes, la captura de
  ~00:30 llenaba a casi todos con vacantes de días anteriores (96, 94 y 100 los días 22 a 24 dic) y la Bodega
  encontraba las metas casi llenas. La ejecución queda «parcial» con `resumen.espera_lote: true`. Si la Bodega no
  corre, su reintento (respaldos y Reloj) o la primera captura desde las 9:00 completan como siempre (meta, sin repetir); si el día ya
  tiene lote (la Bodega lo dejó sin repartir), la captura lo registra y completa a cualquier hora.
- **Una sola regla de «bajo su meta»** en todo el panel (Resumen, detalle del cliente, «Buscar ahora»): recibió hoy
  menos que su meta. Los avisos y prioridades del operador siguen con min(meta, 10) (P-11.3b), que el Historial muestra
  como «Hoy / su meta (máx. 10)».
- **«Le llega bien»** (Oscar, 1 dic): marca verde, con texto visible, para el perfil que en sus últimos 7 días con
  búsqueda (de la ventana de 14 de la cobertura) llegó a su meta del día 6 o más veces, con al menos 3 días medidos
  (`panel/cobertura.py`: `le_llega_bien`, `DIAS_LLEGA_BIEN`, `ACIERTOS_LLEGA_BIEN`; `/api/resumen-clientes` la trae por
  perfil). Si hoy va bajo su meta, manda «bajo su meta» y no se muestra. Se ve en el detalle del cliente (por perfil) y,
  en las tarjetas de cliente del Resumen y de Clientes, cuando se cumple en todos sus perfiles activos.
- **Tarjeta «Vacantes» del Resumen** (Oscar, 1 dic): la cifra grande es lo que **llegó hoy** a los clientes de la meta
  del día («108 / 140»: «Llegaron hoy a tus clientes (meta del día: 140)»), la misma cifra que la dona de «Metas del
  día» y la suma de las tarjetas de cliente. Lo que llegó es lo asignado hoy a cada cliente **activo**, Comunidad incluida
  (por cliente, de `/api/resumen-clientes`); la meta es la suma de las metas de esos mismos clientes activos (lo de
  Comunidad que cabe incluido). Un cliente archivado después de la búsqueda sale de las dos cifras.
  Lo que la búsqueda eligió por cargo va en una línea chica («La búsqueda eligió 140 por cargo»). Antes la cifra grande
  era lo elegido («140 / 140») aunque a las personas les hubieran llegado 108.
- **Comunidad** (grupo de WhatsApp): recibe **después** de los clientes reales, primero lo que no llegó a ningún
  cliente real, **hasta su meta del día** (también sumando las pasadas); puede recibir vacantes que también llegaron a
  clientes (v21, v43). El lote del día no pasa de lo pedido: si los cargos no llenan su cupo, lo que sobra se completa
  con vacantes que sirven a la Comunidad solo hasta la suma de las metas (antes, hasta el techo manual).
- Lo ya entregado hoy de un cargo que salió de la configuración se conserva en el lote; no recibe vacantes nuevas
  (v49).

## 7. Selección, completar y entrega

- Una oportunidad cuenta **una vez** aunque esté en varios portales o la reciban varios clientes; `ofertas` tiene una
  fila por vacante reconocida y no se rellenan cupos con copias (v5, v6).
- Variedad en el lote: idioma, nivel, país, modalidad y fuente; **máximo 2 por empresa** (4 solo como último recurso)
  (v11, v27). Nunca dos veces la misma vacante a la misma persona (v11), venga del lote o de cualquier paso que
  completa. Para eso se lee **todo** lo que cada persona de los cargos activos ya recibió, sin tope de filas, **una
  vez por corrida**, y esa lectura la usan el lote, la reutilización, el rescate, los posts y «Por confirmar» (P-12.1,
  P-12.15, 28 nov). **El lote del día tampoco repite:** una vacante del lote no se asigna a quien ya la recibió en otra
  ejecución (por el rescate, un post, «Sirve» u otro día), ni si trae entre sus `_ids_fusionados` una copia que la
  persona ya recibió (también hoy); a quien nunca la recibió le llega igual. Lo de las pasadas anteriores del mismo
  día con el mismo id no es una repetición: se vuelve a registrar como siempre (la base ignora la copia). Si no se
  pudo leer lo de hoy, todo lo ya recibido queda fuera del lote y lo que la persona cumple cuenta para su meta (se
  completa de menos, nunca de más). `resumen.lote_ya_recibidas` cuenta las repeticiones que el lote evitó: pares
  (persona, vacante) ya recibidos que se le habrían ofrecido (la cumple o es ampliable para ella) (P-12.15). Si la
  lectura de lo recibido falla o no termina, **en esa pasada no se registra nada** (lote estricto, P-12.15b, Oscar 28
  nov): ni el lote del día (que no se podría filtrar), ni reutilización, rescate o posts, ni «Por confirmar». La
  ejecución queda «parcial» con `resumen.historial_sin_leer: true` y un aviso sin datos de clientes (si una pasada
  anterior de hoy ya registró, se conservan su estado y sus cifras y solo se añade la marca); la pasada siguiente (cada
  hora, el Reloj o «Buscar ahora») lo vuelve a intentar.
- **Lecturas de historial acotadas (P-12.4, 1 dic):** toda lectura de tablas que crecen va por clave (keyset), nunca
  con OFFSET, y solo una página vacía marca el final (`leer_entregas`, `leer_lote`, `paginar`). La reutilización lee de
  los últimos días solo id, fecha y título, y trae la ficha completa (en tandas de 50) solo de las que alguien que va
  corto podría recibir (título de su cargo y aún no vista); una ficha que no llega es un error y no se reutiliza.
  `/api/cobertura` va en una copia de 60 s que cualquier escritura del panel deja vieja.
- **Completar a quien va corto:** hasta su **meta diaria** del día (§6, P-21.37). Hasta 5 vacantes siempre cabe; del
  mínimo a la meta, una vacante que hoy aún no usa nadie solo entra mientras lote + añadidas no pasen del límite técnico
  interno (600). Orden: lote → reutilización de vacantes de otros días que esa persona nunca recibió (solo con enlace
  vigente en 24 h, P-24.9: ver abajo) → rescate con toda
  la bodega (cargo, ubicación e idioma; 2 por empresa; enlace de 24 h) → ampliación como último recurso y **solo hasta 5**
  (`remota_cercana`, `empresa_4`; también al reutilizar y al rescatar: de 5 a la meta solo entra lo que cumple el
  perfil, decisión de Oscar 27 nov) → posts. La Comunidad se queda en el mínimo de 5; los posts completan hasta
  min(su meta, `cobertura.posts_hasta` = 10) y nunca más que su meta (P-20.2, Oscar 29 nov; P-21.37); el techo no
  frena los posts: ya están pagados, no se comprueban ni ocupan cupo (P-21.5, Oscar 30 nov: «todo post apto para quien
  va corto se le asigna»); el tope de «sin confirmar» cuenta los recibidos en las pasadas anteriores de hoy (v11, v27, v36, v49).
- **Reutilizar solo con enlace vigente (P-24.9, 24 dic):** como el rescate, la reutilización mira la comprobación más
  nueva que se conoce (la de la bodega de la corrida, la misma que sube al catálogo, o, si la vacante ya no está en
  ella, la de su ficha guardada) y solo da lo comprobado como vigente en las últimas 24 h. Lo vigente se reparte
  primero; lo no comprobado queda al final: si la persona sigue corta, se comprueban al momento (con los límites del
  rescate, aparte de los suyos: hasta 200 enlaces en 300 s en la búsqueda diaria y 30 en 60 s en la captura horaria)
  las que siguen en la bodega, su comprobación se sube al catálogo y entran solo las que quedan vigentes (si la subida
  falla, no entran). Una que ya no está en la bodega y no tiene comprobación vigente, o que la bodega ya no entregaría
  (`contrato.entregable`, como el rescate), no se reutiliza. Antes se reutilizaba sin mirar el
  enlace y una vacante que el panel no podía compartir ocupaba un lugar de la meta.
- **Una vacante, un solo cargo por lote (P-23.1, 3 dic):** en la selección del día lo ya elegido para un cargo no
  se elige para otro (ampliar, completar por empresa y Comunidad comparten lo tomado). Si aun así el lote trae un id
  repetido, se queda en el primer cargo (o en el ya guardado hoy) y se quita del otro antes de guardarlo; el resumen
  público de la entrega lo cuenta en `repetidas_entre_cargos` (solo la cifra), las cifras por cargo ya lo descuentan y
  queda un `registro.aviso`. Un id repetido nunca tumba la entrega de todos.
- **Las ampliadas van marcadas:** `remota_cercana` da a un perfil sin «remoto» (presencial o híbrido) las remotas que
  su primera fila (donde vive) aceptaría: abiertas a uno de sus países, mundiales o por su franja horaria; nunca una
  cerrada a otros países. El panel las marca «Ampliada: …» en la lista de Vacantes y en la ficha; el WhatsApp las
  incluye después de las demás vacantes formales (si caben en las 10), con su modalidad y sin la marca (v9, v27, v49).
- Lo asignado en pasadas anteriores del mismo día cuenta para la meta y el techo; si no se puede leer, se completa
  solo hasta min(meta, 5) (v49, P-21.37).
- La captura horaria de madrugada sin lote del día no completa a nadie: espera a la Bodega (P-24.9, §6).
- Las rescatadas no cuentan en el cupo ni van a `ofertas` (marca `rescatada`) (v36). El CSV del panel sí las incluye:
  su fila se arma en memoria al descargar, sin escribir en `ofertas` (P-24.5, §15).
- Turnos de búsqueda por persona: peso = meta, ×2 si va corta o es nueva, ×2 si su país no tiene fuentes propias, ×2
  si solo acepta español; una búsqueda compartida cuenta para todas; sus lugares principales y los de quien va corto
  van primero (v37, v40, v49). «Va corta» aquí = en la última búsqueda recibió menos que min(su meta, 10) (la Comunidad, menos que min(su meta, 5))
  (`ejecutor.perfiles_cortos`; antes, menos de 5): una persona con 6 de 10 tiene el mismo doble turno que una con 3
  (P-11.3b). Solo cambia el orden: las ampliadas siguen hasta 5; posts, Apify y refuerzo van bajo el umbral del rescate (min(meta, 10), P-20.5). Una búsqueda repetida pide solo lo nuevo desde la vez anterior, salvo que esa vez no
  dejara nada útil: entonces pide los 30 días; una combinación con 3 búsquedas seguidas sin nada útil pasa al final de
  los turnos de su persona hasta que vuelva a traer algo (`estado["rendimiento"]`) (v40). Los lugares salen de todas las filas del perfil y de las regiones de
  `datos/regiones_busqueda.yaml`; «remoto LATAM» solo para quien vive en LATAM (v40).
- La entrega diaria comprueba Supabase antes de recoger (reglas de integridad). Una elegida que después cerró es un
  aviso y no se comparte (v40).
- **Cómo termina la búsqueda diaria: tres estados** (`buscador/validacion.py`, paso «Comprobar meta y
  sincronización» de `bodega.yml`) (v52):
  - **COMPLETA:** todo bien → corrida en verde y ping de éxito a Healthchecks.
  - **CORTA:** meta del día incompleta, vacantes de la selección con el enlace sin comprobar (siguen sin compartirse
    hasta comprobarlas) o vacantes de la selección de hoy que ya no encajan en ningún perfil del cargo → corrida en
    verde con `::warning::` y resumen de qué faltó (en lo público solo totales y número de cargos); ping de éxito. El
    déficit **no** hace fallar la corrida.
  - **Las que ya no encajan no se comparten** (7.G, decisión de Oscar 27 nov): es un cambio de datos (la vacante, el
    cargo o el perfil editados después de elegirla), no una avería. El panel evalúa cada vacante de **hoy** con el
    perfil y el cargo de la versión vigente de la búsqueda del día, además de la copia guardada al asignarla; si ya no
    encaja, no va a la lista para compartir, ni al WhatsApp, ni a «Copiar», y el operador la ve como «Ya no encaja con
    el cargo» con el motivo. No se borra: la asignación y el lote se conservan. Una aprobada a mano en «Por confirmar»
    no se retira por el cargo; el cargo solo se vuelve a mirar si cambió lo que decide el título (nombre y términos);
    una ampliada sigue si el perfil editado ya la acepta sin ampliar; un perfil o cargo que salió de la configuración
    no se toca; los días anteriores no cambian. En el panel es el estado `no_encaja` de la vacante. El detalle privado
    (`seleccion_actual`, campo `motivo_no_encaja`: `vacante` o `configuracion`) dice cuántas cambiaron por la vacante y
    cuántas por editar el cargo o el perfil. Rige desde que una pasada o «Buscar ahora» toma la versión editada.
  - **«Ya no encaja» se decide con la regla del panel** (7.H, decisión de Oscar 28 nov): la Bodega
    (`bodega.afinidad_vigente`) y el panel usan la misma función, `panel.afinidad.encaja_asignada`: la vacante encaja si
    cumple el perfil (ampliada con su nivel, post con su tolerancia) y su título corresponde al cargo (`grado` con
    cercanos), **aunque otro cargo la reconozca mejor**. En modo panel la Bodega mira todos los perfiles del cargo
    (Comunidad incluida), porque el lote es por cargo y no por perfil; en el modo heredado sigue comparando con el
    cargo que mejor la reconoce. Se conservan: lo que salió del inventario no encaja, lo que entró por ampliación
    encaja (va marcado) y el motivo privado. Solo cambia la comprobación final y su aviso, no qué se elige ni qué se
    comparte.
  - **AVERÍA:** sincronización con Supabase o catálogo sin confirmar, reconciliación sin confirmar (incluido el 57014),
    selección no registrada, operaciones centrales pendientes o sin catálogo válido → corrida en rojo y aviso `/fail`.
    **Solo una avería hace fallar la corrida**; si hay avería y falta a la vez, manda la avería.
  - La segunda pasada (8:30, su respaldo de las 9:30 o la que pide el Reloj) completa la meta según
    `trabajo/metricas_entrega.json` (`arranque.falta_completar`, por cargo) y, si todos los cargos cumplieron, según las
    personas que siguen bajo su meta en el panel (P-21.16, §14), no según el color de la corrida; solo trabaja entre las
    8:30 y las 12:00 de Bogotá y si hoy terminaron menos de dos búsquedas (P-18.1); un día CORTO solo por enlaces sin
    comprobar (meta cumplida) solo la hace si alguna persona sigue bajo su meta. En el panel un día corto sigue como «parcial» y «Buscar ahora» ofrece completar (v52).
  - Las demás partes que fallan (búsqueda, publicación) siguen poniendo la corrida en rojo (v52).
- Repetir el día solo completa o reintenta el mismo lote; nunca añade otro lote (v2). Un lote ya elegido no se reescribe
  para ocultar cierres o déficit; el déficit se informa (v3, v4).
- No se borran archivos históricos ni snapshots para ocultar déficit (v5).

## 8. Enlaces y comprobación

- **Solo enlaces donde se postula de verdad:** el sistema de postulación de la empresa, su página de empleo o un portal
  donde se postula ahí mismo. Nunca sitios de pago. **Un agregador nunca se entrega** (lista en
  `datos/dominios.yaml` → `agregadores`): se busca el original o la vacante no se guarda. **Enlace principal =
  LinkedIn** si está ahí; el de la empresa va en `enlace_directo` (v3, v5).
- **Lista blanca de agregadores (Oscar, 30 nov; P-21.9; criterio del carril E-AGR, `carriles/AGREGADORES.md`).** Un
  agregador solo puede servir como fuente para **descubrir** el enlace original si está en esta lista. Entra solo si
  cumple todo: (1) solo descubre: se guarda y entrega el original que muestra, su dominio sigue en `agregadores`, y un
  aviso sin original se descarta (no se busca en otro lado); (2) el original es legible por máquina en su API o su
  ficha, es `original` o `portal` según `enlaces.tipo` y pasa la comprobación normal (`verificar_enlaces`); (3) sin
  registro ni pago para ver el original y postular (sin clave, o con una gratuita que vive en los secretos); (4) su
  robots.txt permite exactamente las rutas usadas y no hay desafío anti-bot (Cloudflare, Turnstile, WAF, cookie JS),
  con pausas; (5) idioma original: el aviso lo escribió el empleador en ese idioma (no traducido por el agregador);
  (6) aporte medido: ≥ 3 avisos nuevos al día en el idioma de algún perfil con fecha ≤ 30 días. País, modalidad y fecha
  salen del original, nunca del agregador.
  | Agregador | Estado | Cómo |
  |---|---|---|
  | Jobgether | ⛔ **apagado** (`jobgether_fichas: 0`, P-24.2, 24 dic): hoy no cumple (4) ni (6). Desde el 12 dic la ficha `/offer/<id>` responde 403 con desafío de Cloudflare (`cf-mitigated: challenge`), también desde fuera de GitHub (10 de 10 el 24 dic), y la API no trae el original; aun cuando abría (1–11 dic) dio 0–3 avisos al día. El código queda (`buscador/fuentes/jobgether.py`) | Se reactiva solo si su API trae el enlace original (o la ficha vuelve a abrir sin desafío): poner `jobgether_fichas` > 0 |
  | IxDF jobs | ⛔ aprobado por Oscar pero **no se lee**: su robots.txt prohíbe `/jobs/*/apply` (verificado el 30 nov), que es el único camino al original; la ficha no lo muestra | Se reactiva solo si robots.txt lo permite o la ficha muestra el original |
  Siguen fuera (no pasan el criterio por bloqueo, captcha, clave o registro): Jooble, Careerjet/Opcionempleo, Adzuna,
  Talent.com, Google Jobs, Vacantes Remotas, Himalayas (como fuente; sigue aportando nombres de empresas).
- **Vigencia:** para seleccionar vale una comprobación positiva de hace 24 h o menos; un cierre se recuerda 24 h y un
  bloqueo o fallo temporal 30 min antes de volver a comprobar; para compartir (lista, WhatsApp,
  CSV), comprobada en las últimas **24 h** (v9, v31); un post de LinkedIn, 96 h desde que se leyó (P-21.2, §posts).
- HTTP 200 no prueba que la ficha siga vigente; un 403/429, login, captcha o bloqueo **nunca** es cierre. Se rechazan
  404/410, agregadores, cobro por postular, cierres y expiración (v3, v39).
- La comprobación no inicia sesión, no usa cookies, ni Apify, ni envía formularios (v3, v39).
- **Cuenta como comprobado 24 h:** la ficha pública de LinkedIn leída en la búsqueda si trae título y descripción (v39);
  lo que la búsqueda de Indeed mostró hoy (v41); lo listado hoy por el portal de la propia empresa (Greenhouse, Lever,
  Ashby, Workable, SmartRecruiters, Recruitee, desde la P-17.9 Teamtailor y JazzHR, y desde la P-21.18 Breezy, HiringRoom y Gupy) (v42); lo visto hoy en la búsqueda de InfoJobs con descripción de 200+
  caracteres (v50); **la ficha de Computrabajo leída en la búsqueda o en la relectura (con la descripción de la oferta)
  y la de las fuentes con `JobPosting` (Elempleo, Tecnoempleo, Hireline, Magneto, Trabajando, Tecoloco), también en el
  refuerzo: abierta = «verificada» («ficha leída hoy»), cerrada = «rechazada» («vacante cerrada»), destino = la propia
  ficha (P-21.26)**. Solo si es de verdad esa oferta: sin redirección a otra página, descripción de 200+ caracteres,
  mismo título que el aviso (si se conocen los dos) y sin texto de cierre ni de cobro; lo dudoso no se anota y lo
  decide la comprobación normal. En «Buscar ahora» las páginas siguientes se leen seguidas (no al final), para que las
  vueltas repetidas no pidan dos veces la misma página. No cuentan así Get on Board ni Bumeran y portales hermanos (v42, v50).
- LinkedIn se comprueba con su ficha pública, de una en una, con pausa, en su propia fila; tras 3 bloqueos descansa la
  ronda. Los demás sitios van en paralelo. Primero lo de quien va corto (`cola_por_necesidad`) (v39, v41, v49, v50).
  En la selección del día, la relectura y la cola sin descripción, «va corto» es `cobertura.sirve_a_corta` /
  `por_necesidad`: bajo min(su meta, 10) en la última búsqueda; la Comunidad, bajo min(su meta, 5) (P-11.3b; antes 5 para todos).
  «Quien va corto» = quien tiene menos candidatas con el enlace ya comprobado; el tope de 2 por plaza de su meta cuenta
  las ya comprobadas, salta las rechazadas y las que solo valen por verse hoy (Indeed), y detrás va el resto de sus
  candidatas por abrir en la misma fase: así los demás sitios avanzan en paralelo mientras LinkedIn va de una en una
  (P-11.1, 28 nov). **Búsqueda en modo panel (P-11.1b, 28 nov):** la cola por persona lleva también, detrás de los
  topes, las vacantes de LinkedIn **sin descripción** que por cargo y lugar le servirían a alguien (primero las remotas
  de un país hispano de quien solo acepta español); ordenar la selección cuenta en el plazo (como en «Buscar ahora») y
  se hace una sola vez (también en «Buscar ahora»), y lo que sobra del plazo vuelve a la cola por persona. En el
  registro, `programadas` cuenta vacantes escogidas y `abiertas`, enlaces con respuesta. Modo heredado y capturas
  horarias, igual. **Lo ya recibido va al final (P-19.9, 29 nov):** en la cola por persona, una candidata que esa
  persona ya recibió no cuenta como suya (ni como comprobada, ni en su tope, ni en su resto) y se abre después de todo
  lo demás. «Ya recibida» se sabe con lo que la búsqueda ya tiene (lo entregado, huella → fecha), sin leer nada más:
  alguna de sus huellas se entregó y su cargo de mejor coincidencia (o uno de los empatados) es el de la persona. Para
  quien es de otro cargo sigue en su cola como antes (solo pudo llegarle por el cruce entre cargos, y eso no se sabe).
  Es una aproximación: quien entró al cargo (o cambió su perfil) después de una entrega, la Comunidad por encima de su
  meta y lo heredado de v1 también cuentan como «ya recibida»; para esa persona solo se abre más tarde, nunca se le
  quita ni se le niega (la selección sigue leyendo lo que de verdad recibió cada una).
  **Reserva para las de LinkedIn sin descripción (P-19.9):** dentro del tope, `verificacion_enlaces.reserva_sin_descripcion`
  (0,33: una de cada tres) de los turnos de LinkedIn es de las sin descripción, empezando por una de ellas; las que sobran siguen detrás
  de los topes, como antes. Mismo presupuesto de tiempo, misma pausa y ninguna petición nueva; los demás sitios no
  cambian de orden. Solo cambia el orden de lo que se abre: ninguna regla de selección ni de entrega. Cifras (suma de
  las llamadas de la corrida, así que una vacante puede contar en varias): `en_la_corrida.cola_por_persona`
  (`ya_recibidas`: vacantes que habrían estado en algún tope y salieron de todos por ya recibidas;
  `primero_candidatas`: de LinkedIn sin descripción con turno reservado; `primero_abiertas`: cuántas de ellas se
  abrieron).
- **La ficha de LinkedIn que abre la comprobación también da la descripción** (P-17.7, 28 nov): si la ficha queda
  comprobada (título del aviso, descripción, sin cierre) y la vacante no tenía descripción de 200+ caracteres, se le
  guarda la de la ficha (mismo lector que la búsqueda, tope de 30.000 caracteres) y se vuelven a leer sus etiquetas
  (idioma, inglés, años, salario, países, cargo) en ese momento: la selección de la misma corrida ya la ve y la bodega
  la guarda. Si con el texto ya no es de ningún cargo del mapa, no se toca. No cambia el veredicto ni el ritmo ni pide
  nada más; una vacante que gana texto (y se vuelve entregable) ya puede entrar en las colas de las rondas siguientes
  de esa misma comprobación. El resultado que guarda el panel no lleva el texto. Solo en la comprobación de la búsqueda
  (`preparar`), nunca en las copias del lote registrado. Cifras: `en_la_corrida.descripciones` (`ganadas`,
  `en_espanol`, `en_espanol_de_solo_espanol`).
- **«Postular» con la cuenta del mismo portal** (decisión de Oscar, 28 nov, P-11.1): si la ficha ya cumple (título,
  descripción, sin cierre) y su paso «Postular» lleva al inicio de sesión del **mismo** sitio (Get on Board pide su
  cuenta), la ficha comprueba la vacante y el login no se abre. Un login en otro sitio sigue sin comprobar.
- Presupuestos: 800 enlaces en 10 min por búsqueda diaria; en modo panel, 120 s por ronda de refuerzo (como mucho la
  mitad) quedan para lo que traiga cada ronda y cada llamada posterior usa hasta 120 s (P-11.1b: antes la primera
  llamada lo gastaba todo y el refuerzo no abría nada); rescate hasta 200 enlaces en 5 min (30 en 60 s en las
  horarias); en «Buscar ahora» para quien falta, 240 s con el tiempo de ordenar incluido y 60 s reservados al refuerzo
  (v36, v39, v48, v49). El rescate comprueba hasta 3 candidatas por plaza que falta; una ampliada solo si todavía
  puede entrar, y hasta 3 por plaza que queda bajo el mínimo de 5 (7.E, 27 nov).
- Un enlace rechazado no invalida otro comprobado de la misma oferta; nunca se borra del histórico. Las vistas de SQL
  004 son del modo heredado y conservan su criterio de 6 h (v3, v4).

## 9. Fuentes

Una fuente nueva entra solo si pasa una prueba en vivo: se lista, trae descripción, se postula ahí mismo y su aviso se
puede comprobar (v50). Presupuestos en `datos/config.yaml`.

| Fuente | Regla vigente | Origen |
|---|---|---|
| LinkedIn público | Sin sesión ni cookie de nadie. Busca con los lugares de cada perfil (países de fuera por su nombre en inglés). Busca hasta la mitad de su tiempo y lee fichas el resto; un tiempo restante de 0 la detiene. Lee primero las fichas de avisos cuyo título es de un cargo buscado; reparte fichas entre lugares; la relectura va por turnos entre personas, primero quien va corta. Antes que todo (en la búsqueda, entre los del cargo, y en la relectura) van las remotas abiertas a un país hispano (LATAM o España, con la regla de países de la entrega y sin alcance mundial) sin idioma de un cargo de quien solo acepta español; una de esas cuya ficha hoy no trajo descripción no vuelve a ir primero hasta mañana (`~relectura` en el estado de LinkedIn). La captura horaria reserva `incremental.linkedin_parte_relectura` (0,35) de su tiempo para la relectura (las fichas de lo buscado se detienen antes; las páginas de búsqueda conservan su mitad); antes le quedaban 0 s. Ritmo de la Bodega y el refuerzo: prueba con vuelta atrás (`linkedin_ritmo`, P-20.6, ver abajo) | v24, v32, v36, v37, v50 |
| Indeed (JobSpy) | 62 países, solo los de los perfiles. Repasa cada noche los 30 días con varios nombres por combinación (`indeed_repaso`, solo en la búsqueda completa). **P-21.25:** toda búsqueda remota («MX:REMOTO» con los nombres del cargo, «MX:ES:REMOTO» con los en español) prueba todos sus nombres con la ventana completa, de noche y en la pasada enfocada (antes uno por día; la captura horaria sigue con uno); los nombres extra van detrás en el orden de turnos. En la pasada enfocada, si alguien del cargo solo acepta español y acepta remoto en ese país, además los nombres en español sin filtro remoto con «home office» o «desde casa» («MX:ES:CASA»). Mismo presupuesto, tope de tiempo y pausas. No se comprueba directo: vale «visto hoy» o que su `enlace_directo` de la empresa esté comprobado. JobSpy no se copia al repo ni se usa su clave fuera de JobSpy | v36, v40, v41, v50, P-21.25 |
| Portales de empresas (`ats.py`) | Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Recruitee y (P-17.9) Teamtailor (RSS; `remoteStatus` «fully» = remoto, «hybrid» = híbrido, «none/onsite» = presencial, otro valor no se afirma) y JazzHR (feed `app.jazz.co/feeds/export/jobs/{slug}`, solo avisos «Open»; la fecha sale del id del aviso, que la lleva). La lista crece con las empresas que traen las demás fuentes, Open Seat, RemotosLatam y WeRemoto, más 43 semillas hispanas (España y LATAM) de esos dos sistemas y (P-21.22) 15 portales de HiringRoom de empresas argentinas sacados de la lista `natayadev/portales-empleo`. **Personio no se lee:** el robots.txt de `jobs.personio.com` lo prohíbe y leer lo mismo por `.jobs.personio.de` sería saltarse esa regla. Los tableros de esos dos se leen primero (conservando el turno de la captura horaria) y, juntos, con tope de 240 s y nunca más del 15 % del límite de la fuente (`ats.TOPE_SEGUNDOS_XML`, `ats.PARTE_XML`; 18 s en la captura horaria); el que queda sin leer no da nada por cerrado. Teamtailor pide la página siguiente si una trae 100 o más, para no tomar como completo un listado recortado. Un aviso que desaparece de un portal leído completo cuenta como cerrado. **P-21.18:** Breezy (JSON público `{slug}.breezy.hr/json`; la descripción y la fecha, del `JobPosting` de la ficha), HiringRoom y Gupy (sin API: la página pública del portal de cada empresa; sus subdominios no tienen robots.txt que lo prohíba y el de cada portal de Gupy solo cierra `/candidates` y `/companies`). HiringRoom: portal nuevo (`/portal`, lista completa en JSON-LD con descripción, fecha y vencimiento) o clásico (`/jobs`: tarjetas de 20, páginas siguientes con el mismo POST de su web hasta 15 páginas; la fecha «Hace N días» se convierte como en Computrabajo y queda marcada «relativa del portal»; la descripción, de la ficha). Gupy: la lista entera del `__NEXT_DATA__` de la portada, sin «Banco de talentos», con el país pasado de portugués a español; la descripción y la fecha, del `__NEXT_DATA__` de la ficha; nunca sigue una redirección (un aviso que ya no existe manda a `/candidates`). Los tableros HiringRoom y Gupy van después de los XML y antes del resto, con tope propio de 300 s y nunca más del 15 % del límite de la fuente (`ats.TOPE_SEGUNDOS_HTML`, `ats.PARTE_HTML`); una lectura parcial (tope de páginas o de tiempo) no da nada por cerrado. La salud de la fuente trae `por_sistema` (tableros, leídos, fallidos, omitidos, avisos de cada sistema); desde P-21.33 la copia pública lo publica solo con los sistemas de `ats.SISTEMAS` y cifras (un sistema desconocido se omite), para el Vigía. La comprobación de enlaces nunca pide una ruta que el robots.txt del sistema prohíbe (Gupy `/candidates` y `/companies`, Pandapé `/Apply/`): si el paso de postular de una ficha ya aprobada cae ahí, la ficha basta («el paso de postular no se abre (robots.txt)»); si el aviso redirige ahí, queda pendiente | v2, v42, v44, P-17.9, P-21.18 |
| Open Seat, RemotosLatam, WeRemoto | Solo para descubrir empresas; nunca se toman sus avisos | v44 |
| Computrabajo | 18 países de LATAM; fecha de `datePosted`, nunca la de actualización; lee solo fichas de cargos buscados y relee las guardadas sin descripción; turno propio en español. Si alguien del cargo acepta remoto en ese país, también turno remoto (`/trabajo-de-<cargo>-en-remoto`, «CO:REMOTO» y «CO:ES:REMOTO») que rota con los demás sin subir el presupuesto; toda combinación cargo × país × modalidad que le sirve a alguien y lleva 3 días sin buscarse pasa al frente de la noche (las más viejas antes, quien va corto cuenta 3 días más), y un bloqueo o caída sin leer nada no cuenta como búsqueda hecha; la modalidad sale de la tarjeta (remoto completo = icono `i_home`), nunca de la ruta pedida, y el país es el del sitio. **Barrido remoto del día (P-21.21):** antes de las búsquedas por cargo, en cada país donde alguien acepta remoto se lee `/empleos-en-remoto?pubdate=1` (remotas de las últimas 24 h; robots.txt solo prohíbe `pubdate=` dentro de `/ofertas-de-trabajo/*`) y se guardan solo los avisos de un cargo buscado; gasta del mismo tope de páginas, como mucho un tercio. **Cobertura profunda (P-21.26):** de noche visita TODAS las combinaciones (presupuesto `min(400, cargos × 45)` páginas; fichas 600): en anchura, primero la página 1 del primer nombre de todas, luego la del segundo, y después las páginas siguientes (hasta 5) de las búsquedas que llenaron su página, por rondas y adelantando a quien va grave; 2 nombres nuevos por visita cada día (3 si quien la necesita va grave). Un nombre ya buscado en esa combinación pide solo lo publicado desde entonces (`?pubdate=1/3/7/15` en `/trabajo-de-…`, permitido por robots.txt; la primera vez o con 16+ días, sin filtro). La salud trae `combinaciones_visitadas`, `sin_visitar`, `edad_max_sin_visitar`, `paginas_extra` y `con_pubdate`. «Buscar ahora» conserva 90 páginas | v44, v49, P-17.1, P-19.3, P-21.21, P-21.26 |
| Elempleo (CO) | `ItemList` + `JobPosting`; cierre por `validThrough`; busca con nombres en español y generales. **P-21.26:** 3 nombres nuevos por visita cada día (4 si quien la necesita va grave) y hasta 3 páginas (`/trabajo-<cargo>/2`, la paginación de la propia página; la búsqueda viene por fecha), en anchura como Computrabajo; presupuesto de noche `min(90, cargos × 10)` páginas, fichas 200 | v27, v50, P-21.26 |
| Get on Board | Política remota leída (§2); consulta en español por cargo; catálogo completo por categorías (`getonbrd_paginas`, 30 peticiones por noche) | v18, v44, P-17.2 |
| Hireline (MX, CO) y Magneto (CO) | Sitemap + `JobPosting`; nunca su búsqueda con parámetros ni su API (robots.txt) | v44 |
| Trabajando.com (CL) y Tecoloco (SV, GT, HN, NI, CR, DO) | Portales donde se postula, mismo camino que Hireline (`sitemaps_empleo.py`): sitemap de ofertas (Trabajando `sitemap-ofertas.xml`; Tecoloco `empleos.xml` de cada país) + `JobPosting` de la ficha (`/trabajo/…`, `/<id>/….aspx`); nunca su búsqueda ni su API. robots.txt lo permite (30 nov). Tecoloco no fecha su sitemap: se recorre del aviso más nuevo al más viejo por su número, y la fecha y el cierre salen de la ficha; está detrás de Cloudflare: un 403 o desafío se respeta (4 seguidos cortan esa noche), nunca se salta, y la comprobación lo deja pendiente. Los países de un mismo sitio se intercalan para repartir las fichas (`trabajando_fichas`, `tecoloco_fichas`: 80 por noche). `trabajando.com` lleva a `trabajando.cl` (no tiene sitios de otros países que funcionen). Medido el 30 nov: ~450 avisos nuevos al día en Trabajando y ~220 en Tecoloco, todos en español, casi ninguno remoto | P-21.22 |
| Torre (torre.ai) | Portal donde se postula (`directApply`), de cualquier país y con muchas remotas abiertas a varios países. Sitemaps de avisos `sitemap-es-N` (primero) y `sitemap-en-N` cambiados en 30 días + `JobPosting` de la ficha `/post/...`; nunca `/api/` ni su búsqueda con parámetros (robots.txt). Solo fichas que la bodega aún no tiene (`torre_fichas`, 60 por noche); manda `datePosted` (Torre renueva avisos viejos); el salario de relleno (mínimo 1 o máximo 0) no se toma; comprobación normal de la ficha. Sus términos prohíben el scraping: se lee por decisión de Oscar (28 nov: basta con robots.txt) | P-17.4 |
| Bumeran, ZonaJobs, Laborum, Multitrabajos, Konzerta | AR (Bumeran y ZonaJobs), MX, PE, VE, CL, EC, PA. En AR cada turno se pide en los dos portales (gasta el doble del presupuesto común; el orden lo decide el portal principal); cada portal lleva aparte su descanso, sus nombres ya buscados hoy y sus truncadas. API pública del portal; comprobación con su ficha (activo y mismo título); verse en la búsqueda **no** comprueba; un portal en descanso recibe una oportunidad más al final. Si alguien del cargo acepta remoto en ese país, también turno remoto («AR:REMOTO», «AR:ES:REMOTO») con el filtro «Remoto» de la propia API (`modalidad_trabajo`); el turno remoto solo se pide si la búsqueda general de ese cargo y país llenó la página (≥ 100 avisos) en la última corrida o en esta; si no, la general ya trae las remotas. No sube el presupuesto y la modalidad la sigue diciendo el aviso. **P-21.21:** antes de los turnos, en cada portal donde alguien acepta remoto, barrido remoto sin palabra clave (`query` vacía + filtro «Remoto», hasta 2 páginas por portal y como mucho un cuarto del presupuesto) que guarda solo los avisos de un cargo buscado; si leyó todo el inventario remoto, los turnos remotos por cargo de ese portal no se piden. Una búsqueda que llena la página (100) lee las siguientes (hasta 3 páginas) mientras lo más viejo siga dentro de los días pedidos; todo cuenta en el presupuesto. **P-21.26:** 6 nombres por turno (12 en español; uno más si quien la necesita va grave), nombres nuevos cada día (con 12, todos en 2 días); presupuesto de noche `min(480, cargos × 48)` | v50, v51, P-17.8, P-21.21, P-21.26 |
| InfoJobs (ES) | Nunca se abre la ficha (captcha). 5 búsquedas por corrida y 15 páginas al día; se detiene al primer captcha. Con `INFOJOBS_CLIENT_ID`/`INFOJOBS_CLIENT_SECRET` usa la API oficial (solo en `bodega.yml` y `profunda.yml`): una ficha de hoy «activo» con descripción comprueba, «archivado» o «borrado» cierra, lo demás —también un 404— no decide; la captura horaria y el panel no reciben las claves y vale la comprobación de la última búsqueda (24 h) | v50 |
| Tecnoempleo (ES) | Portal (no agregador) por decisión de Oscar; ficha con `JobPosting`; comprobación normal | v50 |
| Jobgether (lista blanca, §8) | **Apagado desde el 24 dic (P-24.2, `jobgether_fichas: 0`; ver §8).** Agregador: solo descubre. API pública `/astroapi/ai/jobs.json` (permitida por robots.txt; nunca `/api/v1/jobs?…`) con palabras en español (`jobgether.consultas`, por fecha, `paginas` de 25) y la ficha `/offer/<id>` (sin parámetros) solo para su `applyUrl`. Se descartan: avisos de más de 30 días, títulos sin cargo del mapa, variantes repetidas (título + empresa normalizados), más de `tope_empresa` (3) por empresa, postulación dentro de Jobgether, original agregador o desconocido, original caído o que lleva a login, cerrado o viejo. Título, empresa, país, modalidad, fecha y descripción salen del `JobPosting` del original; sin él, título y empresa del aviso y el texto del empleador que copia la ficha, con país, modalidad y fecha vacíos. `jobgether_fichas` (80) por noche, `minutos` (20) como máximo; una oferta ya abierta no se reabre en 45 días (estado `jobgether`). Comprobación normal del original | P-21.9 |
| Tableros remotos | Remotive y Working Nomads con el enlace original; Himalayas, We Work Remotely, RemoteOK y Jobicy solo aportan empresas | reglas de integridad |
| Apify | Ver §10: solo posts para quien va corto | v11, v28, P-16.2 |
| Descartadas | OCC (bloquea); Brave y avisos por correo retirados el 16 nov; IxDF (robots.txt prohíbe el camino al original, §8) | v27, v50, P-21.9 |

- **Cobertura profunda sin alargar la Bodega (P-21.26, auditoría E-COB y Oscar, 30 nov: «todo lo que traiga
  vacantes, de una vez»).** Las fuentes corren en paralelo y la Bodega la marcan LinkedIn y los portales de empresas
  (50 min); las demás terminaban en < 7 min por presupuestos heredados. Presupuestos de noche (`panel/ejecutor.py`,
  pisan a `config.yaml`): Indeed `min(1.000, cargos × 120)` búsquedas (mismo tope de 10 min del repaso), Computrabajo
  `min(400, cargos × 45)` páginas, Elempleo `min(90, cargos × 10)`, Bumeran y hermanos `min(480, cargos × 48)`; «Buscar
  ahora» conserva los de antes (72, 90, 30, 240). Pausas, cortes por 403/429 y minutos por fuente no cambian.
  - **LinkedIn en anchura:** primero la página 1 de TODAS las combinaciones; después las páginas 2 y 3 de las que se
    llenaron, por rondas y adelantando a quien va grave. Mismas peticiones y mismo tiempo (`paginas_extra` en la salud).
  - **Refuerzo:** además de LinkedIn, Indeed (6 → 60 búsquedas) y Get on Board, cada ronda busca en Computrabajo (30
    páginas, 2 por búsqueda, 40 fichas), Bumeran y hermanos (30) y Elempleo (10, 1 página, 20 fichas), sin barridos y
    con nombres que esa ronda aún no buscó (`refuerzo` en `datos/config.yaml`; 0 apaga una fuente). Todas en paralelo,
    dentro de los ~3 min que ya usa LinkedIn.
  - **Salud de la Bodega completa:** `datos/salud_bodega.json` lo pisa cualquier pasada no horaria (la segunda del
    Reloj, «Buscar ahora» enfocado). La búsqueda de todos (no enfocada, ni horaria, ni de prueba, ni de un cargo) se
    guarda además en `datos/salud_bodega_completa.json` (lo público, solo cifras como `salud_bodega.json`; lo completo,
    en `estado_trabajo`) y en el historial privado `trabajo/salud_bodegas.json` (una por fecha, últimos 10 días; nunca
    en la rama pública).

- **Excepción documentada: LinkedIn público (Oscar, 29 nov 2026, D-19 a).** La regla de las fuentes nuevas es leerlas
  respetando `robots.txt`. El `robots.txt` de LinkedIn prohíbe todo (`Disallow: /`, incluido `/jobs-guest/`, lo que usa
  esta fuente), y aun así se sigue usando porque trae cerca del 80 % de lo que se entrega hoy y no hay reemplazo
  gratis (FUENTES.md §1.1: unas 21 de las ~29 remotas en español al día). **Es un riesgo conocido, no una autorización
  de LinkedIn:** puede bloquearnos o cambiar su página sin aviso. Lo que se mantiene: sin sesión ni cookie de nadie
  (§18), sin `sortBy` y con las mismas consultas.
  **Ritmo: PRUEBA con vuelta atrás (Oscar, 30 nov; reemplaza el «mismo ritmo» de la D-19 del 29 nov; P-20.6).** La
  fuente LinkedIn de la Bodega y del refuerzo usa el ritmo de la captura horaria (`datos/config.yaml` →
  `linkedin_ritmo`): pausas de 0,5–1 s y, ante un 429, espera `espera_429` (5–10 s) en vez de 45–75 s; tras 4 429
  seguidos descansa `descanso` (150 s) una sola vez por fase (búsqueda, fichas, relectura) y, si vuelve a pasar, corta
  como antes. **Vuelta atrás sola:** si en una corrida hay un bloqueo duro (999, captcha, redirección a login o
  authwall) o los 429 llegan al 60 % de las peticiones (`devolver_si_429`, contadas desde `devolver_desde` = 60 desde el 24 dic, P-24.4; antes 20, cuando 12–21 frenos en las primeras
  20–35 peticiones devolvían el ritmo 6 de 18 días y ese día traía ~250 avisos en vez de ~1.000), la
  fuente vuelve al ritmo de antes el resto de esa corrida (también en el refuerzo), anota `ritmo_devuelto: true` y
  `ritmo_motivo` y deja `[aviso] linkedin:ritmo` en el registro. **Aviso del Vigía (P-24.2, 24 dic; reemplaza
  «avisa cada vez que se devuelve»):** una devolución suelta NO es aviso. El Vigía solo avisa por LinkedIn
  (`linkedin_ritmo`, no urgente) si la última búsqueda completa tuvo un bloqueo duro (`bloqueos_duros` > 0), o
  (`linkedin_bajo`) si LinkedIn trajo menos de `vigia_linkedin.minimo` avisos (400, ~el ritmo viejo) en
  `vigia_linkedin.dias` (3) búsquedas completas seguidas (cuenta en la memoria de fuentes, `linkedin_bajos`); guía en
  [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#linkedin-ritmo). **Regla de vuelta atrás (Oscar, 24 dic, P-24.4):** se vuelve a `devolver_desde: 20` si aparece un bloqueo duro, o si en la
  semana siguiente algún día LinkedIn trae menos avisos que un día frenado de antes (~250) sin haberse devuelto, o si
  baja `por_idioma.es` dos días seguidos. Un bloqueo duro sigue devolviendo el ritmo al momento. **Vuelta atrás a mano, sin código:** `linkedin_ritmo.activo:
  false` deja todo exactamente como antes del 30 nov (pausas de `presupuestos.pausa_linkedin`, 45–75 s tras un 429,
  corte a los 4 seguidos). Se mide en las estadísticas de LinkedIn (también en la captura horaria): `peticiones`,
  `bloqueos_429`, `bloqueos_duros`, `descansos` y `segundos_busqueda`/`segundos_fichas`/`segundos_relectura`. Criterio
  tras la primera Bodega: `busquedas` ≥ 150, `bloqueos_429`/`peticiones` < 50 %, 0 bloqueos duros y `ritmo_devuelto`
  falso; si no, `activo: false`. La captura horaria no cambia (ya tenía ese ritmo).
  Si LinkedIn deja de traer vacantes, la guía es [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#linkedin-sin-vacantes); el respaldo
  automático con Apify es una tarea aparte, después del traspaso. Esta excepción es solo para LinkedIn: las demás
  fuentes siguen respetando su `robots.txt` (Personio y OCC siguen fuera).
- Cualquier país del mundo se busca, como mínimo, con LinkedIn, portales de empresas y remotas de Get on Board (v44).
- Quien acepta español (solo o con inglés) recibe búsquedas con nombres en español; el peso doble es solo para quien
  solo acepta español (v50).
- Cada fuente anota el motivo de su fallo (`http.motivo_del_fallo`), sin direcciones ni claves; un bloqueo a las
  direcciones de GitHub se respeta (v51). Workable con 429 no se insiste en la misma corrida.
- Hallazgos en vivo que siguen valiendo: LinkedIn acepta consultas con OR y su página pública no muestra el enlace
  externo (sale de juntar con el portal de la empresa); Indeed bloquea la web (403) pero JobSpy funciona (estado).
- Las familias de los cargos que se entregan se buscan primero cada noche y sus avisos reciben antes la descripción
  (cobertura).

## 10. Posts y Apify

- **Apify = posts para quien va corto (P-16.2, idea de Oscar del 28 nov).** Todo el crédito va a posts de LinkedIn
  (actor `harvestapi/linkedin-post-search`, pago por post, sin cookies ni sesión): el mercado oculto que la búsqueda
  gratis no ve. El rescate de fichas formales (`curious_coder/linkedin-jobs-scraper`, build fijado) queda **apagado**
  (`apify.rescate_busquedas: 0`; se puede volver a encender): traía las mismas fichas que LinkedIn gratis (el 28 nov,
  147 de 154 ya recibidas y el 84 % no pasaba el lugar). El feed general sin perfil sigue apagado
  (`publicaciones_por_dia=0`). Reservas durables antes de cada ejecución (Supabase, SQL 023). Cifras de
  `datos/config.yaml`: `tope_mensual_usd` = el crédito del plan (**5**, PLAN GRATIS: decisión de Oscar del 1 dic, P-21.38, no se compra
  Starter; con Starter sería 19), nunca se reserva más en el mes, aunque haya reintentos; `ritmo_diario_usd` = lo que se
  puede reservar por día (**0,16** = 5/31: alcanza un mes de 31 días aunque el ciclo de Apify no empiece el día 1; con
  Starter, 0,61) y, además (P-21.38, `apify.Control.repartir`), **nunca más que lo que queda del mes repartido entre
  sus días restantes** (hoy incluido; solo cuentan los días anteriores, así es igual en todas las pasadas del día): si
  la semilla o la recuperación gastan de más un día, los siguientes bajan solos y el mes no se agota; `posts_rescate` =
  tope de posts por corrida (300): se piden los que caben en lo reservado del día (≈ USD 0,002 por post + 0,01 por
  corrida: 75 al día con la cuenta gratis, **300** con Starter), sin tocar la cifra al cambiar de plan;
  `posts_consultas` = consultas por cargo por corrida (12; cada una trae hasta posts ÷ consultas). Solo para perfiles bajo el
  umbral del rescate pagado (min(meta, `cobertura.rescate_bajo`), nunca menos de 5; **10** desde el 30 nov, P-20.5): **primero quien hoy va
  en 0**, después quien vive (o acepta oficina) en un país sin fuente local (la regla de la 8.1; Indeed cuenta como
  local), después el de más déficit. Una clave rechazada detiene la fuente y avisa. **Si Apify dice que el plan no
  tiene crédito** (HTTP 402 o sus tipos de error de uso agotado; no `limit-reached`, que es genérico) es un **aviso, no
  una avería**: el mes queda bloqueado con el tope que había y la fuente no vuelve a reservar hasta el mes siguiente,
  salvo que se suba el tope (se compró un plan mayor). El ciclo de crédito de Apify va por fecha de facturación, no por
  mes calendario. Otro aviso cuando lo reservado del mes pasa del **80 %** del tope.
- **Consultas de posts (P-16.2, P-19.6):** cada persona que va corta aporta las suyas y se toman por turnos, una de
  cada una por vuelta: palabras de contratación **en el idioma del perfil** (español: vacante, buscamos, busca,
  oportunidad, contratando; inglés: hiring, «we are hiring», «join our team») + un nombre del cargo entre comillas (de
  dos palabras o más si los hay; sin cercanos; en español se alternan los títulos en español y los generales, y los que
  llevan tilde o «ñ» van al final; cada día rota uno, y entran los términos ampliados de la 14.2 cuando existan). En
  inglés, si acepta remoto, una forma de decirlo («remote», «work from home») que rota por día y por consulta sin sumar
  consultas (quien acepta oficina, también sin modalidad). **En español la consulta no lleva la modalidad** (P-19.6):
  se lee después en el texto del post. Medido en vivo el 29 nov (diseño UX/producto, 12 corridas): con «remoto» la
  misma consulta trajo 6 posts en 7 días y sin él 10 en 2 días; los títulos con «ñ» entre comillas, 0 en 7 días; la
  forma anterior trajo 0 posts en 24 h; la nueva encontró 4 de los 6 posts de ejemplo de Oscar de esos 7 días.
  **Nunca un país ni una ciudad de una persona:** remoto = de todo el mundo con los demás requisitos (decisión de
  Oscar, 28 nov), y así la consulta por cargo no lleva datos de nadie (solo cargo, idioma y modalidad). Solo posts de las últimas 24 h (cada noche,
  posts nuevos): el actor cobra cada post que devuelve, también los ya vistos, así que una ventana de 3 a 7 días
  pagaría los mismos posts varias veces sin sumar posts nuevos al día.
- **Consultas por región APAGADAS (Oscar, 1 dic):** `posts_region_posts` = 0. Con el plan gratis (0,16 al
  día) se comían casi todo el día y las de cargo no corrían; el 1 dic trajeron 105 posts y **0** útiles, contra 29 y 7
  de las de cargo. Orden del día: **reclutadores primero** (P-21.4), después las consultas **por cargo** con todo lo
  que quede. Las consultas siguen escritas en `apify.posts_region`; para volver a encenderlas, `posts_region_posts`
  = 70. Lo de abajo describe cómo funcionan si se encienden.
- **Consultas por región (P-20.2, decisión de Oscar del 29 nov):** la consulta de posts **sí puede llevar una región**
  («LATAM», «España»…) si eso trae más posts que sirven; nunca un país ni una ciudad de una persona, ni datos de nadie.
  Medido el 29 nov: «(busca OR buscamos OR vacante OR oportunidad) "100% remoto" latam» dio 32 entregables de 98 posts
  en 7 días; sin «latam», 5 de 50. Son pocas consultas **iguales para todos**, en `apify.posts_region`
  (`[{idioma, region, consulta}]`; `region` = una clave de `datos/regiones_busqueda.yaml` o un código ISO como `ES`),
  y cada corrida las pide **antes** de las de cargo, solo las de una región donde vive alguien que va corto (bajo el
  umbral del rescate), acepta remoto y habla ese idioma. Hoy, LATAM: 4 en español («"100% remoto" latam», «"100%
  remota" latam», «remoto latam», «remota latam USD», con las palabras de contratación) y 2 en inglés («remote LATAM»,
  «remote "Latin America"»; la medida con «open to Colombia Mexico» no se usa porque nombra países). **Presupuesto:**
  corren en su propia corrida con su parte fija del ritmo del día (`posts_region_posts` = 70 posts, `maxPosts`
  `posts_region_por_consulta` = 20 cada una, alternando idiomas); las de cargo van después con lo que queda, por
  turnos como siempre. En las dos corridas solo van las consultas que lo libre del día paga con al menos
  `posts_minimo_por_consulta` (5) posts cada una (si no cabe ninguna, no corren ni reservan: una segunda pasada del día
  no gasta en migajas). Si una de las dos corridas falla, lo que trajo la otra se conserva y el fallo queda como aviso. Con la cuenta gratis (0,16 al día) las de región usan casi todo el día (0,156)
  y las de cargo no corren; con Starter (0,61) el mismo código deja ≈ 0,45 para las de cargo. Con consultas por región,
  las familias del filtro son las de **todos** los que van cortos para los posts (bajo min(meta, 10), aunque ya pasen
  de 5): cada post se asigna después con la regla normal del panel (cargo, lugar, idioma, contacto); quién hace gastar
  sigue siendo el umbral del rescate. Un mismo post traído por las dos corridas cuenta una vez. La medición 8.2 suma,
  por corrida, por día y en el mes, `posts_por_tipo` (`region` / `cargo`: consultas, posts traídos, fichas formales y
  posts aptos), solo cifras.
- **Filtro de posts en español (P-19.6):** anuncian una contratación también «X busca un…», «X está buscando», «me
  encuentro en búsqueda de un…», «nueva vacante» y «oportunidad remota»; no ofrece un empleo quien busca empleo,
  trabajo, una oportunidad o un rol (en primera o tercera persona: «estoy en búsqueda activa de una nueva
  oportunidad», «Ana busca trabajo», «busco un nuevo rol»), quien busca proveedores o agencias, quien ofrece sus
  servicios («¿tu empresa busca un…?») ni un consejo («¿qué busca un reclutador…?»). Si quien publica es una persona sin «at/en
  <Empresa>» en su titular, la empresa puede salir del propio texto («Acme está buscando…», «En Acme seguimos…»,
  «Nueva vacante en Acme», «unirse al equipo de Acme»), solo un nombre con mayúscula justo junto a esas frases. Un post
  con 4 o más líneas de lista que son cargos es una lista de vacantes de terceros (también si es de la propia empresa
  sin enlaces; las líneas de tareas, que empiezan con un verbo, no cuentan). Una sigla sola («UX/UI», «UI UX») no
  nombra el cargo de un post: hace falta una palabra de 3 letras o más («UX/UI Designer»; «SAP MM» sí vale). Las letras «negritas» de Unicode se leen
  como letras normales.
- **Filtros medidos sobre 448 posts (P-20.1, 29 nov):** (1) la ubicación del post lleva **todos** los países que
  nombra (antes solo 3: «Open to: Argentina, …, México» dejaba fuera a México). (2) «remoto Latam», «en Latam, 100%
  remoto», «todo/para Latam», «LatAm – Remoto» = la región LATAM (`datos/paises.yaml`) si no nombra un país; sin la
  palabra remoto **no se supone remoto ni presencial** (modalidad vacía); «empresa líder en Latam» no cuenta. (3) La
  oferta que el post trae adjunta (`job.linkedinUrl` o `repost.job.linkedinUrl`) se lee primero en `resolver_oferta`,
  con la misma lectura y comprobación que un enlace del texto, y basta como forma de postular; «Solicita hoy el
  empleo» / «Apply now» también. (4) India o EE. UU. dichos sin el país dan ese país: ₹, INR, LPA, «Pan India», una
  ciudad grande de India → India; «GC/USC», «W2», «H1B», «US remote» → EE. UU. Los modismos («freshers», «immediate
  joiners», «notice period», «CTC») solo impiden el «remoto sin región». «<Empresa> is hiring! Explore
  opportunities…» sin un cargo concreto antes es una lista de vacantes. (5) El cargo del post es el que se anuncia: en
  la primera línea o tras «busca/buscamos/hiring/vacante/cargo…» en la misma línea (gana el que aparece primero); si
  el cargo del mapa solo sale más abajo («trabajarás con el Product Manager»), no cuenta.
- **Más posts válidos sin más gasto (P-21.3, 30 nov, medido con 787 posts reales):** (1) el cargo del mapa se
  reconoce también en plural, en femenino y con la marca de género («QA Engineers», «Diseñadora», «Diseñador/a UX/UI»,
  «Diseñador(a)», «Gráfico/a», «Ingenieros/as»), y en la línea que sigue a la que anuncia puede ir tras un nivel
  («Oportunidad laboral» / «Senior UX/UI Designer»). (2) Con una empresa que contrata dicho fuera de un hashtag
  («buscamos», «estamos buscando», «estamos contratando», «is/we're/now hiring», «nueva vacante», «vacante
  abierta»; no «oportunidad laboral», «new role» ni «está buscando», que también dice quien busca empleo), lo que
  viene **después** y es de paso no la descarta: un curso, taller o mentoría como beneficio, un hashtag (#opentowork)
  o «si te encuentras en búsqueda de empleo, postula». Siguen fuera quien busca empleo en primera persona, el curso o
  evento que abre el post y el que invita a inscribirse (inscríbete, regístrate, cupos, gratis, únete a nuestro…).
  (3) La empresa también sale de «En <Empresa> te estamos buscando» y de «team at <Empresa>!» (nunca una ciudad, un
  área ni un mes). Sin IA, sin consultas ni gasto nuevos.
- **Falsos lugares y oficio + región (P-21.8, 30 nov, medido con 879 posts reales):** (1) en el **texto de un post**, las regiones de la tabla
  mundial que también son palabras comunes o nombres («como», «marcas», «latina», «montana» de «montaña», «palermo»,
  «reading», «kent», «georgia», «mayo», «laguna», «guarda», «sale», «victoria»…; `paises.AMBIGUOS_TEXTO_LIBRE`) no
  cuentan como lugar (si el post nombra el país, «Como, Italia», cuenta el país). En una ubicación y en las frases de
  residencia de una ficha («must be based in Montana») siguen contando: las fichas no cambian. «Como» → Italia salía en
  1 de cada 4 posts sin país de LATAM. (2) En un post, la región LATAM («remoto Latam», «en Latam»; no negada: «no
  candidatos from LATAM») se mira **antes** que los países de fuera. (3) En un post con dos vacantes o más, cada una con su lugar (cabecera corta
  con un oficio por vacante), el lugar es el del bloque del cargo; ante la duda, el post entero. (4) El voseo («Mandá
  tu CV», «Escribime») cuenta como pedir postular. (5) «Líder de UX/UI» y «UX & Product Designer» son similares de
  Diseño de producto en el mapa. (6) **Consultas de cargo:** en español, quien vive en LATAM y acepta remoto busca sus
  dos términos fijos como `(vacante OR buscamos OR busca OR oportunidad) "<término>" (latam OR remoto OR remota)` (P-21.14; antes solo `latam`) en lugar de sin modalidad
  (el que rota sigue sin modalidad; si acepta además oficina, solo el primero lleva «latam»): reemplaza, no suma; mismo ritmo (0,61) y
  los reclutadores siguen primero (P-21.4). La consulta lleva solo el término del cargo y la región, nunca su país.
  (7) El registro de reclutadores acepta la página de una empresa como la trae el actor (`/company/<id>/posts`).
- **Patrones de los posts de Oscar (P-21.14, 30 nov, medido con 664 posts reales):** (1) la consulta de oficio +
  región acepta también «remoto/remota»: `"<término>" (latam OR remoto OR remota)`; de 80 aptos de cargo, 70 no
  escriben «latam» (listan países o solo dicen «remoto»). Mismo número de consultas y gasto. En español, las consultas
  de cargo dicen además «buscando»; ninguna consulta de posts pasa de 5 operadores. (2) **Empresa:** del titular de
  quien publica solo cuenta lo que sigue a «at / @ / en / in», o un tramo entre «|» con forma de empresa (sufijo o
  dominio: «Grupo Acme», «Acme Ltd», «acme.com»); nunca un nombre hecho solo de palabras de puesto, área o habilidad
  («Talent Acquisition End-to-End», «IT Recruiter», «Headhunter», «Recursos Humanos», «Psicología») ni un país
  (`publicaciones_apify.es_rol`). Antes 49 de 238 posts (21 %) mostraban una empresa así, falsa. (3) **Empresa
  confidencial (decisión de Oscar, 30 nov; cambia la regla de v11 «sin empresa, fuera»):** si el post no nombra la
  empresa (cliente confidencial, o lo publica un reclutador o una agencia), se entrega con la empresa **«Empresa
  confidencial (vía reclutador)»**, con su etiqueta de post y el contacto del autor (perfil o correo) como vía de
  postulación; sin forma de contacto sigue fuera. Con esa empresa no se busca la ficha en el catálogo ni en un portal
  (solo la ficha enlazada) ni se deduce el país por la empresa; los posts no tienen tope por empresa (el de 2 por
  empresa es de las vacantes formales). (4) **Repetidos:** la misma vacante publicada por dos personas cuenta una vez
  en la noche (`vacante.clave_post`: cargo con su nivel + empresa + lugar; con la confidencial, cargo + autor + lugar,
  así dos confidenciales de autores distintos no se juntan). (5) Si el texto no nombra el cargo pero el post trae adjunta la
  oferta de LinkedIn, vale el título de esa oferta si es un cargo del mapa (después se lee y se entrega la ficha).
  (6) **Una lista explícita de países elegibles** («Países elegibles / habilitados: …», «Eligible countries: …», en la
  línea o en viñetas, 2 o más países cubiertos por su nombre; nunca una región, una exclusión «excepto…» ni estados
  de EE. UU.) manda sobre «remoto desde LATAM» (`paises.lista_elegible`; antes se ampliaba a toda LATAM). Solo en una
  remota que habla de LATAM, que no es de fuera y cuya ubicación no nombra un país que la lista no tiene; medido en
  las bodegas del 29 y 30 nov: ninguna ficha formal cambia. (7) Las siglas del cargo van en mayúsculas («UI Designer», no «Ui Designer»).
- **Medición de Apify** (8.2): por corrida (`apify` en el reporte) y acumulada en el mes (`trabajo/apify_medicion.json`),
  solo cifras: USD reservados y reportados por Apify, avisos traídos, vacantes de la selección que **solo** trajo
  Apify, las que llegaron a un cliente («útiles»), perfiles que llegan a 5 gracias a ellas y USD por vacante útil. En
  los registros públicos, solo esos totales. Regla para decidir: **comprar Starter si los USD 5 llevaron a 5 a perfiles
  que si no se quedaban cortos, a un costo por vacante útil que Oscar acepte.**
- **Reserva y medición de posts (P-20.4, 29 nov):** el actor de posts corre con el build fijado
  `apify.build_publicaciones` (hoy `0.0.117`, la última del 27 nov, con la que se hicieron las pruebas en vivo del 29 nov;
  vacío = la que Apify tenga por defecto; se cambia solo tras probar otra). Medido en vivo, Apify cobra USD 0,002 por
  post, **USD 0,001 por cada consulta sin resultados** y USD 0,00005 de arranque, así que la reserva es 0,002 × posts +
  0,001 × consultas + 0,01 por corrida (`costo_posts(n, consultas)`; con 12 consultas y 0,16 al día caben 69 posts, no
  75). La medición 8.2 guarda además, por corrida y acumulado en el mes, `posts_dataset` (todos los posts del dataset,
  que son los que se cobran, no solo los leídos), `consultas_sin_resultados` (solo si se leyó todo el dataset) y
  `usd_eventos` (lo que costarían esos eventos) para compararlos con `usd_reportado`. Solo cifras. Si Apify dice
  que el build fijado no existe (404), se repite una sola vez con el build por defecto, con una línea en el registro y
  `build_respaldo: true` en la medición del día; ningún otro error se reintenta.
- **Registro privado de reclutadores y seguimiento diario (P-20.3, decisión de Oscar del 29 nov).** Medido en vivo el
  29 nov: 10 autores de ofertas válidas publicaron 37 ofertas en 7 días por USD 0,11. Tras cada corrida de posts, el
  autor de cada **oferta válida** (el post dio una ficha formal o un post entregable) se anota en la tabla **privada**
  `reclutadores` de Supabase (SQL 025, solo `service_role`). Por autor solo se guarda el enlace público del perfil o de
  la página de empresa (`/in/…` o `/company/…`, sin parámetros), el tipo (persona o empresa), la fecha de alta, la de la
  última oferta válida, la última vez que se consultó y cifras por día de los últimos 30 días (ofertas válidas y aptas
  para algún perfil), más las familias, idiomas (es/en) y regiones de esas ofertas. **Nada del texto, ni nombre, ni
  foto, ni titular**, y nunca en el repositorio, `trabajo/`, `publicado`, reportes ni registros (solo totales). Reglas:
  **alta** (se sigue) = autor de un post entregable que le sirve a algún perfil (la regla del panel,
  `afinidad.encaja_asignada`) o de 2 ofertas válidas en 14 días; antes es «candidato» (desde la P-21.4 también se consulta, después de los seguidos). Como mucho
  `apify.seguimiento.autores_max` (**300** desde la P-21.38; antes 100) seguidos: los de más ofertas aptas y válidas en 30 días primero. **Baja** = 30
  días sin ofertas válidas (no se sigue); **borrado** = 90 días sin ofertas (un candidato que nunca se siguió, a los 30).
  Dos pasadas del mismo día no cuentan dos veces el mismo post (se queda la mayor cifra del día). **Seguimiento**: una
  corrida diaria de `harvestapi/linkedin-profile-posts` (build fijado `apify.seguimiento.build`, hoy `0.0.88`) con
  `postedLimit: 24h`, sin compartidos, reacciones ni comentarios, `maxPosts` 5 por autor, sin cookies ni sesión; sus
  posts pasan por el **mismo filtro** que los de la búsqueda (`buscar_posts`), con las familias de quien va corto para
  los posts (como las consultas por región de la P-20.2) y solo si alguien va bajo el umbral del rescate. Corre **una
  vez al día** y **va primero en el ritmo del día** (P-21.4, Oscar, 30 nov: el 61 % de sus posts son válidos, contra
  31–39 % de las consultas por región y 15–27 % de las de cargo): consulta a **todos los autores vigentes** (los
  seguidos primero, después los candidatos; nunca las bajas), como mucho `apify.seguimiento.autores_por_corrida` (300)
  y `tope_dia_usd` (**0,16** desde la P-21.38: todo el ritmo del plan gratis; con Starter, 0,30), tras `reserva_busqueda_usd` (hoy 0). Cada autor cuesta su página (USD 0,001 si sale vacía)
  más sus posts (0,8 al día medidos), pero a Apify se le piden hasta 5 (`maxPosts`); **la corrida reserva en total solo
  `posts_reserva_por_autor` (2) × autores** (un tope total, no un reparto: si algunos publican mucho, Apify corta en lo reservado y pierden los últimos de la lista, los candidatos), así lo que no usa el seguimiento queda en el día para las consultas por
  región (su parte fija) y, lo que sobre, para las de cargo (con 11 autores se reservan ≈ 0,065 de 0,61). Dentro de
  cada grupo, primero los que publican ofertas de las familias de quien va corto, después el que lleva más
  sin consultarse. Como la reserva, la marca «consultado hoy» se guarda en el registro **antes** de llamar a Apify: si
  no se puede guardar, no se gasta; si se guardó, ninguna otra pasada de hoy vuelve a pagar el seguimiento (así
  `tope_dia_usd` vale por día). Los topes del mes, del día y de la corrida y `maxTotalChargeUsd` son los de siempre.
  **Rotación (P-21.38):** con 0,16 al día caben unos 57 autores (`autores_que_caben`) de hasta 300: cada día la mitad
  (`parte_mejores` 0,5, hacia arriba) son los de mejor historial en 30 días (aptas, luego válidas) y el resto rota entre
  los demás, el que lleva más sin consultarse primero (los nunca consultados antes que nadie); con 300 autores, cada
  uno se revisa cada ~9–10 días. La salud del día suma `autores_vigentes`, `posts_por_autor` y `validas_por_autor` y,
  si hubo semilla, `semilla_fecha`, `semilla_autores_nuevos` y `semilla_usd_reservado`.
  **Semilla de reclutadores (P-21.38, Oscar, 1 dic):** búsqueda ÚNICA y a mano (Actions → «Semilla de reclutadores»,
  `buscador/semilla_reclutadores.py`) para DESCUBRIR autores en español: frases de reclutador en español
  (`apify.seguimiento.semilla.frases`, ≤ 5 términos con OR cada una) × los cargos de los perfiles activos que hablan
  español (`terminos_por_cargo` = 2 nombres de cada uno), primero sin lugar y después × sus lugares («remoto», «latam»
  y los países donde viven y donde aceptan trabajar; nunca una ciudad); **nunca frase × lugar sin cargo** (P-21.39,
  corrida 46590916637: traían posts de otros oficios y 0 ofertas válidas). Ventana de `dias` (30) con `postedLimit` y
  orden por fecha (sin `postedLimitDate`: con él la corrida se pasaba de tiempo), hasta `consultas_max` (80) en
  corridas de `consultas_por_corrida` (4) que piden `posts_por_consulta` (30, entre 20 y 40) por consulta y reservan
  `posts_por_corrida` (30) posts (Apify no cobra más). Una corrida que no se completa (FAILED, TIMED-OUT, ABORTED) se
  reintenta una vez con la mitad de posts y de reserva (otro error no se relanza: la corrida pudo cobrar) y la semilla
  sigue con la tanda siguiente; se para tras 3 tandas seguidas perdidas. Anota al autor de cada oferta **válida** (mismo filtro de `buscar_posts`) **escrita en
  español**; altas, tope, bajas y borrado con las reglas de arriba. Lo encontrado no se entrega (solo descubre). Su
  propia reserva aparte (`tope_usd` 1,5, configurable en la corrida hasta `tope_maximo_usd` 2,5) dentro del tope del mes y solo con el estado
  central de Supabase (la misma regla que la Bodega: la variable o la marca de la instalación automática, leída por REST); si corrió hoy, la Bodega suma lo que gastó a su ritmo de hoy (como la recuperación) y desde
  mañana el reparto del mes lo descuenta. La marca `semilla_reclutadores` de `panel_ajustes` se guarda antes de pagar y
  evita repetirla antes de 20 días (salvo «forzar»). Si Apify no tiene saldo (402), se para sola en verde con aviso;
  solo una llave rechazada o un fallo del registro o de Supabase la ponen en rojo; aun así, los autores de lo ya
  pagado quedan anotados. Resumen en la corrida, solo cifras.
  Sin el registro (sin credenciales, sin el catálogo activo o sin SQL 025) los posts se buscan igual. Medición 8.2 (por corrida en la salud «LinkedIn (Apify) reclutadores» y por día en
  `trabajo/apify_medicion.json`), solo cifras: autores consultados, posts, ofertas válidas y aptos del seguimiento,
  autores registrados y seguidos, altas, bajas y borrados. El registro se puede vaciar entero sin romper nada: las
  búsquedas vuelven a descubrir autores. Entra en las copias cifradas y en el traspaso a otro Supabase con las demás
  tablas (`respaldo.TABLAS`).
- `Central.rpc` abre conexión nueva tras 120 s sin uso; una reserva ambigua no se reintenta sola (v51).
- **Posts** de LinkedIn: solo como último recurso para perfiles bajo el umbral del rescate pagado (hoy 5), etiquetados
  «Post», después de las vacantes formales (al asignarlos, completan hasta min(meta, `cobertura.posts_hasta` = 10),
  nunca menos de 5, la Comunidad hasta 5; si no se pudo leer lo de hoy, hasta 5; P-20.2, antes 5); filtro estricto contra basura; nunca van a `ofertas`, al cupo ni a `trabajo/`. Si enlazan una ficha formal
  legible, se entrega esa ficha (v11). **Todo post asignado sale en el WhatsApp** (P-21.2, Oscar 30 nov): en el
  mensaje van después de las formales y completan hasta lo mismo que al asignarlos (min(meta, `posts_hasta`); antes
  solo hasta 5); el mensaje solo se corta en su tope (10 o cuántas eligió el operador al copiar). **Ventana de cada
  persona (P-21.17, Oscar 30 nov: «traer todas las ofertas posibles»; reemplaza la de 2 días de P-21.2):** el panel le
  asigna a cada persona los posts **publicados** dentro de su «antigüedad máxima de publicación» (`antiguedad_dias`,
  hasta 30 = `dias_maximos`; `afinidad.ventana_post`), no solo los vistos en los últimos 2 días; quien ya cumple no
  recibe más (su tope), así que para ella no cambia nada. Un post **no se re-comprueba** como una ficha: la asignación
  lleva la marca `post_ventana` con esos días y su enlace vale para compartir mientras el post tenga ≤ esos días (un
  post borrado en LinkedIn dentro de la ventana puede salir igual: riesgo aceptado). Las asignaciones sin la marca
  (anteriores al cambio) siguen con **96 h** desde su lectura (`afinidad.HORAS_COMPARTIR_POST`). No cambian la regla
  «sin repetir», el tope de «sin confirmar» (4) ni la deduplicación.
- **Recuperación única de posts (P-21.17).** Hasta el #235 ningún post se guardaba. La primera corrida con alguien
  bajo el umbral del rescate pide, **una sola vez** (marca `posts_recuperacion` en el estado privado
  `trabajo/estado.json` y, con Supabase, `panel_ajustes.posts_recuperacion`), los posts de los términos de quien va
  bajo (consultas por región y de cargo, como cada día) publicados en su ventana: la mayor `antiguedad_dias` de esas
  personas, hasta `apify.posts_recuperacion.tope_dias` = 30 (al actor: `postedLimitDate` = hoy − esos días,
  `postedLimit: month` de respaldo y `sortBy: relevance`, para no traer solo los más nuevos; lo más viejo se descarta).
  Gasto: una **reserva aparte** de hasta `tope_usd` = **USD 0,50** (`apify.ReservaAparte`) que depende **solo** de su
  tope y del tope del mes: nunca del ritmo del día ni del tope por corrida (corre aunque el ritmo de 0,61 ya esté
  gastado; las corridas siguientes del mismo día suman lo reservado aparte a su ritmo). La marca se
  anota en cuanto se reserva, antes de llamar a Apify (si la corrida termina en avería, la de Supabase evita pagar
  otra vez), o si Apify dijo «sin crédito»; si no se reservó nada, se intenta en la corrida siguiente. En un «Buscar
  ahora» enfocado solo cuenta a las personas enfocadas: la primera corrida tras activarlo debe ser una de todos o «Solo
  los que van bajos». Sus autores entran al registro de reclutadores
  por la regla normal. Cifras en la salud `LinkedIn (Apify) posts recuperación`, sumadas al gasto 8.2.
- Ubicación de posts por pistas (autor, prefijo, moneda, dominio, empresa, ficha enlazada). Un post sin pistas puede
  completar con «ubicación sin confirmar» (v28). **Un post «remoto» sin región** también queda «ubicación sin
  confirmar» (antes se descartaba como «elegibilidad regional por confirmar»: 8 de 23 el 28 nov), pero solo si dice remoto sin negarlo y no nombra ningún
  país (de cualquier parte, también dicho sin nombrarlo: P-20.1), región, zona horaria, restricción de residencia,
  oficina ni presencialidad: ante cualquier duda, no. Si nombra un país, se evalúa con él como cualquier post. Las pistas de dónde está la empresa no se usan
  para él (no dicen a quién contrata en remoto) y, si la ficha enlazada dice la región, manda eso.
- **Posts «sin dato» (P-20.7, decisión de Oscar del 30 nov: «los posts probablemente no tengan toda la información,
  hay que flexibilizarlos frente a los requerimientos del perfil»; reemplaza la tolerancia de v28, v49 y P-16.2, que
  solo perdonaba el país y la modalidad).** Al asignar un post (`panel.afinidad.evaluar_post`, la misma regla en el
  panel, en «ya no encaja» de la Bodega y en el registro de reclutadores):
  - **Lo que el post no dice es «sin dato»** y no lo descarta: el país (si la ubicación es deducida o sin confirmar, sin
    franja horaria y solo como remota: una oficina sin país no le sirve a nadie), la modalidad (la presencial por defecto de la
    etiqueta no cuenta como dicha; «presencial», «onsite» o «in office» en el texto, sí: se prueba remoto, híbrido y
    presencial con lo demás que dice; si tampoco dice dónde es, solo remoto: **si el perfil no acepta remoto, no le
    llega**), la ciudad de una oficina en su país, el idioma cuando no se puede saber (ni español ni inglés ni otro
    claro, y en letras latinas: `contrato.entregable_post` ya no lo rechaza) y, si el perfil los pide y no acepta «sin
    dato» (`aceptar_experiencia_sin_dato`, `aceptar_ingles_sin_dato`), los años de experiencia, el nivel de inglés,
    el salario (con una restricción de salario) y el contrato o la jornada (con una restricción de contrato). No se
    inventa nada: el campo queda vacío y el post va **«sin confirmar»** con la lista de lo que no dice
    (`faltan`; en el panel «No dice: …», en la explicación «Post · sin confirmar: no dice …», en el WhatsApp «(no dice
    …: pregúntalo)» y en la asignación `post_sin_dato`). Siempre con la etiqueta de post bien visible (panel: «Post»;
    WhatsApp: «📣 Post ·»), y lo que no encaja en algo que solo ordena va como aviso en el panel y en el WhatsApp
    «(ojo: …)», para que el operador lo vea (Oscar, 30 nov).
  - **Un post nunca es más estricto que una vacante normal** (Oscar, 30 nov): lo que dice descarta solo si también
    descarta una vacante normal (§5): otra modalidad («solo presencial en Lima» a quien solo acepta remoto), otro
    país, otra ciudad u otro idioma dichos, o la fecha. Lo que en una vacante normal solo ordena, en un post también:
    años, nivel, inglés exigido, salario, palabras, contrato y la antigüedad del perfil dejan su aviso y el post va
    detrás. Un post que pide más años que el máximo del perfil lleva el aviso «Pide N años de experiencia» también a
    quien tiene 2 años o menos («Senior, 8 años» le llega a un junior, detrás). Con varias filas de ubicación (v30),
    cada fila se prueba por separado.
  - **No se relaja:** el cargo (el post debe nombrarlo, P-20.1), la empresa (o «Empresa confidencial (vía reclutador)»,
    P-21.14), la forma de postular o contacto, la fecha
    (24–48 h) ni nada de las vacantes normales.
  - **Tope diario:** máximo `cobertura.posts_sin_confirmar` = 4 posts por persona al día que la regla de cualquier
    vacante descartaba y entran solo por lo que no dicen (país, modalidad, ciudad o idioma) (v49; P-20.2, antes 2).
    La experiencia, el inglés, el salario y el contrato no informados nunca descartaron (§5): se marcan «sin
    confirmar» pero no gastan el tope.
  - **Medición** (salud «LinkedIn (Apify) posts», solo cifras y motivos fijos del código; en la copia privada): de
    cada par post–persona del cargo que el post nombra, `posts_pares`, `posts_aptos_antes` / `posts_aptos` y
    `posts_motivos_antes` / `posts_motivos` ({motivo: n}, con la regla de cualquier vacante y con la de los posts), y
    de los aptos, `posts_aptos_sin_confirmar` y `posts_sin_dato` ({dato: n}).
  - **Id del post en el catálogo (P-21.1, 30 nov):** 16 hex como cualquier fila de `catalogo_vacantes` (el CHECK de
    SQL 002), calculado con la marca «post|», la empresa y el enlace del post (`vacante.huella_post`); un post se
    reconoce por `datos.tipo = "post"`, nunca por el id. Antes era `post-<huella>` y la base rechazaba la fila: ningún
    post llegaba al panel. La medición `medir_entrega` (diagnóstico) trae la sección «Posts de LinkedIn»: posts del
    catálogo por día y su embudo por perfil anónimo (cargo, apto, ya recibido, asignado hoy, sin asignar).
- **Completar posts gratis (P-16.6):** antes de dejar un post como post se busca su ficha formal, sin Apify ni IA y
  en este orden: (1) sus enlaces `lnkd.in` se expanden (GET acotado solo a lnkd.in); (2) una oferta de LinkedIn o una
  ficha con `JobPosting` en un dominio de la lista fija (`ficha.dominio_conocido`), del mismo cargo (misma familia y
  título casi igual) y abierta, entra como ficha formal con todos sus datos y su enlace original, que se comprueba como
  siempre; (3) si el catálogo ya tiene esa ficha de la misma empresa (vista en 7 días y, si el post dice su país, en
  ese país), el post se descarta («ficha formal ya en el catálogo»): manda la ficha; (4) si no, se prueba el portal público de la empresa (Greenhouse, Lever, Ashby, Recruitee con `ats.probar`;
  hasta `apify.posts_empresas_portal` empresas nuevas por corrida, solo posts en español o inglés) y entran hasta 3
  fichas del mismo cargo. Lo aprendido de cada empresa se recuerda 30 días en `trabajo/posts_empresas.json` (portal y
  su identificador público; de las que no tienen, solo una huella), que es estado **privado**: va a Supabase
  con el resto (`estado_privado.PRIVADOS`) y nunca a la rama pública; sin él, la caché arranca vacía. Una lista de vacantes (más de 3 enlaces) nunca se
  entrega como post, pero sus enlaces pueden aportar fichas formales de cargos buscados. El enriquecimiento pagado
  (actores de perfil o empresa) queda **apagado**: lo que falta casi siempre es a quién contrata una remota, y la sede de
  la empresa no lo dice.
- **Lugar claro de cualquier país (P-16.6, objetivo mundial):** un post cuyo lugar se lee con confianza aunque sea de
  fuera de LATAM y España («Remote - US», «(US)», «US-based», «São Paulo») ya no se descarta como «elegibilidad
  regional por confirmar»: el panel lo evalúa con ese lugar como a cualquier vacante (no es «sin confirmar» ni cuenta
  para el tope). Igual una remota que solo pide franja horaria (`franja_utc`): la recibe solo quien vive a 3 h o menos
  (P-16.5). Una región sin países («Remote within Europe») sigue descartada.

## 11. «Por confirmar» y aprendizaje

- Entra lo que le serviría a alguien pero tiene una duda que el código no resuelve: el país, «coincide por funciones» u
  «otro oficio». La cola guarda hasta 300; el panel muestra todas por páginas y marca las 10 más útiles; prioridad para
  quien va corto: hoy bajo min(su meta, 10), la Comunidad bajo min(su meta, 5) (v16, v17, v29, v49; P-11.3b, antes 5). Asignar sigue con los topes de §7.
- «Sirve» asigna hasta la meta y aprende el título o la ubicación; «No sirve» en una duda de cargo retira solo para ese
  cargo; «Aplicar a las iguales» nunca con ubicaciones genéricas (v16, v25, v49).
- **«Sirve» comprueba el enlace en segundo plano (P-21.34, 12.13; Oscar dijo sí el 28 nov):** el clic responde sin
  esperar la comprobación. Mientras dura, la vacante se ve «Comprobando el enlace…» en «Vacantes» y no se comparte (ni
  lista ni WhatsApp); si queda verificada, pasa a lista y su mensaje de WhatsApp se rehace; si no, queda «por confirmar»
  con el motivo («no se pudo comprobar el enlace al confirmar: …»). Si el enlace se comprobó en las últimas 24 h no se
  vuelve a comprobar (v31). Fuera del panel (CSV de la bandeja, «Revisar con Claude») se comprueba en el momento.
- **Deshacer (P-21.34, UX A3):** «Sirve», «No sirve» y «Solo para otro país» (en «Por confirmar» y en el detalle del
  cliente) se envían 5 s después del clic; mientras tanto un aviso ofrece «Deshacer» y «Enviar ya». Nada se borra en la
  base: lo deshecho nunca se envió. Atajos de teclado: Enter (acepta la sugerencia, también con deshacer), 1 Sirve y 4
  Saltar; ya no hay tecla que descarte.
- Antes, el sistema intenta confirmar solo con el `JobPosting` de la ficha (300 fichas en 480 s por noche) (v16, v29).
- **Se vacía sola, sin IA** (P-15.1, decisiones de Oscar del 29 nov):
  - **Aceptación automática:** cada noche se vuelve a mirar cada pendiente con los datos de hoy (la descripción, la
    ficha, los títulos aprobados, la última comprobación del enlace). Si para alguien de su lista ya cumple **todas** las
    reglas duras —lo entregable del contrato (empresa, descripción, idioma es/en, lugar confirmado), cargo por el título
    (nunca solo por funciones ni con señal de otro oficio), lugar y modalidad, idioma y plazo del perfil, enlace
    comprobado abierto en 24 h, que nunca la recibió— se le asigna sola con los topes de «Completar a quien va corto»
    (§7: hasta su meta del día; del mínimo de 5 a la meta, solo si la vacante ya la usa alguien hoy o cabe en el límite técnico;
    Comunidad no recibe por aquí). Quien la recibe sale de su lista; la fila sale como «confirmada sola» cuando ya no
    queda nadie de su lista en duda o con sitio pendiente, y si no, sigue para los demás. No queda como aprobada por el
    operador: si después deja de encajar, se retira (7.G). Si el catálogo ya la resolvió y nadie la recibe hoy, sale como
    «resuelta sola» (la entrega normal la puede usar). Lo que incumple una regla dura nunca se asigna: sigue en la
    bandeja.
  - **Descarte por el enlace cerrado:** las pendientes entran en la comprobación de enlaces al final de la búsqueda
    principal (prioridad baja, después de la selección, el rescate y los posts; hasta 40 enlaces en 90 s, con el ritmo
    por dominio de siempre; la captura horaria no las comprueba). Con veredicto «cerrada» (el `rechazada` de
    `verificar_enlaces`) se descartan solas («enlace cerrado»), antes de vencer si el portal la cierra; un 403, 429 o
    captcha no es cierre. **La caducidad de siempre no cambia:** vence a los 7 días o cuando deja de salir como
    candidata (tras mirar si se asigna sola), y la de la depuración completa a los 30 días. La cola guarda como mucho 300.
  - **Aprender «No sirve»:** con **2 o más** «No sirve» del operador en una duda de cargo para el mismo cargo y el mismo
    título (sin nivel, ciudad ni modalidad), ningún «Sirve» y sin ser un título aprobado, ese título deja de preguntarse
    para ese cargo y sus pendientes salen («no sirve para ese cargo (aprendido)»). Solo deja de preguntar: nunca entrega
    nada. Un «Sirve» lo anula (el título pasa a aprobado, v25).
- **Aprendizaje solo con código:** reglas del operador y aprendidas que solo resuelven lo «por confirmar» y nunca
  cambian un país ya reconocido; mínimo de evidencias; un conflicto desactiva y nada se reactiva solo (v17). Ningún
  aprendizaje se salta una regla dura (P-15.1).
- Sugerencias claras se aplican solas de noche sin enseñar al aprendizaje (v32). No se pregunta lo cerrado ni lo ya
  resuelto (v19). Revisión masiva por CSV (v17).
- **«Revisar con Claude» (P-21.30, decisión de Oscar del 1 dic; única excepción a «sin IA», §18):** un botón de la
  bandeja lanza `.github/workflows/por_confirmar_claude.yml` (también a mano desde Actions). El flujo usa la
  **suscripción de Claude del cliente** (secreto `CLAUDE_CODE_OAUTH_TOKEN`, de `claude setup-token`; nunca la API de
  pago). Sin el secreto termina en verde sin hacer nada y el panel oculta el botón (el flujo anota `configurado` en
  `panel_ajustes.por_confirmar_claude`, con la última corrida en cifras).
  - **Límites de consumo (Oscar, 1 dic):** modelo fijo Sonnet (`--model claude-sonnet-5-5`), `--max-turns 4`, el
    trabajo corta a los 15 min, **como máximo 2 corridas por día de Bogotá** (el panel no lanza una tercera y lo explica;
    el flujo cuenta las de hoy y sale sin llamar a Claude si ya hubo 2) y entrada compacta (40 pendientes, 900
    caracteres de texto cada una, una por línea): ≈ 15-20 mil tokens de datos.
  - `python -m panel.por_confirmar_ia --listar`: las **40** pendientes más útiles en JSON (una por línea). Perfiles **anónimos**
    (P01…, por id: cargo, dónde vive y dónde más puede trabajar, modalidades, idiomas y nivel de inglés máximo); nada de
    nombres, ids, correos ni teléfonos; del aviso se tapan correos, teléfonos y enlaces. Un `lote` (huella de los
    perfiles activos) liga la respuesta a esa lista.
  - Claude lee ese archivo y `docs/POR_CONFIRMAR_CLAUDE.md` (instrucciones fijas versionadas: lugar, idioma, funciones,
    otro oficio; en la duda no entra) y devuelve un JSON con esquema fijo: por vacante `sirve` (perfiles y países),
    `solo_base` (países), `descartar` o `dudosa`, con `confianza` alta/media/baja y un motivo. Solo tiene la
    herramienta de leer archivos: sin la base, sin Bash, sin red, sin git.
  - `--aplicar`: si el JSON no cumple el esquema, el lote cambió o una entrada no tiene sentido (perfil ajeno, país no
    reconocido, `sirve` sin perfiles o sin países en una duda de lugar), **no se aplica nada**. Si no, solo las de
    confianza **alta** se aplican con `revision.decidir`, igual que los botones: `sirve` = «Sirve» con esos países y
    solo para los perfiles que dijo Claude (hasta su meta y sin repetir, como siempre); `solo_base` = «Sirve» sin
    perfiles (duda de lugar: queda en la base con sus países) o «No sirve» para ese cargo (duda de cargo);
    `descartar` = «No sirve». Mismas etiquetas, aprendizaje y efecto en la búsqueda que un clic del operador; la
    asignación y el país confirmado anotan «Claude (Andrés)». Las dudosas y las de confianza media o baja quedan
    pendientes; lo que el operador decidió mientras tanto se salta. Al terminar se rehacen los borradores de WhatsApp.
  - **Resolver todo (Oscar, 1 dic; lo usa el botón, que no manda entradas):** entradas `tope` (por defecto 80),
    `resolver_todo` (por defecto sí: Claude sigue «Modo resolver todo» de las instrucciones; se aplica toda decisión que
    no sea `dudosa`, y un `sirve` de confianza **baja se descarta**: lo no probado no llega a un cliente) y `forzar`
    (a mano: se salta el máximo de 2 al día). `--max-turns 6`. Lo de arriba sobre «solo alta» vale con `resolver_todo` falso.

## 12. WhatsApp y mensajes

- **Nada se envía solo.** Botón `wa.me` con el mensaje escrito; el operador revisa y envía. No hay API de WhatsApp ni
  automatización (v10).
- Contacto con teléfono `+código número`, nombre para saludar y **consentimiento**; sin consentimiento no hay mensaje
  (v10).
- Borrador diario por cliente: hasta **10** vacantes, **2 por empresa** (los posts no cuentan para ese tope), «Tengo N
  más…» si sobran; si hoy hay menos de 5, completa con los 3 días anteriores; nunca repite lo que ya fue en otro mensaje;
  regenerar no pisa uno abierto, enviado, descartado o editado. Texto por plantillas, sin IA (v10, v31, v46). Se prepara
  tras las búsquedas y con `mensajes.yml` (10:15 Bogotá).
- Copia manual desde Vacantes: el operador elige cuántas (10 por defecto) y el **máximo por empresa (2 por defecto,
  de 1 a 50)**, en partes si hace falta (v43; P-24.5, 24 dic: el máximo deja de ser fijo solo en esta copia; el borrador
  diario sigue con 2). Nunca recorta en silencio: la pantalla dice cuántas van de cuántas y por qué faltan («Van 6 de
  20: 14 fuera por máximo de 2 por empresa»; «… fuera porque pediste N»).
- Cada vacante lleva «(ID N)» (v48). Si alguna es de días anteriores, el mensaje no dice «hoy» ni «nuevas» (v46).
- Mensaje de un día anterior: entran las listas y entregadas que siguen compatibles; las que no tienen 24 h se
  comprueban al momento (tope 30 s); las cerradas se quitan (v48).
- **«Mandarme todos a mi WhatsApp»:** un solo mensaje al número del operador (`panel_ajustes.operador`) con un enlace
  corto por cliente `/w/<borrador>.<firma>`: HMAC con llave derivada en el servidor de la credencial de servicio, válido
  solo hoy y mientras el mensaje esté pendiente o abierto, redirige a `wa.me` con el texto actual; sin sesión, sin la
  ficha en los registros, `Cache-Control: no-store` (v46).
- Mensajes dice cuántas vacantes son de hoy y cuántas de días anteriores (v46).
- **Plantilla del mensaje (P-21.42, R16 de Oscar):** el operador la edita en «Mensajes → Editar plantilla»; se guarda en
  `panel_ajustes.plantilla_mensajes` (sin SQL nuevo). Piezas: `{saludo}`, `{nombre}`, `{intro}`, `{cargo}`,
  `{cantidad}`, `{vacantes}` (obligatoria), `{mas}` y `{cierre}`; saludo, intro y cierre siguen rotando por día y la
  intro sigue sin decir «hoy» si hay vacantes anteriores. Sin plantilla guardada (o vacía) se usa la de siempre
  (`{saludo}`, `{intro}`, `{vacantes}`, `{mas}`, `{cierre}`), que da el mismo texto que antes. Al guardar se valida
  (piezas desconocidas, llaves sueltas, falta `{vacantes}`, más de 1500 caracteres) y una pieza sin dato queda vacía
  sin dejar líneas de más; se llena sin `str.format`. Si hoy hay mensajes, pregunta: «Aplicar a los de hoy» rehace solo
  los pendientes no editados (abiertos, enviados, descartados o editados nunca cambian: no se envía dos veces); «Solo a
  los siguientes» deja los de hoy con su plantilla aunque se rehagan ese día (se recuerda una sola plantilla anterior
  por día: tras dos «siguientes» seguidos, conservan la suya solo los del grupo más grande). La copia desde Vacantes
  usa la misma.
- Mensajes se ve como un chat: personas a la izquierda (nombre, cargo, estado y copiar) y el mensaje elegido a la
  derecha; en el celular, una pantalla y luego la otra. Un mensaje enviado no se ofrece para abrir ni copiar otra vez
  («No lo envié» lo devuelve a abierto; «Recuperar», uno descartado a pendiente) (P-21.42).

## 13. «Buscar ahora»

- **Tres opciones explícitas (P-21.11, decisión de Oscar del 30 nov).** En el Resumen, «Buscar ahora ▾» abre un menú
  (patrón «menu button»: flechas, Inicio/Fin, Escape, Tab) con: **«Para todos»**, **«Solo los que van bajos (N)»** (N en
  vivo; desactivado con N = 0 o si hoy aún no corre la del día) y **«Para un perfil…»** (buscador con autocompletar por
  nombre del cliente o cargo, sin tildes ni mayúsculas; `GET /api/busqueda/perfiles?q=` devuelve como mucho 8 perfiles
  activos de la configuración en uso; sin texto, ninguno). En el detalle de cada cliente, cada perfil tiene «Buscar
  solo para este perfil». El navegador solo manda la opción (`opcion: todos|bajos`) o el perfil (`perfil_id`); el
  servidor decide con datos frescos y guarda los perfiles en `panel_ajustes.busqueda_pedida` (nunca ids en el flujo).
  - **Para todos:** hoy sin lote → la completa del día (≈1 h 30). Si la de hoy ya corrió, **no se repite la completa**:
    se lanza `enfoque=pedido` con todos los perfiles activos (repasa sus cargos sin repetir lo buscado hoy ni lo
    entregado; ≈45 min). Se puede pedir aunque todos cumplan su meta.
  - **Solo los que van bajos:** `enfoque=faltantes` (v45/v47, ≈30 min). Sin lote hoy o con N = 0 → 409 con el motivo.
  - **Un perfil:** pedido explícito: corre **aunque el perfil ya cumpla su meta** (≈15–20 min, no instantáneo); hoy
    sin lote → la completa con él primero. Si no está activo en la configuración en uso → 409 «Aplicar cambios».
  - En toda pasada enfocada (faltantes, pedido, todos, perfil) lo nuevo del lote tampoco pasa la meta de cada persona
    enfocada (la de Completar: mínimo 5), contando lo de las pasadas anteriores de hoy: nadie pasa su tope diario.
  - Siguen las protecciones de `panel/acciones.py`: una búsqueda a la vez, no lanza si otra tarea larga del grupo
    espera turno o corre, ni dos veces en 3 min. La interfaz muestra «En cola/Buscando desde …» y el tiempo esperado.
- Sin opción (detalle del cliente, o llamadas anteriores), decide el servidor (`plan_busqueda`): sin búsqueda que haya
  armado lote hoy → búsqueda completa; ya corrió y hay perfiles bajo su meta → `enfoque=faltantes`; todos cumplen → no
  lanza. Si no puede leer los datos, hace la completa. No lanza si hay otra tarea larga en cola o corriendo (v45).
- **Para quien falta:** solo esas personas, sin las combinaciones de otros; no repite lo buscado hoy con los mismos
  nombres (usa otros nombres o la página siguiente, hasta 10 páginas); si cambian las condiciones del perfil, sí busca;
  30 días solo si la combinación nunca se buscó o no trajo nada; sin portales de empresas, listas de empresas,
  tableros ni descubrimiento; 12 min por fuente; una ronda de refuerzo; incluye Hireline y Magneto. Objetivo ~30 min
  (v47, v49).
- **Enfocado de verdad (P-21.10, 30 nov):** lo que se busca sale solo de esas personas. Un cargo sin ninguna de ellas no
  lo busca ninguna fuente, refuerzo ni rescate (`buscar: false`; sigue en el mapa para clasificar y el lote no cambia);
  lugares, países y títulos en español salen solo de ellas; en las fuentes con reparto por persona (LinkedIn, Indeed,
  Computrabajo, Bumeran y hermanos, Elempleo, InfoJobs, Tecnoempleo, Get on Board) quien solo acepta español tiene
  sus turnos en español y también los de títulos en inglés, pero estos **solo en sus lugares** (sus países, ciudades
  y regiones como LATAM; nunca «GLOBAL» ni el remoto mundial): en LATAM muchos avisos en español usan títulos en
  inglés y el idioma lo decide el texto del aviso (P-21.11, decisión del orquestador del 30 nov; corrige la P-21.10).
  Torre, Hireline y Magneto (sitemaps) reconocen el cargo con todos sus nombres; en este modo, si todas las personas
  enfocadas del cargo solo aceptan español, se **añaden** los hermanos en español del mapa sin quitar los títulos en
  inglés (`cobertura.titulos_sitemap`). Vale igual para «Buscar ahora» por cliente (sus perfiles pedidos). Cada combinación suya tiene hasta 3
  vueltas (otros nombres o la página siguiente), con los mismos presupuestos y tope de minutos; el rescate de Apify y
  los posts gastan solo en ellas (mismo ritmo diario). En esa pasada solo ellas reciben algo nuevo (lote, reutilizadas,
  rescate y posts); quien ya cumple sigue recibiendo en las demás pasadas del día y la Comunidad sigue recibiendo lo que
  sobra del lote. El resumen privado guarda `buscar_ahora` (por persona: nuevas que le sirven, asignadas en la pasada,
  las de hoy y su meta); el registro público, solo las sumas.
- **Primero los más graves (P-21.22, decisión de Oscar del 30 nov).** En toda pasada enfocada («Solo los que van
  bajos», la segunda del Reloj, por cliente, un perfil o «Para todos» con lote) cada persona enfocada tiene una
  **gravedad** = lo que le falta hoy de su umbral de aviso (min(meta, 10); la Comunidad, min(meta, 5)) dividido por
  ese umbral: 1 con 0 recibidas, 0,3 con 7 de 10, 0 si ya llegó al umbral aunque siga bajo su meta. Desempatan los
  días seguidos en 0 y después los días seguidos bajo el umbral (últimos 7 días; `panel/gravedad.py`). La gravedad
  solo cambia el **orden y el reparto del esfuerzo**, nunca las reglas de selección, los topes ni el gasto (mismo
  ritmo de Apify, mismos presupuestos y minutos por fuente):
  - turnos de búsqueda: su peso de siempre × (0,25 + gravedad) (×1,25 en 0, ×0,55 con 7 de 10); vueltas por
    combinación según la persona más grave a la que sirve: 3 en 0, 2 a mitad de camino, 1 en su umbral. Toda persona
    enfocada entra en la primera vuelta (después y con menos turnos si ya tiene algunas);
  - posts de Apify (rescate diario, «Buscar ahora» y la recuperación de la P-21.17): las consultas de cargo se reparten
    en proporción a 0,25 + gravedad, con un mínimo de 2 para quien va en 0 y 1 para los demás mientras alcance el
    máximo de siempre; la más grave pide primero. Las consultas por región no cambian;
  - al completar (reutilizar, rescatar con su comprobación de enlaces, posts) se atiende primero a la más grave.
  - los barridos remotos sin palabra clave (P-21.21, Computrabajo y Bumeran y hermanos) van primero al país de la
    persona más grave (mismo tope de peticiones; ningún país queda fuera del orden).
- **Profundidad por gravedad, también de noche (P-21.26).** En la Bodega (búsqueda de todos), cada persona activa lleva
  la gravedad de su **último día con ejecución** (a esa hora el día aún no tiene asignaciones; `gravedad.calcular_noche`).
  Solo reparte la profundidad: un nombre más por visita en Computrabajo, Elempleo y Bumeran (gravedad ≥ 0,5) y las
  páginas siguientes de Computrabajo, Elempleo y LinkedIn por rondas, adelantando a quien va grave
  (`cobertura.paginas_siguientes`). La página 1 de todas va siempre antes; turnos, pesos, vueltas, selección y gasto no
  cambian. En las pasadas enfocadas la gravedad hace además lo de arriba. Sin gravedad legible, como antes.
  El resumen privado (`buscar_ahora.perfiles`) guarda además, por persona: `gravedad`, `prioridad`,
  `recibidas_al_empezar`, `umbral`, `dias_en_cero`, `dias_bajo`, `vueltas`, `busquedas` (páginas por fuente),
  `consultas_posts` y `credito_usd` (parte estimada del crédito de sus consultas). El registro público dice solo
  cuántos enfocados iban en 0. Si la gravedad no se puede leer, la pasada reparte como antes.
- **Por cliente** (detalle del cliente): hoy sin lote → completa con sus perfiles primero; con lote → `enfoque=pedido`
  solo para sus perfiles bajo la meta. Los perfiles pedidos van en `panel_ajustes.busqueda_pedida`; nunca
  identificadores en las entradas del flujo ni en sus registros (v49).
- El servidor lanza `bodega.yml` con `GITHUB_ACCIONES_TOKEN` (token fino del repositorio, solo «Actions»); sin la llave
  el botón no aparece; nunca va al navegador (18 nov). Las búsquedas programadas usan siempre `enfoque=completo` (v45).
- La búsqueda completa de la mañana no cambia por estas reglas (v47, v48).

## 14. Reloj y horarios (hora de Bogotá)

- `bodega.yml`: principal 6:30, respaldos 7:15 y 7:50 (solo si la anterior no corrió), segunda pasada 8:30 y su
  respaldo 9:30. Captura horaria en el minuto 23. Mensajes 10:15. El horario de Bogotá solo programa: no limita países
  (18 nov; reglas de cobertura).
- Desde el 17 nov GitHub retrasa los horarios 8 a 12 h; lo pedido (`workflow_dispatch`) arranca al momento (v51).
- **Reloj** (`reloj.yml`): cadena de relevos con el temporizador del entorno `reloj` (30 min, se crea a mano:
  `docs/ACTIVAR_RELOJ.md`). Pide el siguiente relevo **antes** de lanzar nada; luego la captura horaria
  (`toca_captura`) o, entre 6:30 a. m. y 7:00 p. m., la búsqueda diaria si hoy no corrió (`toca_diaria`) (v51).
  Un horario que terminó en verde sin ninguna búsqueda registrada hoy llegó fuera de su ventana y no buscó: no cuenta
  (2 dic). Para el Vigía, una Bodega verde de menos de 15 minutos tampoco es una búsqueda. La
  primera que piden el Reloj y el vigía de la captura va con `pasada=reintento`: no repite una ya terminada.
- **Segunda pasada por el Reloj** (P-18.1, 29 nov; el 28 nov el horario de las 8:30 llegó a las 16:11): entre las
  8:30 a. m. y las 12:00 (más tarde terminaría pasadas las 2 p. m., con los mensajes de la mañana ya enviados), si hoy
  terminó exactamente 1 búsqueda diaria, no hay una Bodega ni una captura en marcha o en cola y hoy
  no se intentó ya una segunda (`toca_segunda`: sin contar la primera pasada, una corrida creada desde las 8:30 que
  empezó y fue pedida, o un horario que terminó mal tras 15 min o más; uno que falla antes no llegó a buscar). Como mucho 3 pedidas si GitHub la
  cancela en la cola; en ese relevo no se pide la captura. La pide con `bodega.yml -f pasada=segunda`, y «Decidir»
  aplica la misma regla que el horario (`hace_falta_pasada`). Es la misma corrida que la de las 8:30: completa el
  mismo lote del día y respeta el tope diario de Apify ya reservado (nada en la Bodega depende del evento).
- **Segunda pasada enfocada** (P-21.15, 30 nov, decisión de Oscar): la segunda pasada (la que pide el Reloj, con
  `-f pasada=segunda -f enfoque=faltantes`, y la de los horarios de las 8:30/9:30, `arranque.enfoque_de`) busca **solo
  para quienes siguen bajo su meta** (`enfoque=faltantes`, v45/v47 y P-21.10: solo sus cargos, lugares e idiomas, y en
  esa pasada solo ellos reciben algo nuevo; el lote del día y lo ya entregado no se repiten). Si nadie sigue bajo su
  meta y la entrega de hoy quedó confirmada en Supabase sin pendientes (`arranque.registro_al_dia`; si no, corre
  igual para reintentarlo), «Decidir» no la hace (`panel.ejecutor --faltan-hoy` da `bajo_meta=0`: termina en verde, sin buscar ni avisar, y
  el Reloj no la vuelve a pedir); si no se puede saber, busca, salvo que todos los cargos hayan cumplido (P-21.16). La primera (6:30), el reintento tras una avería y lo
  pedido a mano siguen con su enfoque de siempre. Con `--ref ultima-buena` la segunda también va enfocada (esa
  versión acepta `enfoque` desde v45). Una segunda enfocada no mueve `ultima-buena`. En el panel, lo que
  pide el Reloj (usuario `github-actions[bot]`) ya no sale como «última pedida a mano».
- **Segunda pasada por persona** (P-21.16, 30 nov): «meta cumplida» del registro de entregas es **por cargo** y no ve
  a una persona bajo su meta dentro de un cargo que cumple en total. Por eso ya no frena la segunda: el Reloj la pide
  aunque todos los cargos cumplan (`toca_segunda`, sin `falta_completar`) y «Decidir» la deja correr con
  `cargos_cumplidos=true` (todos los cargos cumplieron y la entrega quedó confirmada). Entonces
  busca **solo si alguna persona activa sigue bajo su meta** según `panel.ejecutor --faltan-hoy` (`faltan_hoy`: la
  misma regla que «Buscar ahora → Solo los que van bajos»; la Comunidad no cuenta); con `bajo_meta=0` o si no se puede
  saber (`bajo_meta=?`, p. ej. modo heredado sin versión del panel) no busca y termina en verde, como antes, y el
  Reloj no la vuelve a pedir (cuenta como intento). Si algún cargo quedó corto, todo sigue como en la P-21.15 (sin
  saberlo, busca). Un `bodega.yml` anterior (`ultima-buena`, sin `--enfoque`) decide por cargo, como antes.
- **Horarios tardíos sin daño** (P-18.1): la primera (6:30 y respaldos) solo trabaja si hoy no terminó ninguna y entre
  las 6:30 a. m. y las 7:00 p. m.; la segunda y su respaldo, solo entre las 8:30 y las 12:00 y con menos de dos hechas.
  A mano («Buscar ahora», `pasada=manual` o vacía) trabaja siempre. Desde la P-18.2 un horario **no trabaja si hoy ya
  terminó en rojo** una Bodega de la rama principal o de la versión anterior («Decidir» lo mira con `gh run list`,
  permiso `actions: read`; si no puede leer la lista, decide como antes): tras un rojo, el siguiente intento lo decide el
  Reloj (ver «Volver a la última versión buena») o «Buscar ahora». Así un respaldo que esperaba en la cola `publicar`
  no repite el código que acaba de fallar.
- **Volver a la última versión buena** (P-18.2, 29 nov, aprobado por Oscar: degradación elegante). Cada búsqueda
  diaria **completa** (`modo=diario`, `enfoque=completo`, no de prueba) que termina COMPLETA o CORTA en la rama principal
  mueve la etiqueta git **`ultima-buena`** a su commit (paso «Marcar la última versión buena» de `bodega.yml`, con el
  `GITHUB_TOKEN` y el `contents: write` de siempre; va después de la comprobación, así que una AVERÍA no marca). Se
  eligió una etiqueta y no un archivo en `publicado` porque la Bodega se puede pedir directamente con
  `--ref ultima-buena` (flujo y código de la misma versión, sin mezclar) y porque `publicado` se publica antes de la
  comprobación. Si hoy una búsqueda terminó en rojo (`failure`, `timed_out` o `startup_failure`) con un commit distinto
  de la marca, el **siguiente intento del día** va con `--ref ultima-buena`: la segunda pasada que pide el Reloj (si la
  que falló registró su búsqueda) o **un reintento** que el Reloj pide una sola vez entre las 6:30 a. m. y las 7:00 p. m.
  si hoy no terminó ninguna y la única que llegó a buscar es la fallida (`toca_reintento`, `pasada=reintento`, que la
  Bodega decide con la regla de la primera). **Tras un rojo siempre hay exactamente un reintento** ese día: con el mismo commit que la marca, sin marca o sin saber qué commit falló, va con la rama principal (fallo pasajero: un portal caído, un tropiezo de GitHub o de Supabase). Máximo **2 búsquedas diarias** al día, nunca una tercera. Si el
  reintento o la segunda también fallan, no hay más intentos ese día: el Reloj no pide nada (`_reintentada`) y los
  horarios no trabajan tras un rojo (`hoy_en_rojo`). «Buscar ahora» sigue
  usando la rama principal. Las corridas con la versión anterior salen en GitHub con la etiqueta como rama y cuentan
  como la búsqueda de hoy (`con_version_anterior`, también por el commit de la marca). Si GitHub no deja mover la
  etiqueta (puede negarse con este token cuando entre los dos commits cambió un flujo), se borra y se crea de nuevo; si
  la creación fallara, el registro lo dice y no hay versión a la que volver hasta la próxima búsqueda buena.
  **Salvaguarda de esquema:** no se vuelve atrás si entre la marca y la rama principal de hoy cambió algo en
  `supabase/migraciones/` (lo que aplica «Preparar Supabase») o en `buscador/estado_privado.py` (formato del estado
  privado), o si no se pudo comparar: un código viejo contra una base nueva puede dañar datos. Entonces el intento va con
  la rama principal, como hasta ahora, y el relevo lo avisa en su registro (`version_para_reintento`). Por eso las
  entradas `modo`, `prueba` y `pasada` de `bodega.yml` y sus opciones no se quitan ni se renombran.
  **Preparar con la versión anterior** (P-23.2, 3 dic: el reintento del 3 dic falló en 49 s porque `buscador/preparar.py`
  solo aceptaba `refs/heads/main`). En Actions, «Preparar Supabase» acepta `GITHUB_REF` = `refs/heads/main` (como siempre)
  o `refs/tags/ultima-buena`; cualquier otra rama o etiqueta sigue rechazada. Con la etiqueta **no aplica migraciones
  ni crea respaldo**: solo comprueba que las instaladas en la base son exactamente las de esa versión (historial y
  marca `instalacion_automatica`) y sigue con la validación y la inicialización de siempre; si falta o sobra alguna, se
  detiene con un error claro y no busca (sin `SUPABASE_DB_URL`, compara la marca por REST). Con la etiqueta tampoco
  instala (`modo=instalar`). **Solo vale cuando `ultima-buena` apunte a un commit que ya tenga este arreglo**, es decir,
  desde la próxima búsqueda buena tras fusionarlo: hasta entonces la etiqueta apunta a un código que rechaza el
  reintento con la versión anterior (lo que pasó el 3 dic). Los demás pasos de `bodega.yml` que miran la rama ya admiten
  la etiqueta: «Decidir» solo usa la rama con un horario (el reintento llega sin horario), «Decir si corre con la versión
  anterior» la espera, y «Marcar la última versión buena» no marca fuera de la rama principal (aviso, sin rojo). Si el
  reintento también falla, el aviso es el de siempre: el Vigía avisa «Bodega nocturna terminó en rojo» porque ninguna
  Bodega pedida de la rama principal terminó bien después del primer rojo (y el ping `/fail` si hay
  `AVISO_NOCTURNA_URL`); no hay una plantilla propia para el doble fallo.
  **Registro y aviso:** la corrida con la versión anterior dice en su resumen «Corrió con la versión anterior <commit
  corto>» y la razón (texto fijo). El Vigía de avisos lo dice en su issue con la plantilla `version_anterior`: «La Bodega
  volvió a la versión anterior porque la nueva falló; el cliente sigue recibiendo vacantes. Paso: Hace falta que un
  desarrollador revise el último cambio.» El rojo de la versión nueva se sigue avisando aparte. Para que el mecanismo
  no se rompa en silencio, el Vigía avisa con la plantilla `marca_parada` («La Bodega no está guardando su última
  versión buena…», paso: llamar a un desarrollador) si `ultima-buena` no existe o no es el commit de ninguna Bodega que
  terminó bien en los últimos 7 días, habiendo Bodegas en verde en esos días (lee las Bodegas y la etiqueta por la API,
  con su permiso de siempre).
- **Borradores y copia semanal por el Reloj** (P-18.1, `toca_flujo`, la misma regla del Vigía de avisos): el respaldo
  de borradores (`mensajes.yml`) una vez al día desde las 10:15 a. m. si hoy no corrió y no hay una Bodega en marcha
  (`toca_mensajes`); la copia semanal (`respaldo.yml`) el **lunes** desde las 6:00 a. m. si en 7 días no corrió ni está en
  marcha o en cola, y su cola `publicar` está libre (`toca_respaldo`): su horario del domingo a las 5:41 llega hasta
  ~12 h tarde (17:41) pero nunca el lunes, así que no sale doble (se guardan solo las 2 últimas). Si sus listas no se pueden leer, no se piden. Sin permisos nuevos.
- Seguros: sin temporizador (espera < 20 min) no sigue; de los relevos vivos solo sigue el de número más alto; una
  búsqueda que se cortó a medias **no** se repite sola, y una en rojo tiene exactamente un reintento («Volver a la
  última versión buena»); una que GitHub quitó de la cola se pide como mucho 3 veces al día; no usa el grupo
  `publicar`; solo lee fechas, estados, commits y nombres de archivos cambiados, sin datos de clientes ni claves (v51).
- El vigía de la captura horaria usa la misma `toca_diaria` desde las 7:00 a. m., una vez al día. Si la cadena se corta,
  la reanudan el horario propio del Reloj y cualquier búsqueda real (`hace_falta_revivir`). Una corrida de prueba en la
  rama principal cuenta como «ya corrió»: las pruebas se lanzan desde otra rama (v51).
- La captura horaria no consume Apify ni crea entregas, salvo cuando la configuración cambió después del lote del día
  (v2, v43). Sí completa por persona (lote, reutilización, rescate, posts), pero antes de las 9:00 sin lote del día no
  asigna nada (P-24.9, §6).
- **Vigía de avisos** (`vigia.yml`, P-13.1, 28 nov): el Reloj lo pide una vez al día desde las 10:30 a. m.
  (`toca_vigia`, como mucho 3 veces si GitHub lo cancela); un horario a las 10:40 es su respaldo. Solo lee: corridas de
  Bodega, Captura, Reloj y Copia semanal; base contra 500 MB y copias contra 1 GB (80 % aviso, 95 % urgente); archivo
  más grande de `publicado` contra 100 MB; 30 días sin commits en `main`; `datos/caducidades.yaml` (180 días antes
  para soporte, 30 para claves). Avisa en un solo issue abierto «Atención: Adaptia» (etiqueta `vigia`, permiso
  `issues: write` solo en vigia.yml): lo abre o comenta si hay avisos nuevos y lo cierra cuando todo vuelve a estar en
  orden. **Menciones solo en URGENTES (Oscar, 24 dic, P-24.2; reemplaza «mencionando en cada apertura y comentario»):**
  la variable `AVISO_GITHUB_USUARIO` (sin ella, sin mención) solo se menciona si hay un aviso URGENTE: al abrir, si
  alguno de los avisos es urgente; al comentar, si entra un urgente nuevo. Un issue que se abre sin urgentes va sin
  mención (así nadie queda suscrito a él). Solo se comenta cuando ENTRA un aviso que no estaba (la firma guarda un
  sha256 corto por aviso, sin cifras); si solo DESAPARECEN avisos, no se comenta. «Todo en orden» cierra el issue SIN
  comentario. Si GitHub no deja
  abrir o comentar, la corrida queda en rojo. El texto es de lista blanca: frases fijas de 1 paso, cifras y fechas, nunca datos
  de clientes ni claves. No reintenta ni arregla nada: una Bodega en rojo sigue sin repetirse sola.
- **Vigía según el plan y huecos sin aviso** (P-18.6, 29 nov):
  - Los límites siguen la variable de repositorio `SUPABASE_PLAN` (`free` por defecto o si falta o es desconocida:
    los más bajos; `pro`), en `inventario.PLANES`, que usan el Vigía y el inventario. **Free:** base 500 MB y Storage
    1 GB. **Pro:** disco de 8 GB por proyecto (crece solo; se cobra lo que pase de 8 GB, USD 0,125/GB al mes) y
    100 GB de Storage (se cobra el exceso, USD 0,0213/GB); con el tope de gasto («Spend Cap») activado, en vez de
    cobrar se avisa y se limita. Fuentes, consultadas el 29 nov 2026:
    https://supabase.com/docs/guides/platform/database-size,
    https://supabase.com/docs/guides/platform/manage-your-usage/disk-size,
    https://supabase.com/docs/guides/platform/manage-your-usage/storage-size y
    https://supabase.com/docs/guides/platform/cost-control. Los avisos de Pro (`base_pro`, `storage_pro`) dicen el
    límite real y «empieza a cobrar el exceso»; los umbrales siguen en 80 % y 95 %.
  - El Reloj pide el Vigía a cualquier hora si en 48 h no terminó bien ninguno en la rama principal
    (`arranque.vigia_atrasado`, hasta 3 veces al día, nunca con uno en marcha) y deja un aviso en su registro; si no
    puede leer la lista o pedirlo, también lo anota. Si el Vigía no logra abrir ni comentar el issue termina en rojo:
    GitHub manda el correo «Run failed» de sus horarios a quien activó el flujo por última vez (en el traspaso, Andrés).
  - Fuente en cero o con error (`de_fuentes`, P-18.6 y P-21.33): lee el reporte público de la Bodega completa
    `datos/salud_bodega_completa.json` (si aún no existe, `datos/salud_bodega.json`). Cada búsqueda completa cuenta una
    vez por `ejecucion_id` y como mucho una por día (`fecha`: si ese día hubo dos, cuenta la primera que vio el Vigía);
    no cuentan capturas, búsquedas profundas, «Buscar ahora» para quien falta ni AVERÍAs. Por fuente: una fuente
    APAGADA a propósito (`omitida: "sin presupuesto"`, su presupuesto en 0 en `config.yaml`) se olvida: sus cuentas
    vuelven a 0 y su aviso se cierra (P-24.2); cualquier otra `omitida` (p. ej. Apify «presupuesto agotado», sin
    crédito) o `busquedas` 0 dejan las cuentas igual; con avisos > 0 las dos vuelven a cero (aunque luego la
    bloquearan); con 0 avisos y `error`, `bloqueada`, bloqueos anotados (`descartadas.bloqueos` > 0, P-24.2: así
    Jobgether contaba sus 403/429) o todas sus peticiones fallidas (`busquedas`/`fallidas`, `consultas`/
    `consultas_fallidas`, `tableros`/`fallidos`, `sitemaps`/`sitemaps_fallidos`) suma un error; con 0 avisos sin error
    suma un cero y borra los errores. Aviso «en cero» a 3 seguidas (`fuente_cero`) y «dio error o quedó bloqueada» a 2
    seguidas (`fuente_error`; si avisa por error no avisa también por cero). Se vigilan aparte, con el nombre entre
    paréntesis, cada sistema de `por_sistema` de «Portales de empresas» (error: 0 leídos y fallidos > 0; cero: 0 avisos
    con al menos 3 leídos) y el `barrido_remoto` de Computrabajo y de Bumeran y hermanos (error: todas las peticiones o
    páginas fallidas; cero: 0 avisos). ZonaJobs no se nombra aparte (diría el país de un cliente en un issue público).
    El Vigía lee una vez al día el último reporte. La cuenta vive en la caché de Actions (`vigia-fuentes.json`: nombres y cifras). El nombre solo sale si es un
    texto escrito entre comillas en `buscador/` (`fuentes_fijas`), o uno de ellos con «(barrido remoto)» o un sistema de
    `ats.SISTEMAS` entre paréntesis (`vigilado`), y encaja en un patrón corto; el aviso no es urgente.
  - Caducidades nuevas: la clave antigua `service_role` de Supabase (retiro «a principios de 2027», sin día exacto,
    https://supabase.com/docs/guides/api/api-keys: se toma el 2027-01-01) solo avisa si `SUPABASE_SECRET_KEY` no es
    una `sb_secret_…` (`si: clave_supabase_antigua`; se mira el principio, nunca se imprime), y
    `GITHUB_ACCIONES_TOKEN` el 2027-12-02 (Andrés la crea el 2 dic 2026 con caducidad de un año; GitHub además revoca
    un token sin uso en un año). Una línea con un valor que su plantilla no usa sale como la genérica.
  - El egress de Supabase no se mide (haría falta una clave nueva de la cuenta): `docs/SI_ALGO_FALLA.md#egress` dice
    dónde mirarlo (Free 5 GB, Pro 250 GB al mes).

## 15. Panel

- Privado para el operador; los clientes no entran. Sin autenticación configurada el servidor real queda cerrado;
  `--demo` usa datos ficticios y no toca Supabase (v6).
- **«Aplicar cambios»:** guarda y deja vigente la configuración desde **hoy** en Bogotá; la próxima búsqueda la usa, lo
  entregado no cambia y una búsqueda en curso relee la versión más nueva antes de asignar y no se cae. Si no se puede
  publicar, los cambios quedan guardados y el panel dice por qué (v43, v49).
- Sesión con cookie de acceso de 1 h y de renovación de 30 días (httponly, secure, samesite strict) hasta «Cerrar
  sesión» (v31).
- «Cobertura por persona» solo con lo medido, con «Qué hacer» por persona; nada se aplica solo (v37, v44). Un día
  cuenta como logrado con al menos el umbral de aviso (`cobertura.aviso_bajo`, **10**; antes 5): «cubierto», «Días
  con 10», «3 o más días seguidos…», la causa y «Cobertura limitada» usan esa cifra (P-11.3). **Con la meta del perfil
  si es menor** (min(meta, 10), P-11.3b): quien tiene meta propia baja sale «cubierto» al cumplirla. La Comunidad
  usa min(su meta, 5) (`cobertura.comunidad_bajo`; opción A de Oscar, 29 nov; no sube con el rescate, P-20.5), aquí y en todas las prioridades (doble turno,
  orden de comprobación, cola por necesidad, «Por confirmar»): recibe lo que sobra y no compite con los clientes que
  van cortos; cada fila trae su `umbral` y el panel muestra «hoy / su umbral». El conteo `perfiles_bajo_minimo` del
  resumen del panel también. El del reporte de la Bodega (`entrega.roles`, público solo como total) se llama
  **`perfiles_bajo_rescate`** (P-11.3b; antes `perfiles_bajo_minimo`, que los lectores siguen aceptando en reportes
  guardados) y sigue con el umbral del rescate pagado, porque decide el refuerzo.
- **Huecos por país** (decisiones del cliente, 27 nov; sección 8.1), bajo «Cobertura por persona»: (1) puede haber
  clientes en cualquier país, sin lista de países prioritarios; (2) hueco = un perfil que recibe menos del umbral de aviso (**10**, la meta; decisión de Oscar del 28 nov,
  antes 5; o su meta si es menor, y min(su meta, 5) para la Comunidad, P-11.3b), sin
  porcentajes ni días de gracia; (3) la fuente nueva se añade el mismo día, semiautomática (skill `nueva-fuente` + PR
  revisado, nunca se activa sola); (4) el cliente no ve avisos de cobertura, solo el operador. Al guardar, un país
  nuevo de un perfil (donde vive, o donde acepta híbrido/presencial; la remota no crea país) sin fuente local —solo
  LinkedIn, portales de empresas y Get on Board— avisa «riesgo de quedar bajo 10» sin bloquear (la cifra sale de `cobertura.aviso_bajo`). **Indeed cuenta como fuente local**
  (decisión del 28 nov), con una sola definición para la tabla y para «Cobertura limitada» en la fila de la persona: un
  país con Indeed no sale en riesgo ni dice «Cobertura limitada». El reparto de turnos de v40 no cambia (ahí Indeed no
  cuenta como fuente propia). Tras la búsqueda, un perfil bajo el umbral de aviso cuya causa medida es la falta de vacantes en las
  fuentes (no su cargo, enlaces por comprobar, listas sin recibir ni un ajuste del perfil) marca «hueco». La tabla
  decide con el código estable `causa_codigo` de `cobertura()`, nunca con el texto que lee el operador: es hueco con
  `pocas_en_fuentes` u `otro_pais` (todas las del cargo son de oficina en otro país); no con `sin_vacantes_cargo`,
  `listas_sin_recibir`, `por_comprobar` ni `ajuste_perfil`. El «Copiar pedido de fuente nueva» lleva solo país,
  idiomas, familias y modalidades. Nada de esto va a mensajes, logs de Actions, `publicado` ni `reportes/`: solo panel
  y su API autenticada. Guía: `docs/PANEL_CONTROL.md` §3b.
- **«Para que le lleguen más»** (P-19.2, decisión de Oscar del 29 nov), en la fila de la persona en «Cobertura por
  persona»: el panel **propone** ampliar el cargo; nunca añade nada solo. Sin IA: solo el mapa de cargos.
  - **Cuándo:** la persona está «pendiente», su `causa_codigo` es de mercado (`pocas_en_fuentes` o
    `sin_vacantes_cargo`) y recibió menos de su meta (mínimo 5) en **3 o más de sus últimos 7 días** medidos. Con
    otra causa (listas sin recibir, enlaces por comprobar, ajuste del perfil, oficina en otro país) no se propone.
  - **Qué términos:** los del mapa que el cargo aún no tiene: «similares» de su familia (van a similares), «cercanos»
    de su familia y títulos exactos de las familias vecinas que ya listan a su familia como cercana (van a cercanos).
    Sin lo que ya usa (sus términos y los nombres en español que usa solos), sin portugués, sin lo que choca con un
    excluido y sin títulos de una sola palabra.
  - **Cuántas más:** con la misma regla `grado` de la selección (los cercanos, solo con grado cercano) y `evaluar`
    (lugar, idioma, plazo de 30 días), sin enlaces rechazados: «+N» son las vacantes de la bodega (catálogo activo y
    ya entregadas) que le servirían y nunca recibió, y «al día» las que le sirven repartidas en los 30 días. Ordenado
    por ganancia, como mucho 8 y nada con 0.
  - **El botón «Añadir al cargo»** escribe el término en similares o cercanos del cargo, como si el operador lo
    escribiera, y aplica los cambios (si hay otros sin aplicar, pide aplicarlos o deshacerlos antes). Vale para todos
    los perfiles de ese cargo; se deshace editando el cargo. La selección no cambia hasta que el operador lo pulsa.
  - **Techo del mercado** (P-19.4): `cobertura()` añade a la fila `techo` = `{por_dia, dias: 7, meta}` (y `nuevas_dia`
    a cada término): las vacantes del cargo publicadas en los últimos 7 días (fecha confirmada, enlace no rechazado)
    que pasan `evaluar` (lugar, idioma, plazo), entre 7, hayan sido entregadas o no. Solo informa; ninguna regla de
    selección cambia. Se calcula con la misma condición que «Para que le lleguen más» (`debe_ampliar`).
  - Solo en el panel y su API autenticada: nada al cliente, a logs de Actions, `publicado` ni `reportes/`.
- Ficha de la vacante con la descripción en bloques, nunca como HTML; la descripción que falta se trae una vez de la
  ficha original solo de dominios de la lista fija (1 MB, 12 s) (v29). `**negritas**` de LinkedIn se pintan como texto
  (v34).
- Vista previa del perfil con `ultimos_30` y `por_dia` (v35).
- CSV con las columnas del contrato v1; `/api/base.csv` añade `numero` al final (v48). **Completo (P-24.5):** además de
  las filas de `ofertas`, las vacantes formales asignadas que no están ahí (por ejemplo las rescatadas) entran con su
  fila armada EN MEMORIA desde `catalogo_vacantes` (`entrega.filas_de`, mismas columnas; nunca se escribe en
  `ofertas`). Lo que queda fuera se cuenta por motivo también en el general (posts, país sin confirmar o descartada,
  sin enlace comprobado) y el panel lo deja a la vista hasta la siguiente descarga. **«Todos los enlaces»**
  (`/api/enlaces.csv`): archivo aparte con título, empresa, enlace y estado de todo lo asignado, con los posts y las
  dudosas marcadas; el CSV del contrato no cambia de columnas (se sube a otra plataforma).

## 16. Datos de la vacante y tablas

- **`ofertas` (v1):** columnas y valores del contrato v1; una fila por vacante reconocida con `vacante_id` y
  `enlaces_alternativos`; las copias antiguas en `ofertas_enlaces_historicos`. Nunca se sobrescribe; lo que el aviso no
  dice queda vacío (ni la moneda de un «$» solo, ni la modalidad). Sus columnas no cambian (v1, v5).
- **Catálogo (`catalogo_vacantes`, v2):** aditivo; publicación, detección y última vista por separado; nunca usar
  actualización como publicación; `active`/`closed`/`archived`; no se borra el histórico (v2). Campos del mundo:
  `paises_mundo`, `alcance_mundial`, `zona_utc` (v23); `franja_utc` solo en las remotas cuya franja horaria abre (P-16.5,
  sin migración: va dentro de `datos`); `requisito_ingles` (v7); `numero` fijo y único (SQL 020, v48).
- **`entregas_diarias`:** un lote por fecha; no se sobrescribe una selección confirmada; seleccionada ≠ enviada (v2).
- **Identidad:** por URL compartida o contenido sustancialmente igual; títulos iguales sin evidencia no bastan; las
  fusiones conservan enlaces e IDs; lo ambiguo se conserva y se revisa (v5).
- Un futuro bot debe consultar el catálogo con comprobación vigente, no el `status=active` inmutable de `ofertas` (v3).

## 17. Supabase y migraciones

- **No se modifica SQL ya registrado:** se añade una migración nueva (también a `ENSAYABLES` y a
  `pruebas/test_migraciones.py`). Migraciones actuales: 002 a 027 (v2–v48; 022 = tabla privada `estado_trabajo`, 27 nov;
  025 = tabla privada `reclutadores`, P-20.3, 29 nov; 026 = columna opcional `panel_asignaciones.resumen` y las
  funciones `huella_descripcion` y `panel_guardar_resumenes`, solo `service_role`, P-21.34, 1 dic; 027 = índice
  `catalogo_tipo_id`, P-24.8, 24 dic).
- **Lectura de posts al asignar (SQL 027, P-24.8, 24 dic):** «completar con posts» lee los posts activos de la ventana
  por páginas ordenadas por `id`. Sin índice para `datos->>'tipo'` recorría todo el catálogo y, en 13 de 42 búsquedas
  (4-24 dic), Supabase la cortaba a los ~8 s (`[aviso] ejecutor:334: ErrorRepositorio`): ese día nadie recibía posts.
  027 añade el índice de expresión `catalogo_vacantes((datos->>'tipo'), id)` (no parcial: los valores llegan como
  parámetros de PostgREST; `pruebas/probar_posts_indice.py` comprueba el plan en PostgreSQL, también genérico). Un
  error de la API guarda en `ErrorRepositorio.codigo` el estado HTTP y el código de PostgreSQL (p. ej.
  `HTTP 500 57014`, nunca el mensaje) y el fallo de posts lo deja en el registro (`[aviso] ejecutor:334 HTTP 500 57014: …`). La salud de
  la Bodega lleva la cifra `posts_fallidos` (1 = falló, 0 = leyó bien; sin la cifra, no intentó posts), que el
  ejecutor añade a los archivos de salud de su pasada tras asignar (`publicar.anotar_salud`); se publica (lista
  blanca) y el Vigía avisa (`posts_fallidos`, no urgente) con 2 búsquedas completas seguidas (cuenta en la memoria de
  fuentes); guía en [SI_ALGO_FALLA.md](SI_ALGO_FALLA.md#posts-sin-leer). Sin SQL 027 aplicada todo funciona como antes.
- **Resumen por asignación (SQL 026, P-21.34):** cada asignación guarda lo que el panel lee de la descripción para
  mostrarla en «Vacantes» (etiquetas, avisos de funciones, inglés exigido, tipo de contrato y largo) con la huella de la
  descripción, del título, del cargo y de las reglas. El panel lee las asignaciones sin `description_full` y usa el
  resumen solo si todas las huellas siguen iguales, la vacante no es un post y ni el perfil guardado ni el vigente
  tienen restricciones (que buscan en el texto); si no, lee la descripción y calcula como siempre, y guarda el resumen
  nuevo en segundo plano. El resultado es el mismo con o sin resumen. La búsqueda guarda los del día al terminar cada
  pasada. Sin SQL 026 aplicada, el panel y la búsqueda funcionan como antes. «Preparar Supabase» la aplica sola al
  fusionarse (cambio en `supabase/`); también vale para el traspaso (la transferencia del proyecto no cambia la base).
- «Preparar Supabase» sube respaldo cifrado antes de aplicar SQL, registra hashes en `adaptia_migraciones` y activa por
  marca privada; no pedir copiar SQL a mano ni variables manuales. `SUPABASE_DB_URL` y `SUPABASE_BACKUP_KEY` se configuran
  una vez como Secrets; la clave administrativa solo prepara, nunca va a fuentes, navegador ni logs.
- Los cortes contienen **las tablas de `respaldo.TABLAS` y tres secuencias** (`respaldo.SECUENCIAS`) (v16, v48);
  desde SQL 025 también `reclutadores` (P-20.3).
- Estado operativo: SQL 003 + `ESTADO_SUPABASE_ACTIVO=true`; no asumir que está desplegado; no volver al contador local
  en silencio ni vaciar reservas o colas para resolver errores. Catálogo/horario: SQL 002 + `CAPTURA_HORARIA_ACTIVA=true`
  (v2; `docs/CONTRATO_ESTADO_OPERATIVO.md`).
- No se modifica el estado histórico v1 (`ofertas` y sus snapshots) (v4). El horario consulta la marca privada de
  activación aunque no exista la variable antigua (instalación automática).
- Activar requiere migración y variable: no afirmar que algo está activo porque el código existe; acreditarlo con su
  ejecución (v2).
- `python -m pruebas.probar_migraciones` solo en PostgreSQL aislado.
- Limpiezas de `ofertas` solo con su flujo manual (huella + `BORRAR` + copia cifrada); `entregas_diarias` y
  `panel_asignaciones` no se tocan (v12, v13). El objetivo de v13 (borrar lo de fuera de LATAM y España) deja de
  valer: una vacante que sirve a algún perfil no se borra por su país; solo por idioma distinto de español o inglés
  (decisión 27 nov). Fuera de eso, la limpieza de 30 días solo afecta al buscador activo:
  no se borran ofertas de Supabase (cobertura).
- La entrega sube a `ofertas` sin sobrescribir (un `external_id` repetido se ignora); hay cola de reintentos a
  Supabase; `--prueba` no marca entregadas ni sube (v1; reglas de integridad).
- SQL 010 y 011 recorren el grafo de identidades solo desde `ofertas` y referencias explícitas; comprobar instalación
  y la captura posterior antes de afirmar una recuperación (v5).
- **La reconciliación va por lotes (SQL 021, 27 nov):** la API llama de a 5.000 referencias explícitas y luego de a 500
  ofertas; cada lote es una transacción corta e idempotente. Si Supabase lo corta (57014), se repite el mismo tramo
  con la mitad de filas tras 20/40/60/80 s, hasta 4 reintentos por reconciliación (mínimo 25 ofertas o 500 referencias;
  1 dic, Bodega 46581120502); si sigue cortándose es AVERÍA. Así ninguna llamada crece con el catálogo ni con las
  ofertas. Mismas reglas de identidad, rechazos y archivo que 011,
  pero un rechazo en un lote deja confirmados los lotes anteriores (la corrida sigue en AVERÍA y repetir es seguro);
  `reconciliar_ofertas()` sigue existiendo para el instalador y el diagnóstico (todo en una transacción).
- **Dónde viven los respaldos (27 nov, decisiones de Oscar: opción B y plan gratuito).** Todas las copias cifradas de
  la base van al bucket **privado** `respaldos` de Supabase Storage (`buscador/almacen_respaldos.py`), no como
  artefacto público de Actions. Como el plan gratuito admite 50 MB por archivo y 1 GB en total, cada copia se parte en
  trozos de 40 MiB con un `manifiesto.json` (tamaño y sha256); se comprueba bajando cada trozo y, si la subida falla,
  el job falla. Si el bucket existe y es público, no se sube nada. Un tipo por carpeta, con su retención:

  | Tipo (carpeta) | Lo crea | Proyecto | Se conservan |
  |---|---|---|---|
  | `semanal/` | `respaldo.yml` (domingos) | el mismo | los **8 últimos** válidos con `SUPABASE_PLAN=pro`; **2** en el plan gratuito (P-21.28, Oscar, 1 dic) |
  | `instalacion/` | acción «Preparar Supabase», solo antes de aplicar una migración | el mismo | el **último** válido |
  | `antes-de-limpiar/` | `limpiar_fuera_objetivo.yml` | el mismo | todos (no se borran solos) |
  | `traspaso/` | `traspaso.yml` | el de **DESTINO** | todos (no se borran solos) |

  Nunca se borra el último válido de ningún tipo, ni una subida a medias de hoy o de ayer (puede estar en curso).
  **«Preparar Supabase»:** si no hay migración pendiente no hay copia y Storage ni se consulta; si la hay y su copia no
  se puede guardar, la migración NO se aplica y la captura falla. **Traspaso:** la copia va al destino porque es el
  proyecto que queda en uso (el antiguo se borra semanas después, `docs/ENTREGA_AL_CLIENTE.md`) y porque, tras cambiar
  los secretos, se lista y se baja con los de siempre; exige `SUPABASE_SECRET_KEY_DESTINO` y se guarda antes de
  restaurar: si no se puede guardar, no se toca el destino ni se marca el origen. Si el bucket más una copia nueva
  pasaría del 80 % de la cuota del plan (1 GB gratuito, 100 GB en Pro), el resumen avisa: decidir entre Pro o menos
  copias. Mientras no se confirme en real la subida de un tipo, su artefacto sigue como red de seguridad de **1 día**.
  Confirmadas en real y sin artefacto (P-21.28, 1 dic): `semanal/` (27 y 29 nov) e `instalacion/` (28 nov ×2 y 30 nov).
  Siguen con artefacto de 1 día, hasta su primera corrida real: `traspaso/` y `antes-de-limpiar/`.
- El arranque importa un corte coherente; un respaldo previo a cambios no equivale a copias periódicas (domingos,
  `respaldo.yml`). El traspaso (`traspaso.yml`) va a un destino vacío y propio, exige tablas, memoria, colas y reservas
  (no solo cambiar secretos) y el origen trasladado deja de capturar (`docs/ENTREGA_AL_CLIENTE.md`).
- `publicar.py` conserva `datos/salud.json` y `trabajo/` en la rama `publicado` para la siguiente captura, sin borrar
  inventario, colas ni reservas. Las notas antiguas de instalación pendiente no prueban el estado actual.
- **Qué se publica (27 nov, auditoría de exposición; decisión de Oscar: Supabase).** La rama `publicado` y los
  artefactos `estado-*` son públicos: solo llevan cifras agregadas (totales del día, por fuente, por idioma, por
  familia del mapa y país, y `resultado` COMPLETA/CORTA/AVERÍA). Nada por cargo ni por perfil: ni nombres ni IDs de
  cargo, ni metas, ni países por cargo, ni la lista de vacantes elegidas o entregadas. Ese detalle vive en la tabla
  privada `estado_trabajo` (SQL 022, solo `service_role`), que escribe y lee `buscador/estado_privado.py`: `guardar`
  antes de publicar y de subir el artefacto (también si la corrida falló, en el grupo `fallida`, que nadie lee) y
  `traer` después de clonar `publicado` y solo si la pasada trabaja (lo que lee el arranque para decidir está en la
  rama). La marca `trabajo/estado_privado.json` dice que el estado está en Supabase; si existe y Supabase no lo
  devuelve completo, la corrida se detiene antes de buscar (nunca sigue con el estado vacío). Los pasos del
  mismo trabajo que necesitan el detalle (la validación) leen la copia completa de `privado/estado_trabajo/`, que no
  se publica. El resumen y los avisos de cada corrida de Actions, también públicos, solo muestran totales; el detalle
  por cargo está en el panel. El reporte público es una lista blanca (`CAMPOS_REPORTE`): un campo nuevo no se publica
  hasta clasificarlo. Dentro de cada fuente (`fuentes` y cada ronda de `refuerzos`) también hay lista blanca (28 nov,
  9.6): solo cifras y mensajes fijos del código; nada que diga dónde o con qué se buscó (lugares con ciudad o país e
  idioma, términos de los cargos, países consultados, familias buscadas, ejecuciones de Apify). Ese detalle queda en
  `estado_trabajo`. Lo mismo vale para lo que la bodega imprime en el registro de Actions. La bodega publicada sigue trayendo todas las vacantes, sin decir a qué cargo va cada una.
  Todo se guarda en una sola escritura con su manifiesto; un estado incompleto o de dos corridas no se usa.
- Despliegue del panel: Docker y guía sin proveedor obligatorio (`docs/PANEL_CONTROL.md`).

## 18. Seguridad y lo prohibido

Las «Reglas innegociables» de `CLAUDE.md` son el resumen de esta sección: si una cambia, se cambian las dos.

- **Sin IA en la búsqueda, la afinidad ni el aprendizaje.** La IA solo ayuda a ampliar el mapa leyendo archivos cortos
  (`reportes/`), nunca la bodega completa (v17; reglas de integridad). **Única excepción:** «Revisar con Claude» en
  «Por confirmar» (§11, P-21.30, decisión de Oscar del 1 dic), con la suscripción del cliente.
- **Nada se envía solo** (WhatsApp, correos de clientes) (v10).
- **LinkedIn sin sesión ni cookie de nadie** (`li_at` incluida), ni actores de Apify que la pidan.
- Ninguna clave, ID, correo, teléfono ni dato de clientes en el repositorio, registros de Actions, reportes públicos,
  `trabajo/` ni la rama `publicado`; las claves van en los secretos (v10, v11, v40). La credencial de servicio nunca
  llega al navegador (v6). Tampoco el detalle por cargo (nombre, ID, meta, países, vacantes elegidas): solo cifras
  agregadas (§17, 27 nov).
- Las alertas por correo (Resend) solo llevan cifras por cargo, nunca datos de clientes (v10).
- No se reintroducen la web de Pages/Cloudflare, Excel, el envío automático de WhatsApp ni el seguimiento de
  postulaciones. No se depende del repositorio `ux_job_agent`.
- Ningún PR se fusiona solo, salvo los de Dependabot de versión de parche o menor con las cinco suites de CI
  (`pruebas`, `pruebas-windows`, `panel`, `sql`, `auditoria`) en verde sobre el mismo commit (`dependabot_auto.yml`,
  Oscar, 1 dic). Las mayores y cualquier PR en rojo esperan a una persona. Sin revisión de PR con IA en CI (los flujos de
  revisión de PR con Claude se quitaron el 1 dic).
- CI y Dependabot (Oscar, 24 dic, P-24.3): Dependabot propone **una vez al mes**, en un solo PR por ecosistema (uv, npm y
  actions); las actualizaciones de seguridad siguen llegando aparte. «Pruebas» corre en `push` solo sobre `main` y en cada
  PR (una vez, no dos); `dependabot_auto.yml` lee las cinco suites del `pull_request` sobre el SHA del PR y no cambia.
- No se borra lo entregado, el historial, las reservas ni las colas para «arreglar» un error.
- No abrir datos reales sin autorización; para probar, `--demo`.
- Si falta una decisión, se pregunta antes de inventar una regla.

## 19. Medición

- Reportes públicos solo con conteos, sin datos de clientes: `embudo_idioma` (v50), `embudo[cargo].por_idioma` y
  `verificacion_enlaces.en_la_corrida` (v51). Cifras por persona solo en el resumen privado (v40).
- `python -m buscador.medicion --bodega …` mide sobre una bodega guardada (v49).
- **Entrega por perfil** (P-16.1, 28 nov, autorizado por Oscar): «Diagnóstico» con `medir_entrega` (`buscador/diagnostico_entrega.py`, solo lectura) publica en el resumen, el registro y un artefacto de 1 día cifras por perfil con un **índice anónimo** (P01…, ordenado por lo que recibe, no por cliente) que pasa una lista blanca: lo recibido en 14 días, el embudo de la bodega de hoy, «Por confirmar», la causa y las repeticiones. Desde la P-16.4
  también las «nuevas de hoy» (vistas por primera vez en la última búsqueda y que llegan hasta «no recibida») y la causa
  «mercado_flujo» cuando frena «no recibida»: las candidatas ya le llegaron otros días y las nuevas no alcanzan su meta. Es la única excepción a «cifras por persona solo en privado»: nunca nombres, ids, lugares, cargos ni términos. La meta no sale como cifra, aunque el embudo y la causa de un perfil anónimo permiten acotarla (no identifica a nadie).
- **Repo vivo** (`repo-vivo.yml`, P-18.7, 29 nov): en un repositorio público GitHub desactiva los horarios tras 60 días
  sin actividad (https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows). Esa
  página **no define qué cuenta como «actividad»** ni si un commit hecho con `GITHUB_TOKEN` la cuenta: no está
  verificado y no se afirma. Lo que sí está documentado es que lo hecho con `GITHUB_TOKEN` no lanza otros flujos
  (https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow, «Triggering
  a workflow from a workflow»). Lo razonable (un commit es la actividad más básica de un repositorio) es la apuesta del
  flujo. **Riesgo residual, sin verificar:** el Vigía mide la fecha del último commit de `main`, no el estado real de
  los horarios; si un commit de `GITHUB_TOKEN` no contara como actividad para GitHub, el commit del flujo pondría el
  contador del Vigía a cero y el aviso de los 30/50 días **no** llegaría, aunque GitHub siguiera contando. El aviso solo
  respalda un fallo del propio flujo (en rojo, desactivado o sin permiso de push). Eso lo cubre la P-18.8 (abajo).
  Si se protege `main`, la regla debe permitir el push de `github-actions[bot]` o el flujo queda en rojo.
  - Los días 1 y 15 (8:47 UTC, lejos de la Bodega) y a mano (`workflow_dispatch`): si el último commit de `main` tiene
    **más de 20 días** (`hace_falta_marca`: 20 exactos no; 21 sí; una fecha ilegible sí, por prudencia), cambia SOLO la
    línea `revisado:` de `datos/caducidades.yaml` por la fecha de hoy y hace commit directo a `main` (sin protección) como
    `github-actions[bot]` con el mensaje fijo «Repo vivo: marca de actividad (automático)». Si hay commits recientes no
    hace nada. La línea `revisado:` no la lee el Vigía (`de_caducidades` solo mira `caducidades`), así que moverla no
    oculta ningún aviso: no hace falta un archivo de marca aparte. Si entró otro commit en ese instante, reintenta una
    vez encima de él.
  - Permisos: `contents: read` en el flujo y `contents: write` solo en su único trabajo; concurrencia propia
    (`repo-vivo`, sin cancelar); sin secretos. Con `GITHUB_TOKEN` el commit no lanza «Pruebas» ni ningún otro flujo, y
    no mueve `ultima-buena` (solo la mueve una Bodega buena). Efecto en la P-18.2: `main` queda un commit por delante
    de la etiqueta, solo con ese cambio de fecha (no es esquema); si la Bodega siguiente termina en rojo, el intento va
    con la versión anterior, que tiene el mismo código.
  - Prueba sin riesgo: «Run workflow» con **prueba** marcada (en cualquier rama) calcula y prepara el commit, no hace push.
  - Respaldo del propio horario: el Reloj (`toca_repo_vivo`) pide `repo-vivo.yml` por `workflow_dispatch` si el último
    commit de `main` tiene **más de 25 días**, como mucho una vez al día y sin poner el relevo en rojo. Sin la fecha
    del commit o sin la lista de corridas (o si el flujo aún no existe en `main`) no se pide.
  - **Horarios vivos** (P-18.8, 29 nov): como GitHub no define la «actividad», el Reloj y el Vigía leen el estado REAL de
    todos los flujos (`gh workflow list --all --json path,state`) y reactivan solos los que están en
    `disabled_inactivity`. Verificado en la documentación oficial: `state` toma los valores `active`, `deleted`,
    `disabled_fork`, `disabled_inactivity` y `disabled_manually`
    (https://docs.github.com/en/rest/actions/workflows#list-repository-workflows) y «Enable a workflow»
    (`PUT /repos/{owner}/{repo}/actions/workflows/{workflow_id}/enable`, 204; `workflow_id` puede ser el nombre del
    archivo) (https://docs.github.com/en/rest/actions/workflows#enable-a-workflow). El permiso lo da la tabla de
    GitHub (https://docs.github.com/en/rest/authentication/permissions-required-for-github-apps, «Actions»): leer la lista
    = `actions: read`; «Enable a workflow» = `actions: write`, válido para el token de instalación, que es el
    `GITHUB_TOKEN` de un flujo; por eso `actions: write` basta. **Sin verificar en producción:** que esa llamada
    funcione con un `GITHUB_TOKEN` y sobre un flujo realmente apagado por inactividad solo se prueba cuando ocurra.
    - Quién reactiva a quién: el Reloj (paso «Reactivar los flujos…», el primero tras decidir y antes de pedir el relevo
      siguiente, con tope de 2 minutos; `actions: write` que ya tenía) reactiva todos los flujos, también al Vigía; el
      Vigía (`actions: write`, antes `read`) reactiva todos, también al Reloj. Así, si GitHub apaga a los dos, el que esté
      corriendo en ese instante reactiva al otro y a sí mismo (si se encuentra apagado mientras corre, no hace falta
      excluirlo). Cada reactivación deja una línea en el registro (`::notice::`).
    - **Nunca** se reactiva un flujo `disabled_manually` (lo apagó una persona a propósito) ni otro estado: solo se
      avisa si es de los clave (Bodega, Reloj, Vigía, Copia de seguridad, Captura horaria): el Reloj con un
      `::warning::` en su registro y el Vigía con el aviso `flujo_desactivado` de siempre.
    - Si la reactivación falla: el Reloj deja un `::error::` en su registro (sin poner el relevo en rojo) y el Vigía,
      si un flujo clave apagado por inactividad no pudo reactivar, abre el aviso `reactivar_fallo` (urgente; guía:
      `docs/SI_ALGO_FALLA.md#reactivar-fallo`, paso a mano Actions → flujo → «Enable workflow»). El texto sigue la lista
      blanca (`texto_seguro`): solo nombres fijos de flujos.
    - **Límite sin verificar:** si GitHub apagara a la vez el Reloj y el Vigía y ninguno estuviera corriendo en ese
      instante, nadie queda despierto para reactivarlos (un flujo apagado no se puede pedir). Lo evita «Repo vivo»
      (commit cada 20 días como mucho) si su commit cuenta como actividad, y si no, el paso a mano de la guía.
  - El Vigía no cambia de umbrales (30/50 días); solo su texto: «normalmente esto se hace solo; si te llega este aviso,
    el flujo Repo vivo falló» y el paso a mano de siempre (`docs/SI_ALGO_FALLA.md#commit`).

- Línea base del objetivo mundial: `--comparar pruebas/datos/linea_base_mundial.json` repite 8 escenarios ficticios del
  modo panel sobre la bodega fijada y falla si cambia el de control (`docs/LINEA_BASE_MUNDIAL.md`, 27 nov).

## Decisiones recientes

- **27 nov — objetivo mundial** (ver arriba). Resuelve las dos dudas anteriores: una vacante se conserva si sirve a
  algún perfil (deja de valer el borrado por país de v13) y Brasil es un país como cualquier otro (deja de valer la
  restricción de v12). Estado del código (revisado el 1 dic, P-21.32): la limpieza manual de `ofertas` ya no borra
  por país (tampoco por «otro país» del operador; solo idioma y «no sirve»). En modo panel, Brasil ya llega como cualquier país de fuera de la tabla curada (por `paises_mundo`). Decidido el
  1 dic: «Remote - LATAM» incluye Brasil (`cobertura: false` ya no lo usa ningún país; el campo sigue admitido). Siguen
  a propósito, porque cambiarlos cambiaría qué se entrega hoy: `paises_activos` de `datos/config.yaml` (solo el modo heredado; el panel usa los
  países de sus perfiles) y las regiones del panel («LATAM», «LATAM y España»), que solo convierten una región en sus
  países al guardar.

## Dudas para Oscar

Ninguna abierta.
