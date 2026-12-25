// El mensaje de WhatsApp de un cliente: prepararlo con sus vacantes y copiarlo entero o por partes. Copiar no
// envía nada.
import { useState } from "react";
import { api } from "./api";
import type { Notificar } from "./types";

export type MensajeWhatsApp = {
  texto: string;
  vacantes: number;
  partes?: string[];
  nota?: string;
  // P-24.5: «Van 6 de 20: 14 fuera por máximo de 2 por empresa», y el máximo que se usó.
  resumen?: string;
  por_empresa?: number;
};

// P-24.5: el máximo por empresa al copiar (2 por defecto); el operador lo cambia junto a «Cuántas».
export const POR_EMPRESA = 2;

// El mensaje de un cliente y un día (sin día: el de la última búsqueda). Lo usan «Copiar WhatsApp» de Vacantes y las
// barras de los 7 días del detalle del cliente (P-21.40, R4).
export function pedirMensaje(
  clienteId: string,
  cuantas: number,
  fecha = "",
  porEmpresa = POR_EMPRESA,
) {
  const consulta = new URLSearchParams({
    cuantas: String(cuantas),
    por_empresa: String(porEmpresa),
    ...(fecha ? { fecha } : {}),
  });
  return api<MensajeWhatsApp>(
    "/whatsapp/" + encodeURIComponent(clienteId) + "?" + consulta.toString(),
  );
}

// P-21.40 (R4): copia un texto que todavía está llegando del servidor. Se entrega al portapapeles como promesa
// (ClipboardItem): así Safari no pierde el permiso del clic mientras espera. Sin ClipboardItem, se copia al llegar.
// Si `texto` falla, el error sale tal cual (es el del servidor).
export async function copiarCuandoLlegue(texto: Promise<string>) {
  if (!navigator.clipboard) {
    await texto; // primero el error del servidor, si lo hay
    throw new Error("Este navegador no deja copiar desde el panel.");
  }
  try {
    if (typeof ClipboardItem === "undefined" || !navigator.clipboard?.write)
      throw new Error("sin ClipboardItem");
    await navigator.clipboard.write([
      new ClipboardItem({
        "text/plain": texto.then((t) => new Blob([t], { type: "text/plain" })),
      }),
    ]);
  } catch {
    await navigator.clipboard.writeText(await texto);
  }
}

export function useWhatsApp(
  selectedClient: string,
  resultDate: string,
  notify: Notificar,
  setModal: (m: "whatsapp") => void,
) {
  const [mensaje, setMensaje] = useState("");
  const [copiado, setCopiado] = useState(false);
  // Contrato v43 (regla 7): el operador elige cuántas copiar; con más de 10 se copia en partes.
  const [cuantasWhats, setCuantasWhats] = useState("10");
  const [porEmpresaWhats, setPorEmpresaWhats] = useState(String(POR_EMPRESA));
  const [partesWhats, setPartesWhats] = useState<string[]>([]);
  const [parteCopiada, setParteCopiada] = useState<number | null>(null);
  const [notaWhats, setNotaWhats] = useState("");
  const [abriendoWhatsApp, setAbriendoWhatsApp] = useState(false);
  async function abrirWhatsApp() {
    // 18 nov: la carga se ve en el botón; el resto de la página sigue usable.
    setAbriendoWhatsApp(true);
    try {
      const r = await pedirMensaje(
        selectedClient,
        Math.max(1, Math.round(Number(cuantasWhats)) || 10),
        resultDate,
        // Vacío o fuera de rango vale 2 (el servidor acepta de 1 a 50).
        Math.min(
          50,
          Math.max(1, Math.round(Number(porEmpresaWhats)) || POR_EMPRESA),
        ),
      );
      if (!r.texto) {
        notify(
          r.nota || "No hay vacantes con comprobación vigente para copiar.",
          true,
        );
        return;
      }
      // P-24.5: decir la verdad en pantalla: cuántas van de cuántas y por qué faltan.
      setNotaWhats([r.resumen, r.nota].filter(Boolean).join(" "));
      setMensaje(r.texto);
      setPartesWhats(r.partes?.length ? r.partes : [r.texto]);
      setParteCopiada(null);
      setCopiado(false);
      setModal("whatsapp");
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setAbriendoWhatsApp(false);
    }
  }
  async function copiar(texto = mensaje, parte: number | null = null) {
    try {
      await navigator.clipboard.writeText(texto);
      setCopiado(parte === null);
      setParteCopiada(parte);
      notify(
        parte === null
          ? "Mensaje copiado. Ya puedes pegarlo en WhatsApp."
          : `Parte ${parte + 1} copiada. Pégala en WhatsApp y vuelve por la siguiente.`,
      );
    } catch {
      notify(
        "El navegador bloqueó el portapapeles. Selecciona el mensaje y cópialo manualmente.",
        true,
      );
    }
  }
  return {
    mensaje,
    copiado,
    cuantasWhats,
    setCuantasWhats,
    porEmpresaWhats,
    setPorEmpresaWhats,
    partesWhats,
    parteCopiada,
    notaWhats,
    abriendoWhatsApp,
    abrirWhatsApp,
    copiar,
  };
}
