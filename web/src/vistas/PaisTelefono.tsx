// País del WhatsApp: se escribe y aparece con su bandera y su código (sale de ClienteFormulario.tsx).
import { useState } from "react";
import { nombrePais } from "../comunes";
import { CODIGOS, FRECUENTES, codigoDe } from "../telefonos";

const todosLosCodigos = [...new Set(CODIGOS.map((x) => x.pais))]
  .filter((x) => !FRECUENTES.includes(x))
  .sort((a, b) => nombrePais(a).localeCompare(nombrePais(b), "es"));

// 18 nov (pedido de Oscar): el país del WhatsApp se escribe; al escribir «Colombia», «colo» o «+57» aparece con su
// bandera y su código. Lista nativa del navegador (datalist): se usa con teclado y con lectores de pantalla.
const ordenCodigos = [...FRECUENTES, ...todosLosCodigos];
const etiquetaCodigo = (pais: string) =>
  `${bandera(pais)} ${nombrePais(pais)} +${codigoDe(pais)}`;
const plano = (t: string) =>
  t
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\p{L}\p{N}+ ]/gu, "")
    .trim()
    .toLowerCase();

export function resolverPais(texto: string): string {
  const t = plano(texto);
  if (!t) return "";
  const exacta = ordenCodigos.find((x) => plano(etiquetaCodigo(x)) === t);
  if (exacta) return exacta;
  const codigo = t.replace(/^\+/, "");
  if (/^\d{1,4}$/.test(codigo))
    return ordenCodigos.find((x) => codigoDe(x) === codigo) || "";
  const porNombre = ordenCodigos.filter((x) =>
    plano(nombrePais(x)).startsWith(t),
  );
  const igual = porNombre.find((x) => plano(nombrePais(x)) === t);
  return igual || (porNombre.length === 1 ? porNombre[0] : "");
}

export function PaisTelefono({
  valor,
  onCambio,
}: {
  valor: string;
  onCambio: (pais: string) => void;
}) {
  const [texto, setTexto] = useState(valor ? etiquetaCodigo(valor) : "");
  return (
    <>
      <input
        id="cliente-codigo"
        list="lista-codigos-pais"
        autoComplete="off"
        placeholder="Escribe el país o +57"
        value={texto}
        onChange={(e) => {
          setTexto(e.target.value);
          const pais = resolverPais(e.target.value);
          if (pais && pais !== valor) onCambio(pais);
        }}
        onBlur={() => {
          const pais = resolverPais(texto) || valor;
          setTexto(pais ? etiquetaCodigo(pais) : "");
        }}
      />
      <datalist id="lista-codigos-pais">
        {ordenCodigos.map((x) => (
          <option key={x} value={etiquetaCodigo(x)} />
        ))}
      </datalist>
    </>
  );
}

// La bandera de un país a partir de su código ISO (solo se muestra).
function bandera(codigo: string) {
  return String.fromCodePoint(
    ...[...codigo.toUpperCase()].map((l) => 0x1f1e6 + l.charCodeAt(0) - 65),
  );
}
