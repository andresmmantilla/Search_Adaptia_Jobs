// Diálogos para archivar un cliente o un cargo, eliminar un cargo archivado y eliminar del todo un cliente archivado.
// P-21.41 (R14): archivar, eliminar un cargo y eliminar un cliente se aplican al momento (guardan y dejan en uso), con
// la misma protección de revisión que «Aplicar cambios»: si otra persona cambió algo, no se guarda y se pide recargar.
import { Archive, Trash2 } from "lucide-react";
import type {
  Cargo,
  Configuracion,
  Cliente,
  EstadoConfig,
  Notificar,
} from "../types";

// Guarda la configuración y la deja en uso (`aplicar` de configuracion.ts) con el aviso de éxito dado.
export type Aplicar = (v: Configuracion, exito: string) => Promise<unknown>;
import { Dialog } from "../comunes";
import { useState } from "react";
import { api } from "../api";

// El cliente o el cargo que se va a archivar.
export type Archivo = { tipo: "cliente" | "cargo"; id: string; nombre: string };

export function EliminarCargoDialog({
  borrarCargo,
  setBorrarCargo,
  draft,
  aplicar,
}: {
  borrarCargo: Cargo;
  setBorrarCargo: (c: Cargo | null) => void;
  draft: Configuracion;
  aplicar: Aplicar;
}) {
  return (
    <Dialog
      titulo={"Eliminar " + borrarCargo.nombre}
      subtitulo="Se quita de la configuración para siempre. Lo ya entregado y el historial se conservan."
      onClose={() => setBorrarCargo(null)}
    >
      {(() => {
        const suyos = draft.perfiles.filter(
          (p) => p.cargo_id === borrarCargo.id,
        ).length;
        return (
          <p className="helper">
            {suyos
              ? `También se quitan ${suyos} ${suyos === 1 ? "perfil de cliente que buscaba" : "perfiles de clientes que buscaban"} este cargo; sus clientes conservan los demás perfiles.`
              : "Ningún cliente busca este cargo."}{" "}
            Se aplica al momento: la próxima búsqueda ya no lo usa.
          </p>
        );
      })()}
      <div className="dialog-actions">
        <button
          className="button secondary"
          onClick={() => setBorrarCargo(null)}
        >
          Cancelar
        </button>
        <button
          className="button danger-button"
          onClick={() => {
            const id = borrarCargo.id;
            setBorrarCargo(null);
            aplicar(
              {
                ...draft,
                cargos: draft.cargos.filter((x) => x.id !== id),
                perfiles: draft.perfiles.filter((p) => p.cargo_id !== id),
              },
              `«${borrarCargo.nombre}» se eliminó. Cambios aplicados: la próxima búsqueda los usa.`,
            );
          }}
        >
          <Trash2 size={16} />
          Eliminar definitivamente
        </button>
      </div>
    </Dialog>
  );
}

export function ArchivarDialog({
  archive,
  clientCount,
  setModal,
  draft,
  aplicar,
}: {
  archive: Archivo;
  clientCount: (id: string) => number;
  setModal: (m: null) => void;
  draft: Configuracion;
  aplicar: Aplicar;
}) {
  return (
    <Dialog titulo={"Archivar " + archive.tipo} onClose={() => setModal(null)}>
      <p className="dialog-copy">
        {archive.tipo === "cliente"
          ? `«${archive.nombre}» deja de recibir vacantes desde la próxima búsqueda. Las vacantes que ya recibió se conservan y puedes reactivarlo cuando quieras.`
          : `Se deja de buscar «${archive.nombre}» desde la próxima búsqueda. Las vacantes ya entregadas se conservan y puedes reactivarlo cuando quieras.`}
      </p>
      {archive.tipo === "cargo" && clientCount(archive.id) > 0 && (
        <p className="role-warning" role="alert">
          Atención: {clientCount(archive.id)}{" "}
          {clientCount(archive.id) === 1 ? "cliente tiene" : "clientes tienen"}{" "}
          este cargo. Dejarán de recibir sus vacantes hasta que vuelvas a
          activarlo o les asignes otro.
        </p>
      )}
      <div className="dialog-actions">
        <button className="button secondary" onClick={() => setModal(null)}>
          Cancelar
        </button>
        <button
          className="button danger-button"
          onClick={() => {
            setModal(null);
            aplicar(
              archive.tipo === "cliente"
                ? {
                    ...draft,
                    clientes: draft.clientes.map((c) =>
                      c.id === archive.id ? { ...c, activo: false } : c,
                    ),
                  }
                : {
                    ...draft,
                    cargos: draft.cargos.map((c) =>
                      c.id === archive.id ? { ...c, activo: false } : c,
                    ),
                  },
              `«${archive.nombre}» archivado. Sus vacantes ya recibidas se conservan. Cambios aplicados: la próxima búsqueda los usa.`,
            );
          }}
        >
          <Archive size={16} />
          Archivar
        </button>
      </div>
    </Dialog>
  );
}

// «Eliminar definitivamente» un cliente (15 nov). P-21.41 (R13): directo desde su tarjeta o desde archivados, con una
// confirmación de un clic como al eliminar un cargo (antes había que archivarlo y escribir BORRAR). El servidor sigue
// pidiendo la palabra de confirmación: la envía este botón, que es la confirmación explícita. Lo entregado, el
// historial y las configuraciones anteriores se conservan.
export function BorrarClienteDialog({
  cliente,
  revision,
  dirty,
  notify,
  onListo,
  onClose,
}: {
  cliente: Cliente;
  revision: number;
  dirty: boolean;
  notify: Notificar;
  // Recibe el estado ya guardado por el servidor y lo deja en uso (P-21.41, R14).
  onListo: (estado: EstadoConfig, exito: string) => void;
  onClose: () => void;
}) {
  const [ocupado, setOcupado] = useState(false);
  return (
    <Dialog titulo={`Eliminar «${cliente.nombre}»`} onClose={onClose}>
      <p className="dialog-copy">
        Se quita junto con sus perfiles, su WhatsApp y sus mensajes preparados,
        y deja de recibir vacantes desde la próxima búsqueda. No se puede
        deshacer. Las vacantes que ya recibió y las configuraciones anteriores
        se conservan en el historial.
      </p>
      {dirty && (
        <p className="importar-error" role="alert">
          Tienes cambios sin aplicar. Pulsa «Aplicar cambios» antes de eliminar.
        </p>
      )}
      <div className="dialog-actions">
        <button type="button" className="button secondary" onClick={onClose}>
          Cancelar
        </button>
        <button
          type="button"
          className="button danger-button"
          disabled={dirty || ocupado}
          onClick={async () => {
            setOcupado(true);
            try {
              const r = await api<{ estado: EstadoConfig }>(
                `/clientes/${cliente.id}/borrar`,
                {
                  method: "POST",
                  body: JSON.stringify({ revision, confirmacion: "BORRAR" }),
                },
              );
              onListo(
                r.estado,
                `«${cliente.nombre}» se eliminó definitivamente. Cambios aplicados: la próxima búsqueda los usa.`,
              );
            } catch (e) {
              notify((e as Error).message, true);
              setOcupado(false);
            }
          }}
        >
          <Trash2 size={16} />
          Eliminar definitivamente
        </button>
      </div>
    </Dialog>
  );
}
