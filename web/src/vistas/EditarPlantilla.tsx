// P-21.42 (R16 de Oscar): la plantilla con la que se arma el mensaje de WhatsApp de cada persona. Se guarda en el
// servidor (configuración del panel); el servidor la valida y arma la vista previa con datos de ejemplo.
import { useEffect, useRef, useState } from "react";
import { Loader2, RotateCcw } from "lucide-react";
import { api } from "../api";
import { Dialog } from "../comunes";
import type { Notificar } from "../types";

type Plantilla = {
  texto: string;
  defecto: string;
  variables: { nombre: string; descripcion: string }[];
};

export function EditarPlantilla({
  mensajesHoy,
  onClose,
  onGuardada,
  notify,
}: {
  mensajesHoy: number; // mensajes de hoy ya creados (sin los descartados)
  onClose: () => void;
  onGuardada: () => void;
  notify: Notificar;
}) {
  const [datos, setDatos] = useState<Plantilla | null>(null);
  const [texto, setTexto] = useState("");
  const [previa, setPrevia] = useState("");
  // Texto al que corresponde la vista previa: «Guardar» espera a que esté al día con lo escrito.
  const [previaDe, setPreviaDe] = useState<string | null>(null);
  const pregunta = useRef<HTMLHeadingElement>(null);
  const [error, setError] = useState("");
  const [preguntar, setPreguntar] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const campo = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    api<Plantilla>("/borradores/plantilla")
      .then((r) => {
        setDatos(r);
        setTexto(r.texto);
      })
      .catch((e) => {
        notify((e as Error).message, true);
        onClose();
      });
    // Solo al abrir.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // Vista previa al dejar de escribir (300 ms): la arma el servidor, con las mismas reglas que el mensaje real.
  useEffect(() => {
    if (!datos) return;
    let vigente = true;
    const t = setTimeout(() => {
      api<{ texto: string; error: string }>(
        "/borradores/plantilla/vista-previa",
        {
          method: "POST",
          body: JSON.stringify({ texto }),
        },
      )
        .then((r) => {
          if (!vigente) return;
          setPrevia(r.texto);
          setError(r.error);
          setPreviaDe(texto);
        })
        .catch((e) => vigente && setError((e as Error).message));
    }, 300);
    return () => {
      vigente = false;
      clearTimeout(t);
    };
  }, [texto, datos]);
  function insertar(nombre: string) {
    const el = campo.current;
    const pieza = "{" + nombre + "}";
    const desde = el?.selectionStart ?? texto.length;
    const hasta = el?.selectionEnd ?? texto.length;
    setTexto(texto.slice(0, desde) + pieza + texto.slice(hasta));
    requestAnimationFrame(() => {
      el?.focus();
      el?.setSelectionRange(desde + pieza.length, desde + pieza.length);
    });
  }
  async function guardar(aplicar: "hoy" | "siguientes") {
    setGuardando(true);
    try {
      const r = await api<{ rehechos: number; conservados: number }>(
        "/borradores/plantilla",
        { method: "PUT", body: JSON.stringify({ texto, aplicar }) },
      );
      notify(
        aplicar === "hoy"
          ? `Plantilla guardada. ${r.rehechos} ${r.rehechos === 1 ? "mensaje de hoy cambió" : "mensajes de hoy cambiaron"}` +
              (r.conservados
                ? `; ${r.conservados} ya abiertos, enviados, descartados o editados a mano quedaron igual.`
                : ".")
          : "Plantilla guardada. Se usará en los mensajes siguientes; los de hoy quedan como están.",
      );
      onGuardada();
      onClose();
    } catch (e) {
      notify((e as Error).message, true);
      setPreguntar(false);
    } finally {
      setGuardando(false);
    }
  }
  const sinCambios = !!datos && texto.trim() === datos.texto.trim();
  return (
    <Dialog
      ancho
      titulo="Editar plantilla"
      subtitulo="Así se arma el mensaje de WhatsApp de cada persona. Las piezas entre llaves se llenan solas."
      onClose={onClose}
    >
      {!datos ? (
        <p className="muted">
          <Loader2 size={14} className="spin" /> Cargando la plantilla…
        </p>
      ) : preguntar ? (
        <div className="plantilla-pregunta">
          <h3 id="plantilla-pregunta" ref={pregunta} tabIndex={-1}>
            ¿Cambiar también los mensajes de hoy?
          </h3>
          <p>
            Hoy ya hay {mensajesHoy}{" "}
            {mensajesHoy === 1 ? "mensaje creado" : "mensajes creados"}. Los que
            ya abriste en WhatsApp, enviaste o editaste a mano no cambian nunca,
            para no mandar nada dos veces.
          </p>
          <div
            className="dialog-actions"
            role="group"
            aria-labelledby="plantilla-pregunta"
          >
            <button
              type="button"
              className="button secondary"
              disabled={guardando}
              onClick={() => {
                setPreguntar(false);
                requestAnimationFrame(() => campo.current?.focus());
              }}
            >
              Volver
            </button>
            <button
              type="button"
              className="button secondary"
              disabled={guardando}
              onClick={() => guardar("siguientes")}
            >
              Solo a los siguientes
            </button>
            <button
              type="button"
              className="button primary"
              disabled={guardando}
              onClick={() => guardar("hoy")}
            >
              Aplicar a los de hoy
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="plantilla-editor">
            <div className="field">
              <label htmlFor="plantilla-texto">Plantilla</label>
              <textarea
                id="plantilla-texto"
                ref={campo}
                rows={10}
                value={texto}
                aria-invalid={!!error}
                aria-describedby="plantilla-error plantilla-piezas-ayuda"
                onChange={(e) => setTexto(e.target.value)}
              />
              <p id="plantilla-error" className="plantilla-error" role="alert">
                {error}
              </p>
            </div>
            <div className="plantilla-previa field">
              <label htmlFor="plantilla-previa">Vista previa (ejemplo)</label>
              <textarea
                id="plantilla-previa"
                readOnly
                rows={10}
                value={previa || "—"}
              />
            </div>
          </div>
          <fieldset className="plantilla-piezas">
            <legend>Piezas que puedes usar</legend>
            <p id="plantilla-piezas-ayuda" className="helper">
              Toca una pieza para ponerla donde está el cursor. {"{vacantes}"}{" "}
              es obligatoria. Si una pieza no tiene dato (por ejemplo, sin
              nombre), queda vacía y el mensaje sale igual.
            </p>
            <ul>
              {datos.variables.map((v) => (
                <li key={v.nombre}>
                  <button
                    type="button"
                    className="chip-pieza"
                    onClick={() => insertar(v.nombre)}
                    aria-label={`Insertar {${v.nombre}}: ${v.descripcion}`}
                  >
                    {"{" + v.nombre + "}"}
                  </button>
                  <span className="muted">{v.descripcion}</span>
                </li>
              ))}
            </ul>
          </fieldset>
          <div className="dialog-actions">
            <button
              type="button"
              className="text-button"
              disabled={texto === datos.defecto}
              onClick={() => setTexto(datos.defecto)}
            >
              <RotateCcw size={14} /> Usar la de siempre
            </button>
            <button
              type="button"
              className="button secondary"
              onClick={onClose}
            >
              Cancelar
            </button>
            <button
              type="button"
              className="button primary"
              disabled={
                !!error || sinCambios || guardando || previaDe !== texto
              }
              onClick={() => {
                if (!mensajesHoy) return guardar("siguientes");
                setPreguntar(true);
                // El botón desaparece: el foco va a la pregunta.
                requestAnimationFrame(() => pregunta.current?.focus());
              }}
            >
              Guardar
            </button>
          </div>
        </>
      )}
    </Dialog>
  );
}
