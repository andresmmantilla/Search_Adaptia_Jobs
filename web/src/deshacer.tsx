// P-21.34 (UX A3): «Sirve», «No sirve» y «Solo para otro país» no se envían al instante. La vacante sale de la lista y
// aparece un aviso con «Deshacer» durante unos segundos; si nadie lo pulsa, la decisión se envía. Una decisión nueva,
// salir de la pantalla o «Enviar ya» envían la que esperaba. Así un dedazo no pierde una vacante (no se borra nada en
// el servidor: lo que no se envió nunca se aplicó).
import React, { useEffect, useRef, useState } from "react";
import { Undo2 } from "lucide-react";

export const ESPERA_DESHACER_MS = 5000;

type Pendiente = {
  clave: string;
  texto: string;
  enviar: () => Promise<void> | void;
  alDeshacer?: () => void;
};

export function useDeshacer(espera = ESPERA_DESHACER_MS) {
  const [pendiente, setPendiente] = useState<Pendiente | null>(null);
  const actual = useRef<Pendiente | null>(null);
  const reloj = useRef<number | undefined>(undefined);

  function soltar() {
    window.clearTimeout(reloj.current);
    const p = actual.current;
    actual.current = null;
    setPendiente(null);
    return p;
  }
  function enviarYa() {
    const p = soltar();
    if (p) void p.enviar();
  }
  function programar(p: Pendiente) {
    enviarYa(); // la que esperaba se envía antes de programar la nueva
    actual.current = p;
    setPendiente(p);
    reloj.current = window.setTimeout(enviarYa, espera);
  }
  function deshacer() {
    const p = soltar();
    p?.alDeshacer?.();
  }
  useEffect(() => {
    // Al salir de la pantalla no se pierde la decisión: se envía ya. Al cerrar la pestaña, el navegador pregunta.
    const avisar = (e: BeforeUnloadEvent) => {
      if (actual.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", avisar);
    return () => {
      window.removeEventListener("beforeunload", avisar);
      window.clearTimeout(reloj.current);
      const p = actual.current;
      actual.current = null;
      if (p) void p.enviar();
    };
  }, []);
  return {
    pendiente: pendiente?.clave ?? "",
    programar,
    aviso: (
      <AvisoDeshacer
        texto={pendiente?.texto ?? ""}
        onDeshacer={deshacer}
        onEnviar={enviarYa}
      />
    ),
  };
}

function AvisoDeshacer({
  texto,
  onDeshacer,
  onEnviar,
}: {
  texto: string;
  onDeshacer: () => void;
  onEnviar: () => void;
}) {
  // La región viva existe siempre (vacía si no hay nada) para que los lectores de pantalla anuncien el aviso.
  return (
    <div className="aviso-deshacer" role="status" aria-live="polite">
      {texto && (
        <>
          <span>{texto}</span>
          <button
            type="button"
            className="button secondary"
            onClick={onDeshacer}
          >
            <Undo2 size={15} />
            Deshacer
          </button>
          <button type="button" className="text-button" onClick={onEnviar}>
            Enviar ya
          </button>
        </>
      )}
    </div>
  );
}
