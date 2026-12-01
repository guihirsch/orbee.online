/* Formatação numérica compartilhada do portal (pt-BR, sem dependências). */

export const num = (value, digits = 2) =>
   typeof value === "number" ? value.toFixed(digits) : "—";

export const pct = (value, digits = 0) =>
   typeof value === "number" ? `${(value * 100).toFixed(digits)}%` : "—";

export const distance = (value) =>
   typeof value === "number"
      ? value >= 1000
         ? `${(value / 1000).toFixed(1)} km`
         : `${Math.round(value)} m`
      : "—";
