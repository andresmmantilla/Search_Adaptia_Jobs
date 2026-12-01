// La configuración del panel: lo guardado, el borrador que se edita, si hay cambios sin
// aplicar y «Aplicar cambios», que guarda y deja en uso.
import { useMemo, useState } from "react";
import { api } from "./api";
import type {
  CampoCargo,
  Cargo,
  Cliente,
  Configuracion,
  EstadoConfig,
  Notificar,
  Perfil,
} from "./types";
import { LIMITE_TECNICO, conMetas } from "./perfiles";

const vacio: Configuracion = { clientes: [], cargos: [], perfiles: [] };
// Compara dos configuraciones por su contenido, sin importar el orden de las claves.
function ordenado(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(ordenado);
  if (v && typeof v === "object")
    return Object.fromEntries(
      Object.keys(v as Record<string, unknown>)
        .sort()
        .map((k) => [k, ordenado((v as Record<string, unknown>)[k])]),
    );
  return v;
}
function mismoContenido(a: unknown, b: unknown) {
  return JSON.stringify(ordenado(a)) === JSON.stringify(ordenado(b));
}

// 8.1: el aviso temprano de cobertura, para añadir al mensaje de «Aplicar cambios».
export function avisosCobertura(avisos?: string[]) {
  return avisos?.length
    ? " Aviso de cobertura: " +
        avisos.join(" ") +
        " Mira «Huecos por país» en Historial para pedir una fuente nueva hoy."
    : "";
}

// P-19.2: la configuración con `termino` añadido a similares o cercanos de un cargo, como si el operador lo escribiera.
// `null` si el cargo ya no está; la misma configuración si ya tenía ese término (mayúsculas y espacios dan igual).
export function conTermino(
  config: Configuracion,
  cargoId: string,
  campo: CampoCargo,
  termino: string,
): Configuracion | null {
  const cargo = config.cargos.find((c) => c.id === cargoId);
  if (!cargo) return null;
  const clave = (x: string) => x.trim().toLowerCase().split(/\s+/).join(" ");
  const lista = cargo[campo] || [];
  if (lista.some((x) => clave(x) === clave(termino))) return config;
  return {
    ...config,
    cargos: config.cargos.map((c) =>
      c.id === cargoId ? { ...c, [campo]: [...lista, termino] } : c,
    ),
  };
}

export function useConfiguracion(notify: Notificar) {
  const [estado, setEstado] = useState<EstadoConfig | null>(null),
    [draft, setDraft] = useState<Configuracion>(vacio),
    [marcado, setDirty] = useState(false),
    [busy, setBusy] = useState(false),
    // Contrato v49: por qué no se pudo dejar en uso lo guardado (se ve junto al botón hasta aplicar bien).
    [noAplica, setNoAplica] = useState("");
  // Lista grande (17 nov): hay cambios solo si lo editado es distinto de lo guardado. Si deshaces lo que cambiaste,
  // vuelve a «sin cambios» y no pide aplicar otra vez.
  const dirty = useMemo(
    () => marcado && mismoContenido(draft, estado?.borrador) === false,
    [marcado, draft, estado?.borrador],
  );
  // Contrato v49: cambios que la próxima búsqueda aún no usa (sin guardar, o guardados pero sin aplicar porque algo
  // lo impidió, o importados). El botón «Aplicar cambios» de la cabecera solo aparece entonces.
  const pendienteDeAplicar =
    dirty ||
    Boolean(estado?.revision && estado.publicada?.revision !== estado.revision);
  async function aplicarPendientes() {
    return (await aplicar()).aplicado;
  }
  function cambiar(v: Configuracion) {
    setDraft(v);
    setDirty(true);
  }
  // Contrato v49 (pedido de Oscar, 26 nov): un solo «Aplicar cambios» que guarda (PUT /config) y deja en uso
  // (POST /config/publicar, rige desde hoy: la próxima búsqueda ya lo usa; lo entregado no cambia). Si guardar
  // falla, nada cambia y se dice por qué. Si guarda pero no se puede dejar en uso (p. ej. un cargo sin perfil
  // activo), los cambios quedan guardados, el motivo queda a la vista y el botón de la cabecera sigue pendiente.
  // P-21.41 (R14): `base` es el estado desde el que se aplica (por defecto, el de esta pantalla); eliminar un cliente
  // lo guarda el servidor y aquí solo queda dejarlo en uso con el estado que devolvió.
  async function aplicar(
    config: Configuracion = draft,
    exito = "Cambios aplicados: la próxima búsqueda los usa.",
    base: EstadoConfig | null = estado,
  ): Promise<{ guardado: boolean; aplicado: boolean; motivo: string }> {
    if (!base)
      return { guardado: false, aplicado: false, motivo: "Recarga la página." };
    setBusy(true);
    let actual = base;
    // 8.1: países nuevos sin fuente local (solo para el operador; no bloquea el guardado).
    let riesgo = "";
    try {
      // P-21.37: un borrador guardado antes de quitar el cupo manual trae su techo viejo (p. ej. 120), que las
      // funciones SQL ya registradas todavía comparan: se vuelve a guardar para que el servidor lo deje en 600.
      if (
        !mismoContenido(config, base.borrador) ||
        (base.borrador.techo_diario ?? LIMITE_TECNICO) !== LIMITE_TECNICO
      ) {
        const r = await api<
          Partial<EstadoConfig> & {
            revision: number;
            borrador: Configuracion;
            avisos_cobertura?: string[];
          }
        >("/config", {
          method: "PUT",
          body: JSON.stringify({
            revision: base.revision,
            configuracion: config,
          }),
        });
        const { avisos_cobertura, ...guardado } = r;
        riesgo = avisosCobertura(avisos_cobertura);
        actual = { ...base, ...guardado };
        setEstado(actual);
      }
      // También cuando lo pedido ya era lo guardado (p. ej. reactivar lo que se había archivado sin aplicar).
      setDraft(actual.borrador);
      setDirty(false);
    } catch (e) {
      const motivo = (e as Error).message;
      notify("No se guardaron los cambios: " + motivo, true);
      setBusy(false);
      return { guardado: false, aplicado: false, motivo };
    }
    try {
      // Lo que se sabe sin preguntar al servidor (el mismo cálculo que `validar_publicacion`).
      const m = conMetas(actual.borrador);
      if (m.reales > LIMITE_TECNICO)
        throw new Error(
          `Las metas de los clientes suman ${m.reales} y el sistema prepara hasta ${LIMITE_TECNICO} vacantes al día: baja algunas metas y vuelve a pulsar «Aplicar cambios».`,
        );
      if (m.total < 1)
        throw new Error(
          "Ningún perfil activo tiene meta diaria: da una meta a algún perfil y vuelve a pulsar «Aplicar cambios».",
        );
      const r = await api<{ revision: number; vigente_desde: string }>(
        "/config/publicar",
        { method: "POST", body: JSON.stringify({ revision: actual.revision }) },
      );
      const primera = !actual.publicada;
      setEstado({
        ...actual,
        publicada: { ...r, configuracion: structuredClone(actual.borrador) },
      });
      setNoAplica("");
      notify(
        exito +
          (primera
            ? " Desde ahora solo se buscan los cargos de tu lista (no los seis fijos de antes)."
            : "") +
          riesgo,
      );
      return { guardado: true, aplicado: true, motivo: "" };
    } catch (e) {
      const motivo = (e as Error).message;
      setNoAplica(motivo);
      notify(
        "Tus cambios quedaron guardados, pero la búsqueda todavía no los usa: " +
          motivo +
          riesgo,
        true,
      );
      return { guardado: true, aplicado: false, motivo };
    } finally {
      setBusy(false);
    }
  }
  // P-19.2: «Añadir al cargo» desde «Para que le lleguen más». Nunca mezcla el término con otros cambios que el operador
  // aún no aplicó. Devuelve true solo si quedó en uso (la próxima búsqueda ya lo usa).
  async function anadirTermino(
    cargoId: string,
    termino: string,
    campo: CampoCargo,
  ): Promise<boolean> {
    if (busy) return false;
    if (pendienteDeAplicar) {
      notify(
        "Tienes cambios sin aplicar: aplícalos o deshazlos y vuelve a pulsar «Añadir al cargo».",
        true,
      );
      return false;
    }
    const nueva = conTermino(draft, cargoId, campo, termino);
    const cargo = draft.cargos.find((c) => c.id === cargoId);
    if (!nueva || !cargo) {
      notify(
        "Ese cargo ya no está en la configuración: recarga la página.",
        true,
      );
      return false;
    }
    if (nueva === draft) {
      notify(`${cargo.nombre} ya tiene «${termino}».`);
      return true;
    }
    const r = await aplicar(
      nueva,
      `«${termino}» añadido a ${cargo.nombre}: vale para todos los perfiles de ese cargo y se deshace editando el cargo. Cambios aplicados: la próxima búsqueda los usa.`,
    );
    return r.aplicado;
  }
  // P-21.35 (#166): un estado que llega del servidor pasa a ser lo editado, sin cambios pendientes.
  function recibir(e: EstadoConfig) {
    setEstado(e);
    setDraft(e.borrador);
    setDirty(false);
  }
  // P-21.41 (R14): lo que el servidor ya guardó (eliminar un cliente, importar) queda en uso al momento, con la misma
  // protección de revisión: si otra persona cambió algo entretanto, el servidor lo rechaza y se pide recargar.
  async function dejarEnUso(e: EstadoConfig, exito: string) {
    recibir(e);
    return aplicar(e.borrador, exito, e);
  }
  // P-21.35 (#166): «Aplicar cambios» de los formularios de cargo y de cliente (contrato v49: guarda y deja en uso de verdad).
  async function guardarCargo(c: Cargo) {
    const nuevo = !draft.cargos.some((x) => x.id === c.id);
    return aplicar(
      {
        ...draft,
        cargos: nuevo
          ? [...draft.cargos, c]
          : draft.cargos.map((x) => (x.id === c.id ? c : x)),
      },
      (nuevo ? "Cargo añadido." : "Cargo actualizado.") +
        " Cambios aplicados: la próxima búsqueda los usa.",
    );
  }
  async function guardarCliente(c: Cliente, ps: Perfil[]) {
    // Lista grande del 16 nov: un cargo archivado vuelve solo cuando se le asigna un perfil.
    const usados = new Set(ps.filter((p) => p.activo).map((p) => p.cargo_id));
    const nuevo = !draft.clientes.some((x) => x.id === c.id);
    const r = await aplicar(
      {
        ...draft,
        cargos: draft.cargos.map((x) =>
          !x.activo && usados.has(x.id) ? { ...x, activo: true } : x,
        ),
        clientes: nuevo
          ? [...draft.clientes, c]
          : draft.clientes.map((x) => (x.id === c.id ? c : x)),
        perfiles: [
          ...draft.perfiles.filter((p) => p.cliente_id !== c.id),
          ...ps,
        ],
      },
      (nuevo ? "Cliente añadido." : "Cliente actualizado.") +
        " Cambios aplicados: la próxima búsqueda los usa.",
    );
    return { ...r, nuevo };
  }
  return {
    anadirTermino,
    recibir,
    dejarEnUso,
    guardarCargo,
    guardarCliente,
    estado,
    setEstado,
    draft,
    dirty,
    busy,
    setBusy,
    noAplica,
    pendienteDeAplicar,
    aplicarPendientes,
    cambiar,
    aplicar,
  };
}
