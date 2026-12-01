// Formulario del cliente y sus perfiles de búsqueda (contrato v30: ubicaciones en filas).
import { useEffect, useState } from "react";
import { Check, Loader2, Plus } from "lucide-react";
import { Ayuda, Dialog } from "../comunes";
import type { Cargo, Cliente, Configuracion, Perfil, Contacto } from "../types";
import {
  conMetas,
  filaSinCiudad,
  filasDe,
  perfilNuevo,
  uid,
} from "../perfiles";
import { useVistaPrevia } from "../vistaPrevia";
import { CargoDialog } from "./CargoDialog";
import { separarTelefono, unirTelefono } from "../telefonos";
import { PaisTelefono } from "./PaisTelefono";
import { PreviewPerfil } from "./PreviewPerfil";
import { EnVivo } from "./EnVivo";
import { FiltrosPerfil } from "./FiltrosPerfil";
import {
  type BorradorCliente,
  leerLocal,
  guardarLocal,
  borrarLocal,
} from "../borradorLocal";
import { UbicacionesPerfil } from "./UbicacionesPerfil";

export function ClienteDialog({
  cliente,
  config,
  contacto,
  onClose,
  onSave,
  onGuardarContacto,
  onCrearCargo,
}: {
  cliente: Cliente | null;
  config: Configuracion;
  // Contrato v30: el WhatsApp llega precargado (sin esperar al abrir) y se guarda sin hacer esperar al cerrar.
  contacto?: Contacto;
  onClose: () => void;
  // Contrato v49: guarda y aplica. Devuelve el motivo si NO se pudo guardar (el formulario sigue abierto) o null.
  onSave: (c: Cliente, p: Perfil[]) => Promise<string | null>;
  onGuardarContacto: (id: string, ct: Contacto, tenia: boolean) => void;
  onCrearCargo: (c: Cargo) => void;
}) {
  // Sección 8 (13 nov): crear un cargo sin salir del cliente. `null` = cerrado; si no, el perfil que lo pidió.
  const [cargoPara, setCargoPara] = useState<string | null>(null);
  const [c, setC] = useState<Cliente>(
    cliente ? { ...cliente } : { id: uid(), nombre: "", activo: true },
  );
  // WhatsApp del cliente: se guarda al momento en una tabla privada, fuera de la configuración programada.
  const vacioContacto: Contacto = {
    telefono: "",
    nombre_saludo: "",
    consentimiento: false,
  };
  const contactoInicial = contacto || vacioContacto;
  const [ct, setCt] = useState<Contacto>(contactoInicial);
  // Contrato v35: el código del país se elige en una lista y se escribe solo el número.
  const [telPais, setTelPais] = useState(
    () =>
      separarTelefono(contactoInicial.telefono).pais ||
      (contactoInicial.telefono ? "" : "CO"),
  );
  const numero = separarTelefono(ct.telefono, telPais).numero;
  const [ps, setPs] = useState<Perfil[]>(() => {
    if (cliente)
      return structuredClone(
        config.perfiles.filter((p) => p.cliente_id === cliente.id),
      );
    // Un cliente nuevo empieza con un perfil listo para llenar (sección 7a). P-21.36 (E-UX A10): sin cargo
    // preseleccionado, para que no se cree con el primero de la lista por descuido.
    return config.cargos.some((x) => x.activo) ? [perfilNuevo(c.id, "")] : [];
  });
  const [error, setError] = useState("");
  const [aplicando, setAplicando] = useState(false);
  // P-21.36 (E-UX A5): «Cancelar» con cambios pide confirmar antes de borrar lo escrito.
  const [confirmarCancelar, setConfirmarCancelar] = useState(false);
  const cargos = config.cargos.filter((c) => c.activo);
  // Reunión del 14 nov: lo escrito se guarda solo en este navegador mientras se edita. Si algo falla (pantalla en
  // blanco, conexión), al volver a abrir el formulario se ofrece recuperarlo. Nada sale del navegador hasta guardar.
  const claveBorrador = "adaptia:borrador-cliente:" + (cliente?.id ?? "nuevo");
  const [inicial] = useState(() =>
    JSON.stringify({ c, ps, ct: contactoInicial }),
  );
  const [recuperable, setRecuperable] = useState<BorradorCliente | null>(() => {
    const guardado = leerLocal<BorradorCliente>(claveBorrador);
    return guardado &&
      JSON.stringify({ c: guardado.c, ps: guardado.ps, ct: guardado.ct }) !==
        inicial
      ? guardado
      : null;
  });
  const sucio = JSON.stringify({ c, ps, ct }) !== inicial;
  useEffect(() => {
    if (sucio) guardarLocal(claveBorrador, { c, ps, ct, guardado: Date.now() });
  }, [sucio, c, ps, ct, claveBorrador]);
  function recuperar(b: BorradorCliente) {
    const activos = new Set(config.cargos.map((x) => x.id));
    setC(b.c);
    // Un cargo que ya no existe se cambia por el primero activo para que el perfil siga siendo válido.
    setPs(
      b.ps.map((p) =>
        !p.cargo_id || activos.has(p.cargo_id) || !cargos.length
          ? p
          : { ...p, cargo_id: cargos[0].id },
      ),
    );
    setCt(b.ct);
    setRecuperable(null);
  }
  function patch(id: string, v: Partial<Perfil>) {
    setPs(ps.map((p) => (p.id === id ? { ...p, ...v } : p)));
  }
  const borrador: Configuracion = {
    ...config,
    clientes: [
      ...config.clientes.filter((x) => x.id !== c.id),
      { ...c, nombre: c.nombre.trim() || "Cliente", activo: true },
    ],
    perfiles: [...config.perfiles.filter((p) => p.cliente_id !== c.id), ...ps],
  };
  const previa = useVistaPrevia(borrador);
  const metasBorrador = conMetas(borrador);
  return (
    <>
      <Dialog
        ancho
        titulo={cliente ? "Editar cliente" : "Nuevo cliente"}
        subtitulo="Define qué oportunidades son útiles para esta persona."
        onClose={onClose}
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (aplicando) return;
            if (!ps.length) {
              setError("Añade al menos un perfil de búsqueda.");
              return;
            }
            if (ps.some((p) => !p.cargo_id)) {
              setError("Elige el cargo de cada perfil.");
              return;
            }
            if (!ps.every((p) => p.idiomas.length)) {
              setError("Elige al menos un idioma del aviso por perfil.");
              return;
            }
            const filaMala = ps.some((p) =>
              filasDe(p).some(
                (f) =>
                  !f.modalidades.length ||
                  (!f.paises.length && !f.ciudades.length),
              ),
            );
            if (filaMala) {
              setError(
                "Cada ubicación necesita un país o una ciudad y al menos una modalidad.",
              );
              return;
            }
            // Contrato v49: una fila con presencial o híbrido pide la ciudad (el error se ve junto al campo).
            if (ps.some((p) => filasDe(p).some(filaSinCiudad))) {
              setError(
                "Falta la ciudad en una ubicación con presencial o híbrido: escríbela o deja esa fila solo en «Remoto».",
              );
              return;
            }
            if (ct.telefono.trim() && !ct.telefono.trim().startsWith("+")) {
              setError("Elige el país del número de WhatsApp.");
              return;
            }
            if (JSON.stringify(ct) !== JSON.stringify(contactoInicial))
              onGuardarContacto(c.id, ct, Boolean(contacto));
            setError("");
            setAplicando(true);
            // Una restricción a medio llenar (sin monto, sin palabras ni tipos) no se guarda.
            const motivo = await onSave(
              c,
              ps.map((p) => ({
                ...p,
                restricciones: (p.restricciones || []).filter((r) =>
                  r.tipo === "salario_minimo"
                    ? r.monto > 0
                    : r.tipo === "palabras"
                      ? r.palabras.length > 0
                      : r.tipo === "otra"
                        ? r.texto.trim().length >= 2
                        : r.tipos.length > 0,
                ),
              })),
            );
            setAplicando(false);
            // Lo escrito en este navegador se borra solo cuando quedó guardado.
            if (motivo === null) borrarLocal(claveBorrador);
            else setError("No se guardaron los cambios: " + motivo);
          }}
        >
          {recuperable && (
            <div className="recuperar" role="status">
              <span>
                Tienes cambios sin guardar de las{" "}
                {new Date(recuperable.guardado).toLocaleTimeString("es-CO", {
                  hour: "numeric",
                  minute: "2-digit",
                })}
                .
              </span>
              <div>
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => recuperar(recuperable)}
                >
                  Recuperar lo que escribías
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    borrarLocal(claveBorrador);
                    setRecuperable(null);
                  }}
                >
                  Descartar
                </button>
              </div>
            </div>
          )}
          {/* Contrato v35: el nombre ocupa media fila; el WhatsApp va debajo en una sola fila horizontal. */}
          <div className="cliente-cabecera">
            <div className="field">
              <label htmlFor="cliente-nombre">
                Nombre o referencia del cliente
              </label>
              <input
                id="cliente-nombre"
                autoFocus
                required
                maxLength={100}
                value={c.nombre}
                placeholder="Ej.: Ana Gómez · Diseño"
                onChange={(e) => setC({ ...c, nombre: e.target.value })}
              />
            </div>
            <span className="casilla-comunidad">
              <label>
                <input
                  type="checkbox"
                  checked={!!c.comunidad}
                  onChange={(e) => setC({ ...c, comunidad: e.target.checked })}
                />
                Es un grupo de WhatsApp (Comunidad)
              </label>
              <Ayuda etiqueta="grupo Comunidad">
                Un grupo en vez de una persona. Recibe vacantes hasta su meta,
                después de atender a los clientes.
              </Ayuda>
            </span>
          </div>
          <fieldset className="whatsapp-contacto">
            <legend>WhatsApp (opcional)</legend>
            <label className="check-line">
              <input
                type="checkbox"
                checked={ct.consentimiento}
                onChange={(e) =>
                  setCt({ ...ct, consentimiento: e.target.checked })
                }
              />
              Aceptó recibir vacantes por WhatsApp
            </label>
            {ct.consentimiento && (
              <>
                <div className="whatsapp-fila">
                  <div className="field">
                    <label htmlFor="cliente-codigo">País</label>
                    <PaisTelefono
                      valor={telPais}
                      onCambio={(pais) => {
                        setTelPais(pais);
                        setCt({
                          ...ct,
                          telefono: unirTelefono(pais, numero),
                        });
                      }}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cliente-telefono">Número</label>
                    <input
                      id="cliente-telefono"
                      type="tel"
                      inputMode="tel"
                      autoComplete="off"
                      placeholder="300 123 4567"
                      value={numero}
                      onChange={(e) =>
                        setCt({
                          ...ct,
                          telefono: unirTelefono(telPais, e.target.value),
                        })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cliente-saludo">Nombre para saludar</label>
                    <input
                      id="cliente-saludo"
                      maxLength={60}
                      placeholder="Ej.: Ana"
                      value={ct.nombre_saludo}
                      onChange={(e) =>
                        setCt({ ...ct, nombre_saludo: e.target.value })
                      }
                    />
                  </div>
                </div>
                <p className="field-help">
                  Cada mañana tendrás su mensaje listo en «Mensajes». Nada se
                  envía solo.
                </p>
              </>
            )}
          </fieldset>
          <div className="section-title">
            <h3>Perfiles de búsqueda</h3>
            <span className="muted">
              {ps.length} {ps.length === 1 ? "perfil" : "perfiles"}
            </span>
          </div>
          {ps.map((p, i) => (
            <section className="profile-editor" key={p.id}>
              <div className="profile-heading">
                <span className="tiny-kicker">PERFIL {i + 1}</span>
                <button
                  type="button"
                  className="text-button danger"
                  onClick={() => setPs(ps.filter((x) => x.id !== p.id))}
                >
                  Quitar perfil
                </button>
              </div>
              <div className="form-grid dos">
                <div className="field">
                  <label htmlFor={"cargo-" + p.id}>Cargo</label>
                  <select
                    id={"cargo-" + p.id}
                    aria-label={"Cargo del perfil " + (i + 1)}
                    value={p.cargo_id}
                    required
                    onChange={(e) =>
                      e.target.value === "__nuevo"
                        ? setCargoPara(p.id)
                        : patch(p.id, { cargo_id: e.target.value })
                    }
                  >
                    {!p.cargo_id && (
                      <option value="" disabled>
                        Elige un cargo…
                      </option>
                    )}
                    {cargos.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.nombre}
                      </option>
                    ))}
                    {config.cargos
                      .filter((c) => !c.activo)
                      .map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.nombre} (archivado: se reactiva al guardar)
                        </option>
                      ))}
                    <option value="__nuevo">＋ Añadir cargo nuevo…</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor={"meta-" + p.id}>Meta diaria</label>
                  <input
                    id={"meta-" + p.id}
                    aria-label={"Meta diaria del perfil " + (i + 1)}
                    type="number"
                    min={0}
                    max={120}
                    value={p.meta_diaria ?? metasBorrador.metaDe(p)}
                    onChange={(e) =>
                      patch(p.id, {
                        meta_diaria: Math.max(
                          0,
                          Math.min(120, Number(e.target.value) || 0),
                        ),
                      })
                    }
                  />
                </div>
              </div>
              <UbicacionesPerfil p={p} i={i} patch={patch} />
              <div className="form-grid tres">
                <div className="field">
                  <label htmlFor={"antiguedad-" + p.id}>
                    Antigüedad máxima de publicación
                  </label>
                  <select
                    id={"antiguedad-" + p.id}
                    aria-label={"Antigüedad del perfil " + (i + 1)}
                    value={p.antiguedad_dias}
                    onChange={(e) =>
                      patch(p.id, { antiguedad_dias: Number(e.target.value) })
                    }
                  >
                    {[1, 3, 7, 14, 21, 30].map((n) => (
                      <option key={n} value={n}>
                        {n} {n === 1 ? "día" : "días"}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <span className="etiqueta-ayuda">
                    <label htmlFor={"anos-" + p.id}>Años de experiencia</label>
                    <Ayuda etiqueta="años de experiencia">
                      {p.experiencia_anos != null
                        ? p.experiencia_anos <= 2
                          ? "Con 2 años o menos no se filtra por experiencia: entra cualquier vacante de entrada."
                          : `Busca vacantes que pidan de ${p.experiencia_min} a ${p.experiencia_max} años.` +
                            (p.experiencia_anos >= 5
                              ? " Las junior o de prácticas van al final, con su etiqueta."
                              : "")
                        : p.experiencia_min !== null ||
                            p.experiencia_max !== null
                          ? `Hoy busca de ${p.experiencia_min ?? 0} a ${p.experiencia_max ?? 40} años. Si escribes sus años, buscará de 3 menos a 3 más.`
                          : "Vacío: sin filtro de experiencia. Con un valor, busca de 3 años menos a 3 más."}{" "}
                      Los años solo ordenan: las que piden otros años llegan
                      después, con su etiqueta.
                    </Ayuda>
                  </span>
                  {/* Sesión de prueba (17 nov): una lista con sus límites, en vez de escribir el número. */}
                  <select
                    id={"anos-" + p.id}
                    aria-label={"Años de experiencia del perfil " + (i + 1)}
                    value={p.experiencia_anos ?? ""}
                    onChange={(e) => {
                      // Contratos v20 y v22: de N años menos a N más (el servidor hace la misma cuenta).
                      const n =
                        e.target.value === ""
                          ? null
                          : Math.max(0, Math.min(40, Number(e.target.value)));
                      const m = p.margen_experiencia ?? 3;
                      patch(p.id, {
                        experiencia_anos: n,
                        experiencia_min: n === null ? null : Math.max(0, n - m),
                        experiencia_max:
                          n === null ? null : Math.min(40, n + m),
                      });
                    }}
                  >
                    <option value="">
                      {p.experiencia_anos == null &&
                      (p.experiencia_min !== null || p.experiencia_max !== null)
                        ? `Como hoy: ${p.experiencia_min ?? 0}–${p.experiencia_max ?? 40} años`
                        : "Sin filtro"}
                    </option>
                    <option value={0}>Sin experiencia</option>
                    {Array.from(
                      { length: Math.max(20, p.experiencia_anos ?? 0) },
                      (_, k) => k + 1,
                    ).map((n) => (
                      <option key={n} value={n}>
                        {n} {n === 1 ? "año" : "años"}
                      </option>
                    ))}
                  </select>
                  <select
                    className="margen"
                    aria-label={"Margen de años del perfil " + (i + 1)}
                    value={p.margen_experiencia ?? 3}
                    onChange={(e) => {
                      const m = Number(e.target.value) as 3 | 4;
                      const n = p.experiencia_anos;
                      patch(p.id, {
                        margen_experiencia: m,
                        ...(n != null
                          ? {
                              experiencia_min: Math.max(0, n - m),
                              experiencia_max: Math.min(40, n + m),
                            }
                          : {}),
                      });
                    }}
                  >
                    <option value={3}>Margen ±3 años</option>
                    <option value={4}>Margen ±4 años</option>
                  </select>
                </div>
              </div>
              <div className="form-grid dos">
                <div
                  className="field"
                  role="group"
                  aria-labelledby={"idioma-" + p.id}
                >
                  <span className="campo-titulo" id={"idioma-" + p.id}>
                    Idioma del aviso
                  </span>
                  <div className="check-line">
                    {[
                      ["es", "Español"],
                      ["en", "Inglés"],
                    ].map(([code, label]) => (
                      <label key={code}>
                        <input
                          type="checkbox"
                          checked={p.idiomas.includes(code)}
                          onChange={(e) =>
                            patch(p.id, {
                              idiomas: e.target.checked
                                ? [...p.idiomas, code]
                                : p.idiomas.filter((x) => x !== code),
                            })
                          }
                        />
                        {label}
                      </label>
                    ))}
                  </div>
                </div>
                {p.idiomas.includes("en") && (
                  <div className="field">
                    <span className="etiqueta-ayuda">
                      <label htmlFor={"ingles-" + p.id}>
                        Inglés requerido: hasta
                      </label>
                      <Ayuda etiqueta="nivel de inglés">
                        Es el nivel que pide el aviso, aparte del idioma en que
                        está escrito. Solo ordena: las que piden más nivel
                        llegan después, con la etiqueta «Pide inglés C1».
                      </Ayuda>
                    </span>
                    <select
                      id={"ingles-" + p.id}
                      aria-label={"Inglés del perfil " + (i + 1)}
                      value={p.ingles_maximo}
                      onChange={(e) =>
                        patch(p.id, { ingles_maximo: e.target.value })
                      }
                    >
                      <option value="sin_filtro">Sin filtro</option>
                      {["A1", "A2", "B1", "B2", "C1", "C2", "native"].map(
                        (n) => (
                          <option value={n} key={n}>
                            {n === "native" ? "Nativo" : n}
                          </option>
                        ),
                      )}
                    </select>
                  </div>
                )}
              </div>
              <FiltrosPerfil p={p} i={i} patch={patch} />
              <PreviewPerfil
                info={previa.datos?.perfiles?.[p.id]}
                estado={previa.estado}
                motivo={previa.motivo}
                pendiente={previa.datos?.incompletos?.[p.id]}
                onAjustar={(cambio) => patch(p.id, cambio)}
              />
              <EnVivo
                config={borrador}
                perfilId={p.id}
                onAjustar={(cambio) => patch(p.id, cambio)}
              />
            </section>
          ))}
          {ps.length ? (
            <button
              type="button"
              disabled={!cargos.length}
              className="text-button otro-perfil"
              onClick={() => setPs([...ps, perfilNuevo(c.id, "")])}
            >
              <Plus size={15} />
              Añadir otro perfil
            </button>
          ) : (
            <button
              type="button"
              disabled={!cargos.length}
              className="button secondary full dashed"
              onClick={() => setPs([...ps, perfilNuevo(c.id, "")])}
            >
              <Plus size={16} />
              Añadir perfil de búsqueda
            </button>
          )}
          {!cargos.length && (
            <button
              type="button"
              className="button secondary"
              onClick={() => setCargoPara("")}
            >
              <Plus size={16} />
              Añadir cargo
            </button>
          )}
          {error && (
            <p className="form-error" role="alert">
              {error}
            </p>
          )}
          {confirmarCancelar ? (
            <div className="dialog-actions confirmar-cancelar" role="alert">
              <span>¿Descartar lo que escribiste? No se guardará.</span>
              <button
                type="button"
                className="button secondary"
                autoFocus
                onClick={() => setConfirmarCancelar(false)}
              >
                Seguir editando
              </button>
              <button
                type="button"
                className="button danger-button"
                onClick={() => {
                  borrarLocal(claveBorrador);
                  onClose();
                }}
              >
                Descartar cambios
              </button>
            </div>
          ) : (
            <div className="dialog-actions">
              <button
                className="button secondary"
                type="button"
                onClick={() => {
                  // Escape y la X cierran sin preguntar a propósito: conservan el borrador (se ofrece recuperarlo).
                  if (sucio) {
                    setConfirmarCancelar(true);
                    return;
                  }
                  borrarLocal(claveBorrador);
                  onClose();
                }}
              >
                Cancelar
              </button>
              <button className="button primary" disabled={aplicando}>
                {aplicando
                  ? "Aplicando…"
                  : cliente
                    ? "Aplicar cambios"
                    : "Añadir cliente"}
                {aplicando ? (
                  <Loader2 size={15} className="spin" />
                ) : (
                  <Check size={15} />
                )}
              </button>
            </div>
          )}
        </form>
      </Dialog>
      {cargoPara !== null && (
        <CargoDialog
          cargo={null}
          notify={() => undefined}
          onClose={() => setCargoPara(null)}
          onSave={(nuevo) => {
            onCrearCargo(nuevo);
            const destino = cargoPara;
            if (destino)
              setPs((actuales) =>
                actuales.map((x) =>
                  x.id === destino ? { ...x, cargo_id: nuevo.id } : x,
                ),
              );
            else
              setPs((actuales) => [...actuales, perfilNuevo(c.id, nuevo.id)]);
            setCargoPara(null);
          }}
        />
      )}
    </>
  );
}
