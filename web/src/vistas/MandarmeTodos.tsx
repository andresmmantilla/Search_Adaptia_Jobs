// P-21.40 (R2, Oscar): «Mandarme todos a mi WhatsApp» también en el Resumen, junto a «Buscar ahora». Es el mismo
// mensaje que en «Mensajes» (contrato v46): UNO solo a «Mi número», con un enlace corto por cliente. El enlace se
// prepara al mostrarse el botón, así el clic abre WhatsApp de verdad (sin ventanas bloqueadas). Nada se envía solo.
// «Mi número» se guarda en «Mensajes»; si falta, el botón lo dice y lleva allí.
import { useEffect, useState } from "react";
import { Send } from "lucide-react";
import { api } from "../api";
import type { Notificar } from "../types";

type ParaOperador = { texto: string; enlace: string; clientes: number };

export function MandarmeTodos({
  notify,
  irAMensajes,
}: {
  notify: Notificar;
  irAMensajes: () => void;
}) {
  const [paraMi, setParaMi] = useState<ParaOperador | null>(null);
  const [error, setError] = useState("");
  // Se vuelve a pedir al volver a la pestaña del panel (como mucho una vez por minuto): los mensajes pudieron cambiar y
  // los enlaces cortos valen solo hoy (Thermos).
  const [vuelta, setVuelta] = useState(0);
  useEffect(() => {
    let ultima = Date.now();
    const alVolver = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() - ultima > 60_000
      ) {
        ultima = Date.now();
        setVuelta((n) => n + 1);
      }
    };
    document.addEventListener("visibilitychange", alVolver);
    window.addEventListener("focus", alVolver);
    return () => {
      document.removeEventListener("visibilitychange", alVolver);
      window.removeEventListener("focus", alVolver);
    };
  }, []);
  useEffect(() => {
    let vigente = true;
    // Primero «Mi número» (como en Mensajes): sin él, /borradores/para-mi respondería 422 en cada visita al Resumen.
    api<{ telefono: string }>("/ajustes/operador")
      .then((o) => {
        if (!o.telefono)
          throw new Error(
            "Guarda primero tu número de WhatsApp en «Mi número», en Mensajes.",
          );
        return api<ParaOperador>("/borradores/para-mi");
      })
      .then((r) => {
        if (!vigente) return;
        setParaMi(r);
        setError("");
      })
      .catch((e) => {
        if (!vigente) return;
        setParaMi(null);
        setError((e as Error).message);
      });
    return () => {
      vigente = false;
    };
  }, [vuelta]);
  if (paraMi?.enlace)
    return (
      <a
        className="button secondary"
        href={paraMi.enlace}
        target="_blank"
        rel="noreferrer"
        title={`Un solo mensaje a tu WhatsApp con ${paraMi.clientes} ${paraMi.clientes === 1 ? "cliente" : "clientes"}`}
      >
        <Send size={15} aria-hidden="true" />
        Mandarme todos a mi WhatsApp
        <span className="sr-only"> (se abre WhatsApp)</span>
      </a>
    );
  const motivo =
    error ||
    (paraMi
      ? "Hoy no hay mensajes por enviar a clientes con WhatsApp."
      : "Preparando el mensaje…");
  return (
    <button
      type="button"
      className="button secondary"
      aria-disabled="true"
      title={motivo}
      onClick={() =>
        notify(
          motivo,
          true,
          paraMi || error
            ? { texto: "Ir a Mensajes", hacer: irAMensajes }
            : undefined,
        )
      }
    >
      <Send size={15} aria-hidden="true" />
      Mandarme todos a mi WhatsApp
    </button>
  );
}
