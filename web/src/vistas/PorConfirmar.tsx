// Contrato v16 y v29 (lista grande, PR 3): «Por confirmar» con todas las pendientes, por páginas, en vista dividida.
// A la izquierda la lista (con el total real y el filtro por cliente); a la derecha la decisión y el aviso completo.
// Atajos con el panel de decisión enfocado: Enter acepta la sugerencia · 1 Sirve · 4 Saltar. P-21.34 (UX A3): ya no
// hay tecla que descarte («No sirve» y «Otro país» solo con su botón) y toda decisión se puede deshacer unos segundos.
import React, { useEffect, useRef, useState } from "react";
import { CheckCheck, ChevronLeft, ChevronRight } from "lucide-react";
import { api } from "../api";
import { Ayuda, Empty, REGIONES, nombrePais } from "../comunes";
import type { Revision, Revisiones, Sesion, Notificar } from "../types";
import { teclasLista } from "./Vacantes";
import { useDeshacer } from "../deshacer";
import { ItemRevision } from "./ItemRevision";
import { DecisionRevision } from "./DecisionRevision";
import {
  RevisionMasiva,
  avisarResultadoCarga,
  type EstadoCarga,
  type ResultadoCarga,
} from "./RevisionMasiva";

const POR_PAGINA = 25;

export function PorConfirmar({
  paises,
  clientes,
  notify,
  onCambio,
}: {
  paises: Sesion["paises"];
  clientes: { id: string; nombre: string }[];
  notify: Notificar;
  onCambio: (total: number) => void;
}) {
  const [datos, setDatos] = useState<Revisiones | null>(null);
  const [pagina, setPagina] = useState(1);
  const [cliente, setCliente] = useState("");
  const [elegida, setElegida] = useState("");
  const [verDecision, setVerDecision] = useState(false);
  const [elegido, setElegido] = useState<Record<string, string>>({});
  const [extras, setExtras] = useState<Record<string, string[]>>({});
  const [iguales, setIguales] = useState<Record<string, boolean>>({});
  const [ocupado, setOcupado] = useState("");
  // P-21.34: decisiones a la espera de «Deshacer» (fuera de la lista hasta que se envían o se deshacen).
  const [ocultas, setOcultas] = useState<string[]>([]);
  const { programar, aviso } = useDeshacer();
  const panel = useRef<HTMLElement>(null);
  // Marca «reenfocar»: se pone al decidir con el teclado y se atiende tras el render de la siguiente tarjeta.
  const reenfocar = useRef(false);
  useEffect(() => {
    if (!reenfocar.current) return;
    reenfocar.current = false;
    panel.current?.focus();
  }, [datos, elegida]);
  // P-21.34: una decisión diferida recarga la página y el filtro de ESE momento, y una respuesta vieja no pisa a una
  // más nueva (dos envíos seguidos recargan a la vez).
  const vista = useRef({ pagina, cliente });
  vista.current = { pagina, cliente };
  const peticion = useRef(0);
  async function cargar(p = pagina, c = cliente, indice = -1) {
    const n = ++peticion.current;
    try {
      const q = new URLSearchParams({
        pagina: String(p),
        por_pagina: String(POR_PAGINA),
      });
      if (c) q.set("cliente_id", c);
      let r = await api<Revisiones>("/revisiones?" + q);
      // Si la página quedó vacía (se decidió la última), volver a la anterior.
      if (!r.pendientes.length && p > 1) {
        q.set("pagina", String(p - 1));
        r = await api<Revisiones>("/revisiones?" + q);
        p -= 1;
      }
      if (n !== peticion.current) return;
      setDatos(r);
      setPagina(p);
      onCambio(r.en_espera ?? r.total);
      if (indice >= 0 && r.pendientes.length)
        setElegida(
          r.pendientes[Math.min(indice, r.pendientes.length - 1)].vacante_id,
        );
    } catch (e) {
      notify((e as Error).message, true);
      setDatos({ pendientes: [], total: 0, ayudan_faltantes: 0 });
    }
  }
  useEffect(() => {
    cargar(1, "");
  }, []);
  const nombre = (codigo: string) =>
    paises.find((p) => p.codigo === codigo)?.nombre ||
    REGIONES.find((r) => r.codigo === codigo)?.nombre ||
    nombrePais(codigo);
  async function decidir(r: Revision, decision: string, codigos?: string[]) {
    const pais = elegido[r.vacante_id] ?? r.sugerencia[0] ?? "";
    // Contrato v23: etiquetas adicionales (por ejemplo LATAM y Estados Unidos a la vez).
    const mas = extras[r.vacante_id] || [];
    if (decision === "sirve" && !codigos?.length && mas.length)
      codigos = [...(pais ? [pais] : []), ...mas];
    if (decision === "sirve" && !pais && !codigos?.length && !r.funciones) {
      notify("Elige el país antes de confirmar.", true);
      return;
    }
    const cuerpo = JSON.stringify({
      decision,
      paises:
        decision === "sirve" && r.funciones
          ? []
          : decision === "sirve"
            ? codigos?.length
              ? codigos
              : [pais]
            : [],
      aplicar_a_iguales: Boolean(iguales[r.vacante_id]),
    });
    const conTeclado = panel.current?.contains(document.activeElement);
    const enviar = async (despues: () => Promise<void>) => {
      const res = await api<{
        asignadas: number;
        iguales: number;
        comprobando?: number;
      }>("/revisiones/" + encodeURIComponent(r.vacante_id), {
        method: "POST",
        body: cuerpo,
      });
      const extra = res.iguales
        ? ` También se decidieron ${res.iguales} con la misma ubicación.`
        : "";
      notify(
        decision === "sirve"
          ? `Confirmada: se asignó a ${res.asignadas} cliente(s).${extra}` +
              (res.comprobando
                ? " Comprobando el enlace: quedará lista para compartir en unos segundos."
                : "")
          : decision === "saltar"
            ? "Apartada por ahora."
            : `Descartada.${extra}`,
      );
      await despues();
    };
    if (decision === "saltar") {
      // Saltar no decide nada (vuelve más tarde): se aplica al momento.
      setOcupado(r.vacante_id);
      try {
        await enviar(async () => {
          // Pasa sola a la siguiente: la que queda en el mismo lugar de la lista.
          const indice = datos?.pendientes.findIndex(
            (x) => x.vacante_id === r.vacante_id,
          );
          reenfocar.current = Boolean(conTeclado);
          await cargar(pagina, cliente, indice ?? 0);
        });
      } catch (e) {
        notify((e as Error).message, true);
      } finally {
        setOcupado("");
      }
      return;
    }
    // P-21.34 (UX A3): sale de la lista ya y pasa a la siguiente; se envía si no se deshace en unos segundos.
    const visibles = (datos?.pendientes || []).filter(
      (x) => !ocultas.includes(x.vacante_id),
    );
    const i = visibles.findIndex((x) => x.vacante_id === r.vacante_id);
    const siguiente = visibles[i + 1] || visibles[i - 1];
    const mostrar = () =>
      setOcultas((o) => o.filter((x) => x !== r.vacante_id));
    setOcultas((o) => [...o, r.vacante_id]);
    if (siguiente) setElegida(siguiente.vacante_id);
    reenfocar.current = Boolean(conTeclado);
    const titulo =
      r.titulo.length > 60 ? r.titulo.slice(0, 57) + "…" : r.titulo;
    programar({
      clave: r.vacante_id,
      texto:
        decision === "sirve"
          ? `«${titulo}»: Sirve.`
          : decision === "otro_pais"
            ? `«${titulo}»: Solo para otro país.`
            : `«${titulo}»: No sirve.`,
      alDeshacer: () => {
        mostrar();
        setElegida(r.vacante_id);
      },
      enviar: async () => {
        try {
          await enviar(() =>
            cargar(vista.current.pagina, vista.current.cliente),
          );
        } catch (e) {
          notify((e as Error).message, true);
        } finally {
          mostrar();
        }
      },
    });
  }
  async function subir(archivo: File) {
    setOcupado("csv");
    try {
      const contenido = await archivo.text();
      const r = await api<{
        aplicadas: number;
        omitidas: number;
        errores: { fila: number; motivo: string }[];
      }>("/revisiones/csv", {
        method: "POST",
        body: JSON.stringify({ contenido }),
      });
      notify(
        `Revisión aplicada: ${r.aplicadas} decididas, ${r.omitidas} sin llenar` +
          (r.errores.length
            ? `. Revisar fila ${r.errores
                .slice(0, 3)
                .map((e) => e.fila)
                .join(", ")}: ${r.errores[0].motivo}`
            : "."),
        r.errores.length > 0,
      );
      await cargar();
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setOcupado("");
    }
  }
  const [avanceCarga, setAvanceCarga] = useState("");
  function avisarResultado(r: ResultadoCarga) {
    avisarResultadoCarga(r, notify);
  }
  // 12.5: al salir de la pantalla se deja de consultar el avance (la carga sigue en el servidor y se retoma al volver).
  const montada = useRef(true);
  useEffect(() => {
    montada.current = true;
    return () => {
      montada.current = false;
    };
  }, []);
  // Contrato v19: la carga corre en segundo plano en el servidor; aquí solo se consulta su avance.
  async function esperarCarga() {
    setOcupado("todas");
    try {
      for (;;) {
        if (!montada.current) return;
        const e = await api<EstadoCarga>("/revisiones/cargar");
        if (e.estado === "en_curso") {
          setAvanceCarga(
            e.avance.total
              ? `Cargando… ${e.avance.leidas} de ${e.avance.total}`
              : e.avance.leidas
                ? `Cargando… ${e.avance.leidas} revisadas`
                : "Cargando…",
          );
          await new Promise((listo) => setTimeout(listo, 2000));
          if (!montada.current) return;
          continue;
        }
        if (e.estado === "error") notify(e.error, true);
        if (e.estado === "listo" && e.resultado) avisarResultado(e.resultado);
        break;
      }
      await cargar();
    } catch (e) {
      notify((e as Error).message, true);
    } finally {
      setOcupado("");
      setAvanceCarga("");
    }
  }
  async function cargarTodas() {
    setOcupado("todas");
    try {
      await api<EstadoCarga>("/revisiones/cargar", { method: "POST" });
    } catch (e) {
      notify((e as Error).message, true);
      setOcupado("");
      return;
    }
    await esperarCarga();
  }
  useEffect(() => {
    // Si una carga sigue corriendo (por ejemplo, tras recargar la página), retomar su avance.
    api<EstadoCarga>("/revisiones/cargar")
      .then((e) => {
        if (e.estado === "en_curso") esperarCarga();
      })
      .catch(() => undefined);
  }, []);
  const masiva = (
    <RevisionMasiva
      ocupado={ocupado}
      avanceCarga={avanceCarga}
      cargarTodas={cargarTodas}
      subir={subir}
      notify={notify}
      cargar={cargar}
    />
  );
  if (!datos) return <div className="card loading-card">Cargando…</div>;
  if (!datos.pendientes.length && !cliente)
    return (
      <Empty
        icon={CheckCheck}
        title="Todo al día"
        texto="No hay vacantes por confirmar en la bandeja. La búsqueda diaria trae las que ayudan a tus clientes; para depurar toda la base ahora, carga todas las dudosas."
        action={ocupado === "todas" ? undefined : cargarTodas}
        label="Cargar todas las dudosas de la base"
      />
    );
  const visibles = datos.pendientes.filter(
    (x) => !ocultas.includes(x.vacante_id),
  );
  const r = visibles.find((x) => x.vacante_id === elegida) || visibles[0];
  const paginas = datos.paginas || 1;
  const pais = r ? (elegido[r.vacante_id] ?? r.sugerencia[0] ?? "") : "";
  return (
    <section className="revisiones">
      {masiva}
      {aviso}
      <div className="revision-barra">
        {/* Contrato v34: el filtro «Para» va primero y las páginas siempre ocupan su lugar: nada se mueve. */}
        <div className="field revision-filtro">
          <label htmlFor="revision-cliente">Para</label>
          <select
            id="revision-cliente"
            value={cliente}
            onChange={(e) => {
              setCliente(e.target.value);
              cargar(1, e.target.value, 0);
            }}
          >
            <option value="">Todos los clientes</option>
            {clientes.map((c) => (
              <option key={c.id} value={c.id}>
                {c.nombre}
                {datos.por_cliente?.[c.id] !== undefined
                  ? ` (${datos.por_cliente[c.id]})`
                  : ""}
              </option>
            ))}
          </select>
        </div>
        <p className="helper revision-ayuda">
          <strong>
            {datos.total} {datos.total === 1 ? "pendiente" : "pendientes"}
          </strong>
          {cliente ? " de este cliente" : ""}
          {/* P-21.36 (E-UI A7): el «·» va aparte y se oculta en móvil, para que no empiece una línea. */}
          {datos.ayudan_faltantes ? (
            <>
              <span className="separador-punto" aria-hidden="true">
                ·
              </span>
              <span>
                {datos.ayudan_faltantes} ayudan a clientes que hoy no llegan a
                su meta
              </span>
            </>
          ) : null}{" "}
          <Ayuda etiqueta="cómo decidir">
            <strong>Una sola pregunta:</strong> ¿puede postularse alguien desde
            el país de alguno de tus clientes? Cada vacante trae la respuesta
            sugerida y por qué; corrige solo si la ves mal. Atajos con el panel
            de la derecha seleccionado: Enter acepta la sugerencia · 1 Sirve · 4
            Saltar. «No sirve» y «Solo para otro país» van con su botón. Cada
            decisión se puede deshacer durante unos segundos. En la lista, ↑/↓
            cambian de vacante. «Más útil hoy» marca las 10 que más ayudan a tus
            clientes.
          </Ayuda>
        </p>
        <nav className="paginas" aria-label="Páginas de Por confirmar">
          <button
            type="button"
            className="icon"
            aria-label="Página anterior"
            disabled={pagina <= 1}
            onClick={() => cargar(pagina - 1, cliente, 0)}
          >
            <ChevronLeft size={16} />
          </button>
          <span>
            Página {pagina} de {paginas}
          </span>
          <button
            type="button"
            className="icon"
            aria-label="Página siguiente"
            disabled={pagina >= paginas}
            onClick={() => cargar(pagina + 1, cliente, 0)}
          >
            <ChevronRight size={16} />
          </button>
        </nav>
      </div>
      {!r ? (
        <p className="helper">Este cliente no tiene vacantes por confirmar.</p>
      ) : (
        <div className={"dividida" + (verDecision ? " ver-ficha" : "")}>
          <ul
            className="dividida-lista"
            aria-label={`Por confirmar: página ${pagina} de ${paginas}`}
          >
            {visibles.map((x) => (
              <li key={x.vacante_id}>
                <ItemRevision
                  x={x}
                  elegida={x.vacante_id === r.vacante_id}
                  nombre={nombre}
                  onElegir={() => {
                    setElegida(x.vacante_id);
                    setVerDecision(true);
                  }}
                  onKeyDown={(e) =>
                    teclasLista(
                      e,
                      visibles.map((y) => y.vacante_id),
                      r.vacante_id,
                      setElegida,
                    )
                  }
                />
              </li>
            ))}
          </ul>
          <div className="dividida-detalle">
            <DecisionRevision
              key={r.vacante_id}
              r={r}
              panel={panel}
              ocupado={ocupado}
              pais={pais}
              paises={paises}
              nombre={nombre}
              decidir={decidir}
              onVolver={() => setVerDecision(false)}
              onPais={(v) => setElegido({ ...elegido, [r.vacante_id]: v })}
              extras={extras[r.vacante_id] || []}
              onExtras={(v) => setExtras({ ...extras, [r.vacante_id]: v })}
              igual={Boolean(iguales[r.vacante_id])}
              onIgual={(v) => setIguales({ ...iguales, [r.vacante_id]: v })}
            />
          </div>
        </div>
      )}
    </section>
  );
}
