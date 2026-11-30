import React from "react";

const BAND_COLORS = {
   Urgente: "#DC2626",
   Alta: "#EA580C",
   Média: "#CA8A04",
   Baixa: "#16A34A",
};

const num = (value, digits = 2) =>
   typeof value === "number" ? value.toFixed(digits) : "—";

const pct = (value, digits = 1) =>
   typeof value === "number" ? `${(value * 100).toFixed(digits)}%` : "—";

const distance = (value) =>
   typeof value === "number"
      ? value >= 1000
         ? `${(value / 1000).toFixed(1)} km`
         : `${Math.round(value)} m`
      : "—";

/* Painel do portfólio top-20 (ticket #24). Mostra o portfólio otimizado
 * sob o orçamento do top-20 individual, a comparação de área/conectividade
 * e a lista de trechos. Clicar em um trecho seleciona no mapa/painel. */
export default function PortfolioPanel({ portfolio, onSelect, frozen }) {
   if (!portfolio) return null;
   const selected = portfolio.portfolio || {};
   const individual = portfolio.individual_top20 || {};
   const gain = portfolio.gain || {};
   const rows = Array.isArray(portfolio.selected) ? portfolio.selected : [];
   const budget = portfolio.budget || {};
   const cost = portfolio.cost || {};
   const positive = (value) => typeof value === "number" && value > 0;

   return (
      <section className="rounded-3xl border border-amber-200 bg-amber-50/60 p-4 shadow-sm sm:p-5">
         <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
               <h2
                  className="text-xl text-[#2f4538] sm:text-2xl"
                  style={{ fontFamily: '"Fraunces", serif' }}
               >
                  Portfólio top-20
               </h2>
               <p className="mt-1 max-w-2xl text-xs leading-relaxed text-gray-600 sm:text-sm">
                  Seleção sob o orçamento do top-20 individual por escore:
                  maximiza área restaurada ponderada por conectividade e
                  adjacência de rio. O custo é relativo (acesso OSM + declive
                  DEM + área), sem tabela real nem moeda.
               </p>
            </div>
            <span className="rounded-full bg-[#2f4538] px-3 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
               {frozen ? "congelada" : "preview"} ·{" "}
               {budget.max_items || 20} trechos
            </span>
         </div>

         <dl className="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Orçamento
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {num(budget.units, 2)} un.
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Custo do portfólio
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {num(selected.cost_units, 2)} un.
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Área restaurável
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {num(selected.restore_ha, 1)} ha
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Valor (área + conectividade)
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {num(selected.value, 1)}
               </dd>
            </div>
         </dl>

         <div className="mt-3 grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
            <div className="rounded-xl border border-amber-200 bg-white/70 p-3">
               <p className="font-semibold text-[#2f4538]">
                  Portfólio × top-20 individual
               </p>
               <p className="mt-1 leading-relaxed text-gray-700">
                  Valor {num(individual.value, 1)} →{" "}
                  <strong>{num(selected.value, 1)}</strong> (
                  {positive(gain.value_frac) ? "+" : ""}
                  {pct(gain.value_frac)}); área{" "}
                  {num(individual.restore_ha, 1)} →{" "}
                  {num(selected.restore_ha, 1)} ha; custo{" "}
                  {num(individual.cost_units, 2)} →{" "}
                  {num(selected.cost_units, 2)} un.
               </p>
               <p className="mt-1 text-[11px] text-gray-500">
                  {gain.n_adjacent_pairs_abs >= 0 ? "+" : ""}
                  {gain.n_adjacent_pairs_abs ?? "—"} par(es) adjacente(s);{" "}
                  {gain.n_with_fragment_500m_abs >= 0 ? "+" : ""}
                  {gain.n_with_fragment_500m_abs ?? "—"} trecho(s) a ≤ 500 m
                  de fragmento; {gain.top20_overlap ?? "—"} trechos em comum.
               </p>
            </div>
            <div className="rounded-xl border border-amber-200 bg-white/70 p-3">
               <p className="font-semibold text-[#2f4538]">Leitura</p>
               <p className="mt-1 leading-relaxed text-gray-700">
                  Benefício = área restaurável + área × componente de
                  isolamento × proximidade de fragmento, com 10% de bônus
                  para trechos adjacentes no mesmo rio. O orçamento é o custo
                  do top-20 individual, para comparação justa.
               </p>
               <p className="mt-1 text-[11px] text-gray-500">
                  Heurística gulosa + busca local, não ótimo global. Sem
                  campo, é planejamento; não é acurácia.
               </p>
            </div>
         </div>

         <div className="mt-4 overflow-hidden rounded-2xl border border-amber-200 bg-white/80">
            <div className="flex items-center justify-between gap-2 border-b border-amber-100 px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-gray-500">
               <span>Trechos selecionados</span>
               <span className="text-gray-400">
                  {rows.length} · custo {num(selected.cost_units, 2)} un.
               </span>
            </div>
            <ol className="divide-y divide-amber-100">
               {rows.map((row) => (
                  <li key={row.id}>
                     <button
                        type="button"
                        onClick={() => onSelect?.(row.id)}
                        className="flex min-h-[44px] w-full items-center gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-amber-50"
                     >
                        <span className="w-6 shrink-0 text-gray-400">
                           {row.rank}
                        </span>
                        <span
                           className="h-2.5 w-2.5 shrink-0 rounded-full"
                           style={{
                              backgroundColor:
                                 BAND_COLORS[row.band] || "#6b7280",
                           }}
                        />
                        <span className="min-w-0 flex-1 truncate text-gray-700">
                           {row.id}
                        </span>
                        <span className="shrink-0 text-gray-500">
                           {num(row.restore_ha, 1)} ha ·{" "}
                           {num(row.cost_units, 2)} un. ·{" "}
                           {distance(row.distance_to_fragment_m)}
                        </span>
                     </button>
                  </li>
               ))}
            </ol>
         </div>

         <p className="mt-3 text-[10px] leading-relaxed text-gray-500">
            Fontes: OpenStreetMap (ODbL 1.0) e DEM ~30 m (Mapzen/SRTM,
            CC-BY 4.0). Custo em unidades relativas de esforço; referência{" "}
            {num(cost.reference_units, 3)} (p90 da versão). Limitações: OSM
            esparso/desatualizado, DEM com dossel/edificações, sem tabela de
            custo real e sem validação de campo.
         </p>
      </section>
   );
}
