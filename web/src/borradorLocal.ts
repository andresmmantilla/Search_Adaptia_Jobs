// Borrador del formulario del cliente guardado en este navegador (sale de vistas/ClienteFormulario.tsx).
import type { Cliente, Perfil, Contacto } from "./types";

export type BorradorCliente = {
  c: Cliente;
  ps: Perfil[];
  ct: Contacto;
  guardado: number;
};
// localStorage puede no existir o fallar (ventana privada, sitio bloqueado): nunca rompe el panel.
export function leerLocal<T>(clave: string): T | null {
  try {
    const v = window.localStorage.getItem(clave);
    return v ? (JSON.parse(v) as T) : null;
  } catch {
    return null;
  }
}
export function guardarLocal(clave: string, valor: unknown) {
  try {
    window.localStorage.setItem(clave, JSON.stringify(valor));
  } catch {
    /* sin almacenamiento: se sigue sin borrador */
  }
}
export function borrarLocal(clave: string) {
  try {
    window.localStorage.removeItem(clave);
  } catch {
    /* nada que borrar */
  }
}
