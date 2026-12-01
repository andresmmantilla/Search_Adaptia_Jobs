// P-21.30: «Revisar con Claude». Un clic lanza el flujo de GitHub que usa el Claude del cliente para resolver las
// pendientes claras (las dudosas quedan aquí). El botón solo aparece si el token de Claude ya está configurado.
import { useEffect, useRef, useState } from "react";
import { Bot } from "lucide-react";
import { api } from "../api";

type Corrida = { estado: string; creada: string } | null;
type Ultima = {
  estado: "lista" | "rechazada" | "fallo" | "sin_token";
  fecha: string;
  resueltas?: number;
  asignadas?: number;
  dejadas?: number;
  motivo?: string;
} | null;
type Estado = { disponible: boolean; corrida?: Corrida; ultima?: Ultima };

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
  notify: (s: string, error?: boolean) => void;
  alTerminar: () => Promise<void> | void;
}) {
  const [estado, setEstado] = useState<Estado | null>(null);
  const [pidiendo, setPidiendo] = useState(false);
  const antes = useRef(false);

  useEffect(() => {
    let vivo = true;
    let espera: ReturnType<typeof setTimeout>;
    async function mirar() {
      try {
        const e = await api<Estado>("/por-confirmar/claude");
        if (!vivo) return;
        setEstado(e);
        const corriendo = enCurso(e.corrida);
        if (antes.current && !corriendo) {
          notify(
            textoUltima(e.ultima ?? null) || "Claude terminó la revisión.",
            e.ultima?.estado !== "lista",
          );
          await alTerminar();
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
    // Se vuelve a mirar al pedir una revisión (pidiendo pasa a false).
  }, [pidiendo]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!estado?.disponible) return null;
  const corriendo = enCurso(estado.corrida);
  async function revisar() {
    setPidiendo(true);
    try {
      await api("/por-confirmar/claude", { method: "POST" });
      notify(
        "Claude empezó a revisar «Por confirmar». Tarda unos minutos; las dudosas quedarán aquí.",
      );
      antes.current = true;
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
        disabled={corriendo || pidiendo}
        title="Claude resuelve las pendientes claras; las dudosas quedan para ti"
      >
        <Bot size={15} />
        {corriendo || pidiendo
          ? "Claude está revisando…"
          : "Revisar con Claude"}
      </button>
      {!corriendo && estado.ultima && (
        <span className="helper">{textoUltima(estado.ultima)}</span>
      )}
    </span>
  );
}
