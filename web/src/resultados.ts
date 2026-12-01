// Las vacantes de un cliente y un día en «Vacantes»: se piden solo en esa sección, la
// respuesta vieja no pisa a la nueva y, al llegar desde «Tomar vacantes», el foco va a «Copiar WhatsApp».
// P-12.10: al volver a la sección con el mismo cliente y día se sigue viendo la lista anterior hasta que llega la
// nueva (antes se borraba y quedaba «Consultando vacantes…» mientras el servidor calculaba).
// P-21.40 (R7): ya no hay botón «Recargar lista». Antes la lista solo se leía al entrar a la sección o al cambiar de
// cliente o día; el botón servía para ver lo que cambió con la sección abierta (sobre todo las «Comprobando el
// enlace…» tras un «Sirve», P-21.34). Ahora se vuelve a leer sola: cada 8 s mientras alguna se está comprobando (como
// mucho 4 min) y al volver a la pestaña del navegador si pasó más de 1 min. Estas lecturas no avisan si fallan.
import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import type { Resultados, Sesion, Notificar } from "./types";

export function useResultados(
  sesion: Sesion | null,
  selectedClient: string,
  resultDate: string,
  tab: string,
  notify: Notificar,
) {
  // La última lista recibida y de qué cliente y día es: solo se muestra si es la del cliente y día elegidos.
  const [guardada, setGuardada] = useState<{
    clave: string;
    datos: Resultados;
  } | null>(null);
  const peticionResultados = useRef(0);
  // Contrato v48: al llegar desde «Tomar vacantes» del detalle, el foco queda en «Copiar WhatsApp».
  const enfocarWhatsApp = useRef(false);
  const botonWhatsApp = useRef<HTMLButtonElement>(null);
  const [focoWhatsApp, setFocoWhatsApp] = useState(0);
  const [consultando, setConsultando] = useState(false);
  const [errorResultados, setErrorResultados] = useState(false);
  const clave = selectedClient + "|" + resultDate;
  const results = guardada?.clave === clave ? guardada.datos : null;
  const ultimaLectura = useRef(0);
  // `sinAviso`: las lecturas solas (P-21.40) no avisan ni marcan error si fallan; las pedidas por el operador, sí.
  async function leer(sinAviso: boolean) {
    const turno = ++peticionResultados.current;
    if (!sesion?.sesion) return;
    ultimaLectura.current = Date.now();
    setConsultando(true);
    if (!sinAviso) setErrorResultados(false);
    try {
      const r = await api<Resultados>(
        "/resultados?" +
          new URLSearchParams({
            ...(selectedClient ? { cliente_id: selectedClient } : {}),
            ...(resultDate ? { fecha: resultDate } : {}),
          }),
      );
      if (turno === peticionResultados.current) {
        setGuardada({ clave, datos: r });
        setErrorResultados(false);
        // Contrato v48: al llegar desde «Tomar vacantes», el foco va a «Copiar WhatsApp» con los datos de ese día.
        if (enfocarWhatsApp.current) setFocoWhatsApp((n) => n + 1);
      }
    } catch (e) {
      if (turno === peticionResultados.current && !sinAviso) {
        setErrorResultados(true);
        notify((e as Error).message, true);
      }
    } finally {
      if (turno === peticionResultados.current) {
        setConsultando(false);
        enfocarWhatsApp.current = false;
      }
    }
  }
  const cargarResultados = () => leer(false);
  // Contrato v46 (velocidad): las vacantes solo se piden en su pestaña; antes, entrar por #mensajes también las pedía.
  const enVacantes = tab === "Vacantes";
  useEffect(() => {
    if (enVacantes) cargarResultados();
  }, [selectedClient, resultDate, sesion?.sesion, enVacantes]);
  useEffect(() => {
    if (focoWhatsApp) botonWhatsApp.current?.focus();
  }, [focoWhatsApp]);
  // P-21.40 (R7): lecturas solas (ver arriba). La función más reciente se guarda en una ref para los temporizadores.
  const releer = useRef(leer);
  useEffect(() => {
    releer.current = leer;
  });
  const vueltas = useRef(0);
  useEffect(() => {
    vueltas.current = 0;
  }, [clave]);
  const comprobando = Boolean(
    enVacantes && results?.vacantes.some((v) => v.estado === "comprobando"),
  );
  useEffect(() => {
    if (!comprobando) vueltas.current = 0; // un «Sirve» nuevo vuelve a tener sus 4 min
    if (!comprobando || vueltas.current >= 30) return;
    const t = window.setTimeout(() => {
      vueltas.current += 1;
      releer.current(true);
    }, 8000);
    return () => window.clearTimeout(t);
  }, [comprobando, results]);
  useEffect(() => {
    if (!enVacantes) return;
    const alVolver = () => {
      if (
        document.visibilityState === "visible" &&
        Date.now() - ultimaLectura.current > 60_000
      )
        releer.current(true);
    };
    document.addEventListener("visibilitychange", alVolver);
    window.addEventListener("focus", alVolver);
    return () => {
      document.removeEventListener("visibilitychange", alVolver);
      window.removeEventListener("focus", alVolver);
    };
  }, [enVacantes]);
  // «Consultando vacantes…» solo cuando no hay una lista de ese cliente y día que mostrar mientras tanto.
  const loadingResults = consultando && !results;
  // Contrato v48: el servidor dice si es de un día anterior y cuántas se pueden copiar.
  const diaResultados = (results?.ejecucion?.fecha || "").slice(0, 10);
  const diaAnterior = Boolean(results?.dia_anterior);
  const paraCopiar = results?.para_copiar ?? results?.listas ?? 0;
  return {
    results,
    enfocarWhatsApp,
    botonWhatsApp,
    loadingResults,
    errorResultados,
    cargarResultados,
    diaResultados,
    diaAnterior,
    paraCopiar,
  };
}
