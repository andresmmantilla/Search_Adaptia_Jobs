// Contrato v30 y v35: dónde trabajaría (filas de ubicación) y sus zonas horarias (sale de ClienteFormulario.tsx).
import { Plus, X } from "lucide-react";
import {
  Ayuda,
  REGIONES,
  SelectorPaises,
  TagInput,
  ciudadesDe,
  utcDe,
} from "../comunes";
import type { Perfil, Ubicacion } from "../types";
import { SIN_CIUDAD, conFilas, filaSinCiudad, filasDe } from "../perfiles";

const MODALIDADES: [string, string][] = [
  ["remoto", "Remoto"],
  ["hibrido", "Híbrido"],
  ["presencial", "Presencial"],
];
// Contrato v35: zonas horarias en las que puede trabajar, con ciudades de referencia. Las antiguas se leen así.
const ZONAS: [string, string][] = [
  ["UTC-10", "Honolulu"],
  ["UTC-9", "Anchorage"],
  ["UTC-8", "Los Ángeles, Vancouver"],
  ["UTC-7", "Denver, Phoenix"],
  ["UTC-6", "Ciudad de México, Chicago, San José"],
  ["UTC-5", "Bogotá, Lima, Nueva York"],
  ["UTC-4", "Santiago, Caracas, Santo Domingo"],
  ["UTC-3", "Buenos Aires, Montevideo, São Paulo"],
  ["UTC-1", "Azores"],
  ["UTC+0", "Londres, Lisboa"],
  ["UTC+1", "Madrid, París, Berlín"],
  ["UTC+2", "Atenas, Helsinki, El Cairo"],
  ["UTC+3", "Estambul, Moscú, Nairobi"],
  ["UTC+4", "Dubái"],
  ["UTC+5", "Karachi"],
  ["UTC+5:30", "India"],
  ["UTC+7", "Bangkok, Yakarta"],
  ["UTC+8", "Singapur, Manila, Pekín"],
  ["UTC+9", "Tokio, Seúl"],
  ["UTC+10", "Sídney"],
  ["UTC+12", "Auckland"],
];
const ANTIGUAS: Record<string, string> = {
  us_este: "UTC-5",
  us_pacifico: "UTC-8",
  europa: "UTC+1",
};
const nombreZona = (z: string, vive?: number | null) => {
  const c = ZONAS.find(([v]) => v === z)?.[1];
  const base = c ? `${z.replace("-", "−")} · ${c}` : z.replace("-", "−");
  return vive == null ? base : `${base} (${diferencia(z, vive)})`;
};
// Sesión de prueba (17 nov): la zona dicha respecto a donde vive («2 h menos que donde vive»).
function horasDe(z: string) {
  const m = /^UTC([+-])(\d{1,2})(?::(\d{2}))?$/.exec(z);
  if (!m) return 0;
  const h = Number(m[2]) + Number(m[3] || 0) / 60;
  return m[1] === "-" ? -h : h;
}
function diferencia(z: string, vive: number) {
  const d = horasDe(z) - vive;
  if (d === 0) return "misma hora que donde vive";
  const n = Math.abs(d);
  const t = Number.isInteger(n)
    ? `${n} h`
    : `${Math.floor(n)} h ${Math.round((n % 1) * 60)} min`;
  return `${t} ${d > 0 ? "más" : "menos"} que donde vive`;
}

function ZonasHorarias({
  p,
  i,
  patch,
}: {
  p: Perfil;
  i: number;
  patch: (id: string, v: Partial<Perfil>) => void;
}) {
  const zonas = [
    ...new Set((p.acepta_horario || []).map((z) => ANTIGUAS[z] || z)),
  ];
  const guardar = (v: string[]) => patch(p.id, { acepta_horario: v });
  const vive = utcDe(p.vive_en);
  return (
    <div className="zonas-horarias">
      <span className="etiqueta-ayuda">
        <span className="campo-titulo" id={"zonas-" + p.id}>
          Otras zonas horarias en las que puede trabajar (opcional)
        </span>
        <Ayuda etiqueta="zonas horarias">
          La zona de donde vive siempre cuenta. Una remota que solo pide un
          horario (por ejemplo «horario de Nueva York») le llega si cruza alguna
          de estas zonas, con una hora de margen.
        </Ayuda>
      </span>
      <div
        className="zonas-lista"
        role="group"
        aria-labelledby={"zonas-" + p.id}
      >
        {zonas.map((z) => (
          <span className="chip-zona" key={z}>
            {nombreZona(z, vive)}
            <button
              type="button"
              className="icon"
              aria-label={`Quitar ${nombreZona(z)} del perfil ${i + 1}`}
              onClick={() => guardar(zonas.filter((x) => x !== z))}
            >
              <X size={13} />
            </button>
          </span>
        ))}
        {zonas.length < 12 && (
          <select
            aria-label={`Añadir zona horaria al perfil ${i + 1}`}
            value=""
            onChange={(e) =>
              e.target.value && guardar([...zonas, e.target.value])
            }
          >
            <option value="">＋ Añadir zona…</option>
            {ZONAS.filter(([v]) => !zonas.includes(v)).map(([v]) => (
              <option key={v} value={v}>
                {nombreZona(v, vive)}
              </option>
            ))}
          </select>
        )}
      </div>
    </div>
  );
}

// Contrato v30: dónde trabajaría, en filas «Ciudades · Países · modalidades». La primera es donde vive. Reemplaza a
// «se mudaría a», las casillas de países y «puede trabajar legalmente en».
export function UbicacionesPerfil({
  p,
  i,
  patch,
}: {
  p: Perfil;
  i: number;
  patch: (id: string, v: Partial<Perfil>) => void;
}) {
  const filas = filasDe(p);
  const regiones = REGIONES.map((r) => r.codigo);
  const guardar = (nuevas: Ubicacion[]) =>
    patch(p.id, conFilas(p, nuevas, regiones));
  const cambiar = (n: number, cambio: Partial<Ubicacion>) =>
    guardar(filas.map((f, k) => (k === n ? { ...f, ...cambio } : f)));
  return (
    <fieldset className="ubicaciones">
      <legend>
        ¿Dónde trabajaría?{" "}
        <Ayuda etiqueta="ubicaciones">
          Una fila por lugar. La primera es donde vive. Una vacante sirve si
          alguna fila la acepta: remota abierta a uno de sus países, o híbrida o
          presencial con oficina en uno de sus países o ciudades. Para quien
          tiene permiso de trabajo en otro país, añade una fila con ese país y
          «Remoto». Con híbrido o presencial escribe la ciudad: sin ella no
          llegan presenciales ni híbridas. Para solo remoto, la ciudad es
          opcional.
        </Ayuda>
      </legend>
      {filas.map((f, n) => (
        <div className="ubicacion-fila" key={n}>
          {/* 18 nov: la primera fila (donde vive) va sin título; las demás dicen su número. */}
          {n > 0 && (
            <span className="ubicacion-titulo">{"Ubicación " + (n + 1)}</span>
          )}
          {/* Sesión de prueba (17 nov): primero el país; después la ciudad, con sugerencias de ese país. */}
          <SelectorPaises
            visible="Países"
            etiqueta={`Países de la ubicación ${n + 1}, perfil ${i + 1}`}
            placeholder={n === 0 ? "Ej.: Colombia" : "Ej.: España o LATAM"}
            valores={f.paises}
            onChange={(v) => cambiar(n, { paises: v })}
            extra={n === 0 ? [] : REGIONES}
          />
          <TagInput
            visible="Ciudades"
            label={`Ciudades de la ubicación ${n + 1}, perfil ${i + 1}`}
            placeholder={
              f.modalidades.some((m) => m !== "remoto")
                ? f.paises.length
                  ? "Elige o escribe la ciudad de la oficina"
                  : "Escribe la ciudad de la oficina"
                : f.paises.length
                  ? "Elige o escribe una ciudad (opcional)"
                  : "Primero elige el país (opcional)"
            }
            values={f.ciudades}
            onChange={(v) => cambiar(n, { ciudades: v })}
            sugerencias={ciudadesDe(f.paises)}
            error={filaSinCiudad(f) ? SIN_CIUDAD : ""}
          />
          <div
            className="ubicacion-modos"
            role="group"
            aria-label={`Modalidades de la ubicación ${n + 1}, perfil ${i + 1}`}
          >
            {MODALIDADES.map(([v, t]) => (
              <label key={v}>
                <input
                  type="checkbox"
                  aria-label={`${t} en la ubicación ${n + 1} del perfil ${i + 1}`}
                  checked={f.modalidades.includes(v)}
                  onChange={(e) =>
                    cambiar(n, {
                      modalidades: e.target.checked
                        ? [...f.modalidades, v]
                        : f.modalidades.filter((x) => x !== v),
                    })
                  }
                />
                {t}
              </label>
            ))}
          </div>
          {n > 0 && (
            <button
              type="button"
              className="icon"
              aria-label={`Quitar la ubicación ${n + 1} del perfil ${i + 1}`}
              onClick={() => guardar(filas.filter((_, k) => k !== n))}
            >
              <X size={16} />
            </button>
          )}
        </div>
      ))}
      <div className="ubicaciones-pie">
        {filas.length < 10 && (
          <button
            type="button"
            className="text-button"
            onClick={() =>
              guardar([
                ...filas,
                { paises: [], ciudades: [], modalidades: ["remoto"] },
              ])
            }
          >
            <Plus size={15} />
            Añadir otra ubicación
          </button>
        )}
        <ZonasHorarias p={p} i={i} patch={patch} />
      </div>
    </fieldset>
  );
}
