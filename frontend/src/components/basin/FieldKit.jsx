import React, { useEffect } from "react";
import { ExternalLink, Printer, X } from "lucide-react";
import {
   accessLabel,
   formatDistance,
   placeLabel,
   reachCoordinates,
   reachLengthM,
   slopeLabel,
} from "../../lib/fieldExport";

const PROTOCOL_URL =
   "https://github.com/guihirsch/orbee.online/blob/main/docs/v5/01-protocolo-campo.md";
const KIT_URL =
   "https://github.com/guihirsch/orbee.online/blob/main/docs/v5/02-kit-campo.md";

function coordText(pt) {
   if (!pt) return "—";
   return `${Number(pt[0]).toFixed(6)}, ${Number(pt[1]).toFixed(6)}`;
}

function areaName(area) {
   if (area.name) return area.name;
   return `${area.label || "Área protegida"} sem nome no OSM`;
}

function Metric({ label, value }) {
   return (
      <div className="rounded-xl border border-[#2f4538]/10 bg-white p-2.5">
         <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
            {label}
         </dt>
         <dd className="mt-0.5 text-sm leading-snug text-gray-800">{value}</dd>
      </div>
   );
}

/* Kit de campo imprimível por trecho (ticket #18).
 *
 * Mostra só o que o protocolo v5 manda: coordenadas, acesso, localidade,
 * áreas protegidas e o que medir. Não mostra banda, score, rank nem o painel
 * de prioridade — o campo é cego à banda. */
export default function FieldKit({ feature, field, fieldMeta, onClose }) {
   useEffect(() => {
      const onKey = (e) => {
         if (e.key === "Escape") onClose();
      };
      document.addEventListener("keydown", onKey);
      return () => document.removeEventListener("keydown", onKey);
   }, [onClose]);

   if (!feature) return null;
   const p = feature.properties || {};
   const coords = reachCoordinates(feature, field);
   const access = field?.access;
   const place = field?.place;
   const municipality = field?.municipality;
   const areas = field?.protected_areas || [];
   const slope = field?.slope;
   const length = reachLengthM(feature, field);

   return (
      <div
         className="field-kit-backdrop fixed inset-0 z-50 flex items-end justify-center bg-black/45 p-0 sm:items-center sm:p-4"
         onClick={(e) => {
            if (e.target === e.currentTarget) onClose();
         }}
         role="presentation"
      >
         <div
            className="field-kit-print max-h-[92vh] w-full max-w-3xl overflow-y-auto overscroll-contain rounded-t-3xl bg-white p-4 shadow-2xl sm:rounded-3xl sm:p-8"
            role="dialog"
            aria-modal="true"
            aria-labelledby="field-kit-title"
         >
            <div className="flex items-start justify-between gap-3">
               <div>
                  <p className="text-[11px] font-semibold uppercase tracking-widest text-[#2f4538]/60">
                     OrBee · kit de campo
                  </p>
                  <h2
                     id="field-kit-title"
                     className="mt-1 text-2xl leading-tight text-[#2f4538] sm:text-3xl"
                     style={{ fontFamily: '"Fraunces", serif' }}
                  >
                     Trecho {String(p.id || "").slice(0, 18)}
                  </h2>
                  <p className="mt-1 text-xs text-gray-500">
                     {p.river || "rio"} · {fieldMeta?.version || p.methods_version || "—"} ·
                     método {fieldMeta?.methods_version || p.methods_version || "—"} ·{" "}
                     {length ? `${Math.round(length)} m` : "—"}
                  </p>
               </div>
               <div className="field-kit-no-print flex shrink-0 items-center gap-1">
                  <button
                     type="button"
                     onClick={() => window.print()}
                     className="inline-flex min-h-[40px] items-center gap-1.5 rounded-full border border-[#2f4538]/25 px-3 text-xs font-medium text-[#2f4538] hover:bg-[#2f4538]/10"
                  >
                     <Printer className="h-4 w-4" /> Imprimir
                  </button>
                  <button
                     type="button"
                     onClick={onClose}
                     aria-label="Fechar kit de campo"
                     className="inline-flex h-10 w-10 items-center justify-center rounded-full text-gray-500 hover:bg-gray-100"
                  >
                     <X className="h-5 w-5" />
                  </button>
               </div>
            </div>

            <section className="mt-5">
               <h3 className="text-sm font-semibold text-[#2f4538]">
                  1. Coordenadas (WGS84, lon/lat)
               </h3>
               <dl className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Metric label="Início" value={coordText(coords.start)} />
                  <Metric label="Meio" value={coordText(coords.middle)} />
                  <Metric label="Fim" value={coordText(coords.end)} />
                  <Metric label="Centroide" value={coordText(coords.centroid)} />
                  <Metric
                     label="Ponto de acesso"
                     value={access?.point ? coordText(access.point) : "—"}
                  />
                  <Metric
                     label="Comprimento do trecho"
                     value={length ? `~${Math.round(length)} m` : "—"}
                  />
               </dl>
            </section>

            <section className="mt-5">
               <h3 className="text-sm font-semibold text-[#2f4538]">
                  2. Acesso e logística
               </h3>
               <dl className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Metric
                     label="Via mais próxima"
                     value={
                        access
                           ? `${accessLabel(access)}${access.name ? ` (${access.name})` : ""}`
                           : "sem via mapeada"
                     }
                  />
                  <Metric
                     label="Distância até a via"
                     value={access ? formatDistance(access.distance_m) : "—"}
                  />
                  <Metric
                     label="Declive do acesso"
                     value={
                        access?.slope?.status === "ok"
                           ? slopeLabel(access.slope)
                           : "DEM indisponível (pendente #24)"
                     }
                  />
                  <Metric
                     label="Declive do trecho"
                     value={
                        slope?.status === "ok"
                           ? slopeLabel(slope)
                           : "DEM indisponível (pendente #24)"
                     }
                  />
                  <Metric
                     label="Localidade mais próxima"
                     value={
                        place
                           ? `${placeLabel(place)} · ${formatDistance(place.distance_m)}`
                           : "—"
                     }
                  />
                  <Metric
                     label="Município de referência"
                     value={
                        municipality
                           ? `${municipality.name} · ${formatDistance(municipality.distance_m)}`
                           : "—"
                     }
                  />
               </dl>
               <p className="mt-2 text-xs leading-relaxed text-gray-500">
                  A distância é a menor distância entre o trecho e a via
                  (track/unclassified/service/residential no OSM); o ponto de
                  acesso é a extremidade mais próxima. Confirme porteira,
                  estacionamento e autorização em campo.
               </p>
            </section>

            <section className="mt-5">
               <h3 className="text-sm font-semibold text-[#2f4538]">
                  3. Áreas protegidas no entorno
               </h3>
               {areas.length ? (
                  <ul className="mt-2 space-y-1.5 text-sm text-gray-700">
                     {areas.map((area) => (
                        <li
                           key={`${area.osm_type}-${area.osm_id}`}
                           className="rounded-xl border border-[#2f4538]/10 bg-[#f4f7f2] px-3 py-2"
                        >
                           <span className="font-medium">{areaName(area)}</span>
                           <span className="text-gray-500">
                              {" "}
                              · {area.inside ? "o trecho está dentro" : `a ${formatDistance(area.distance_m)}`}
                           </span>
                        </li>
                     ))}
                  </ul>
               ) : (
                  <p className="mt-2 rounded-xl border border-dashed border-gray-200 px-3 py-2 text-sm text-gray-500">
                     Nenhuma área protegida mapeada no OSM num raio de 2 km.
                  </p>
               )}
            </section>

            <section className="mt-5">
               <h3 className="text-sm font-semibold text-[#2f4538]">
                  4. O que medir
               </h3>
               <div className="mt-2 rounded-2xl border border-[#2f4538]/15 bg-[#2f4538]/5 p-3 text-sm leading-relaxed text-gray-700">
                  <p className="font-medium text-[#2f4538]">
                     3 parcelas de 10 m × 10 m no buffer ripário, no início, meio
                     e fim do trecho. Se cair em água/barranco/edificação,
                     desloque perpendicularmente até 30 m e registre.
                  </p>
                  <ul className="mt-2 list-disc space-y-1 pl-5">
                     <li>Cobertura de lenhosa nativa (%), altura média/máxima do dossel (m).</li>
                     <li>Regeneração nativa 0,5–2 m (contagem/%), exóticas gramíneas e lenhosas (%).</li>
                     <li>Solo exposto (%), erosão (nenhuma/leve/severa), água e largura do canal (m).</li>
                     <li>Uso do entorno, ameaças visíveis (gado, fogo, lixo, drenagem, corte).</li>
                     <li>Evidência de restauração (plantio, regeneração assistida, cercamento).</li>
                     <li>Desfechos: degradado (&lt;30% de nativa), necessita restauração, severidade 1–4.</li>
                     <li>Fotos 1–6 com o código visível; sem rostos, placas ou nomes.</li>
                  </ul>
                  <p className="mt-2 text-xs text-gray-500">
                     Ficha completa:{" "}
                     <a
                        href={KIT_URL}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 font-medium text-[#2f4538] underline underline-offset-2"
                     >
                        docs/v5/02-kit-campo.md
                        <ExternalLink className="h-3 w-3" />
                     </a>
                  </p>
               </div>
            </section>

            <section className="mt-4 rounded-xl border border-gray-200 bg-gray-50 p-3 text-xs leading-relaxed text-gray-600">
               <p>
                  Este kit <strong>não mostra banda, score, rank nem o painel de
                  prioridade</strong> (protocolo §3, cego à banda). Coordenadas
                  de acesso privado, nomes de proprietários e contatos ficam na
                  via confidencial.
               </p>
               <p className="mt-1">
                  Fontes: {fieldMeta?.attribution || "© OpenStreetMap contributors (ODbL 1.0); DEM: Mapzen/SRTM (~30 m)"}.
               </p>
               <p className="mt-1">
                  Protocolo pré-registrado:{" "}
                  <a
                     href={PROTOCOL_URL}
                     target="_blank"
                     rel="noreferrer"
                     className="inline-flex items-center gap-1 font-medium text-[#2f4538] underline underline-offset-2"
                  >
                     docs/v5/01-protocolo-campo.md
                     <ExternalLink className="h-3 w-3" />
                  </a>
               </p>
            </section>

            <div className="field-kit-no-print mt-4 flex justify-end">
               <button
                  type="button"
                  onClick={onClose}
                  className="min-h-[44px] rounded-full bg-[#2f4538] px-6 text-sm font-medium text-white hover:bg-[#2f4538]/80"
               >
                  Fechar
               </button>
            </div>
         </div>
      </div>
   );
}
