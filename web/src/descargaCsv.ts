// Descarga del CSV: general o de un cliente, del día elegido o de toda la base.
import { useState } from "react";
import type { Cliente, Notificar } from "./types";
import { hoyBogota } from "./comunes";

// Nombre de archivo sin tildes ni espacios: el CSV solo queda en el equipo del operador.
function slug(texto: string) {
  return (
    texto
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-|-$/g, "") || "cliente"
  );
}

export function useDescargaCsv(clientes: Cliente[], notify: Notificar) {
  const [descargandoBase, setDescargandoBase] = useState(false);
  // Reunión del 14 nov: CSV general o de un cliente, del día elegido o de toda la base, con el formato del contrato.
  const [csvFecha, setCsvFecha] = useState(hoyBogota());
  const [csvTodo, setCsvTodo] = useState(false);
  const [csvCliente, setCsvCliente] = useState("");
  const [descargandoEnlaces, setDescargandoEnlaces] = useState(false);
  // P-24.5: lo que quedó fuera del último CSV, a la vista hasta la siguiente descarga.
  const [avisoCsv, setAvisoCsv] = useState("");
  // Baja un archivo de la API («base» o «enlaces») con los filtros elegidos y devuelve sus cabeceras.
  async function bajar(tipo: "vacantes" | "enlaces", soloCliente?: string) {
    // Desde el detalle de un cliente (paso 8): las de hoy de ese cliente.
    const cliente = soloCliente ?? csvCliente,
      todo = soloCliente ? false : csvTodo,
      dia = soloCliente ? hoyBogota() : csvFecha;
    const q = new URLSearchParams();
    if (todo) q.set("todo", "true");
    else q.set("fecha", dia);
    if (cliente) q.set("cliente", cliente);
    const ruta = tipo === "vacantes" ? "/api/base.csv?" : "/api/enlaces.csv?";
    const r = await fetch(ruta + q.toString(), { credentials: "same-origin" });
    if (!r.ok)
      throw new Error("No se pudo descargar el CSV. Inténtalo de nuevo.");
    const nombreCliente = clientes.find((c) => c.id === cliente)?.nombre;
    const url = URL.createObjectURL(await r.blob());
    const enlace = document.createElement("a");
    enlace.href = url;
    enlace.download =
      tipo +
      "-" +
      (todo ? "base" : dia) +
      "-" +
      (nombreCliente ? slug(nombreCliente) : "todas") +
      ".csv";
    enlace.click();
    URL.revokeObjectURL(url);
    return r.headers;
  }
  async function descargarBase(soloCliente?: string) {
    setDescargandoBase(true);
    try {
      const h = await bajar("vacantes", soloCliente);
      const numero = (n: string) => Number(h.get(n) || 0);
      const incluidas = h.get("X-Incluidas") || "?";
      const completadas = numero("X-Completadas");
      const sinConfirmar = numero("X-Omitidas-Sin-Confirmar");
      const posts = numero("X-Omitidas-Posts");
      // Un servidor anterior solo manda X-Sin-Fila (posts y sin ficha juntos).
      const sinFicha = h.has("X-Omitidas-Sin-Ficha")
        ? numero("X-Omitidas-Sin-Ficha")
        : numero("X-Sin-Fila");
      const fuera = sinConfirmar + posts + sinFicha;
      const motivos = [
        posts ? `${posts} ${posts === 1 ? "post" : "posts"}` : "",
        sinConfirmar ? `${sinConfirmar} con el país sin confirmar` : "",
        sinFicha ? `${sinFicha} sin enlace comprobado` : "",
      ].filter(Boolean);
      const texto =
        `CSV descargado: ${incluidas} vacantes` +
        (completadas
          ? ` (${completadas} añadidas aunque no estaban en la base de entregas, como las rescatadas)`
          : "") +
        "." +
        (fuera
          ? ` Quedaron fuera ${fuera}: ${motivos.join(", ")}. Están en «Todos los enlaces».`
          : "");
      setAvisoCsv(fuera ? texto : "");
      notify(texto);
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setDescargandoBase(false);
    }
  }
  async function descargarEnlaces() {
    setDescargandoEnlaces(true);
    try {
      const h = await bajar("enlaces");
      notify(
        `Enlaces descargados: ${h.get("X-Total") || "?"}, con su estado (posts y dudosas marcadas).`,
      );
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setDescargandoEnlaces(false);
    }
  }
  return {
    descargandoBase,
    csvFecha,
    setCsvFecha,
    csvTodo,
    setCsvTodo,
    csvCliente,
    setCsvCliente,
    descargarBase,
    descargandoEnlaces,
    descargarEnlaces,
    avisoCsv,
  };
}
