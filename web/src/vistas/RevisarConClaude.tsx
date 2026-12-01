// P-21.30: «Revisar con Claude». Un clic lanza el flujo de GitHub que usa el Claude del cliente para resolver las
// pendientes: reparte las que sirven y descarta las que no (Oscar, 1 dic). El botón solo aparece si el token de Claude ya está configurado.
import { useEffect, useRef, useState } from "react";
import { Bot } from "lucide-react";
import { api } from "../api";
import type { Notificar } from "../types";

type Corrida = { estado: string; creada: string } | null;
type Ultima = {
  estado: "lista" | "rechazada" | "fallo" | "sin_token";
  fecha: string;
  resueltas?: number;
  asignadas?: number;
  dejadas?: number;
  motivo?: string;
} | null;
type Estado = {
  disponible: boolean;
  corrida?: Corrida;
  ultima?: Ultima;
  hoy?: number; // revisiones pedidas hoy (día de Bogotá)
  maximo?: number; // tope diario, para no agotar la suscripción
};

const ESPERA_PEDIDA = 180_000; // como «Buscar ahora»
const enCurso = (c?: Corrida) =>
  c?.estado === "en_cola" || c?.estado === "corriendo";

function textoUltima(u: Ultima) {
  if (!u) return "";
  if (u.estado === "lista")
    return `Última revisión (${u.fecha}): resolvió ${u.resueltas ?? 0}, dejó ${u.dejadas ?? 0} para ti${u.asignadas ? `, ${u.asignadas} asignadas` : ""}.`;
  if (u.estado === "rechazada")
    return `Última revisión (${u.fecha}): no se aplicó nada (${u.motivo || "respuesta no válida"}).`;
  return `Última revisión (${u.fecha}): Claude no pudo revisar. Si se repite, renueva el token (guía de traspaso).`;
}

export function RevisarConClaude({
  notify,
  alTerminar,
}: {
  notify: Notificar;
  alTerminar: () => Promise<void> | void;
}) {
  const [estado, setEstado] = useState<Estado | null>(null);
  const [pidiendo, setPidiendo] = useState(false);
  // Cada revisión pedida suma una vuelta: el sondeo vuelve a empezar y avisa al terminar.
  const [vuelta, setVuelta] = useState(0);
  const antes = useRef(false);
  // GitHub tarda unos segundos en listar la corrida pedida: hasta verla (o 3 min), cuenta como «en cola».
  const pedidaEn = useRef(0);
  const [esperando, setEsperando] = useState(false);
  const avisos = useRef({ notify, alTerminar });
  useEffect(() => {
    avisos.current = { notify, alTerminar };
  });

  useEffect(() => {
    let vivo = true;
    let espera: ReturnType<typeof setTimeout>;
    async function mirar() {
      try {
        const e = await api<Estado>("/por-confirmar/claude");
        if (!vivo) return;
        setEstado(e);
        const pedida = pedidaEn.current;
        const vista =
          !pedida ||
          (e.corrida && Date.parse(e.corrida.creada) >= pedida - 60_000);
        if (vista || Date.now() - pedida > ESPERA_PEDIDA) pedidaEn.current = 0;
        const enEspera = pedidaEn.current > 0;
        setEsperando(enEspera);
        const corriendo = enCurso(e.corrida) || enEspera;
        if (antes.current && !corriendo) {
          avisos.current.notify(
            textoUltima(e.ultima ?? null) || "Claude terminó la revisión.",
            e.ultima?.estado !== "lista",
          );
          await avisos.current.alTerminar();
        }
        antes.current = corriendo;
        if (corriendo) espera = setTimeout(mirar, 8000);
      } catch {
        if (vivo) setEstado({ disponible: false });
      }
    }
    mirar();
    return () => {
      vivo = false;
      clearTimeout(espera);
    };
  }, [vuelta]);

  if (!estado?.disponible) return null;
  const corriendo = enCurso(estado.corrida) || esperando;
  const agotado =
    estado.maximo !== undefined && (estado.hoy ?? 0) >= estado.maximo;
  async function revisar() {
    setPidiendo(true);
    try {
      await api("/por-confirmar/claude", { method: "POST" });
      notify(
        "Claude empezó a revisar «Por confirmar». Tarda unos minutos; las dudosas quedarán aquí.",
      );
      antes.current = true;
      pedidaEn.current = Date.now();
      setVuelta((v) => v + 1);
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setPidiendo(false);
    }
  }
  return (
    <span className="revisar-claude">
      <button
        className="button secondary"
        onClick={revisar}
        disabled={corriendo || pidiendo || agotado}
        title="Claude revisa todas las pendientes: reparte las que sirven y descarta las que no"
      >
        <Bot size={15} />
        {corriendo || pidiendo
          ? "Claude está revisando…"
          : "Revisar con Claude"}
      </button>
      {!corriendo && estado.ultima && (
        <span className="helper">{textoUltima(estado.ultima)}</span>
      )}
      {!corriendo && estado.maximo !== undefined && (
        <span className="helper">
          {agotado
            ? `Hoy ya se hicieron las ${estado.maximo} revisiones del día (el máximo, para no agotar tu suscripción de Claude). Vuelve mañana.`
            : `Hoy: ${estado.hoy ?? 0} de ${estado.maximo} revisiones.`}
        </span>
      )}
    </span>
  );
}
