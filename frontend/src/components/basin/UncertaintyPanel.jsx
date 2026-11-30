import React from "react";

const pct = (value, digits = 0) =>
   typeof value === "number" ? `${(value * 100).toFixed(digits)}%` : "—";

const num = (value, digits = 2) =>
   typeof value === "number" ? value.toFixed(digits) : "—";

const ROBUST_LABELS = {
   robust: "robusto",
   moderate: "moderado",
   fragile: "frágil",
};

const SCENARIO_LABELS = {
   weights: "Pesos",
   inputs: "Insumos (confiança/sinal)",
   geometry: "Geometria (buffer/HAND)",
   combined: "Combinado",
};

/* Painel de incerteza/robustez da v5 congelada (ticket #25). Mostra o Monte
 * Carlo de pesos/insumos/geometria, os cenários, o top-20 instável e a regra
 * de congelamento. Clicar em um trecho seleciona no mapa/painel. */
export default function UncertaintyPanel({ uncertainty, frozen, onSelect }) {
   if (!uncertainty) return null;
   const combined = uncertainty.combined || {};
   const scenarios = uncertainty.scenarios || {};
   const reaches = Array.isArray(combined.reaches) ? combined.reaches : [];
   const top = reaches.filter(
      (r) => typeof r.baseline_rank === "number" && r.baseline_rank <= 20
   );
   const unstable = Array.isArray(combined.rank_unstable)
      ? combined.rank_unstable
      : [];
   const freeze = uncertainty.freeze || {};
   const geometry = uncertainty.geometry || {};
   const input = uncertainty.input_model || {};

   return (
      <section className="rounded-3xl border border-sky-200 bg-sky-50/60 p-4 shadow-sm sm:p-5">
         <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
               <h2
                  className="text-xl text-[#2f4538] sm:text-2xl"
                  style={{ fontFamily: '"Fraunces", serif' }}
               >
                  Incerteza e robustez
               </h2>
               <p className="mt-1 max-w-2xl text-xs leading-relaxed text-gray-600 sm:text-sm">
                  Monte Carlo semeado sobre os pesos, os insumos
                  (confiança/sinal) e a geometria (buffer/HAND). Mede a
                  estabilidade do ranking — não é acurácia. O escore pontual
                  publicado não foi ajustado.
               </p>
            </div>
            <span className="rounded-full bg-[#2f4538] px-3 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
               {frozen ? "congelada · candidata" : "incerteza"}
            </span>
         </div>

         <dl className="mt-4 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Sorteios / seed
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {uncertainty.draws?.toLocaleString?.("pt-BR") || "—"} ·{" "}
                  {uncertainty.seed ?? "—"}
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Top-20 mantido
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {pct(combined.top20_overlap_mean, 1)}
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Kendall tau
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {num(combined.kendall_tau_mean, 3)}
               </dd>
            </div>
            <div className="rounded-xl bg-white/80 p-2.5">
               <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                  Leitura
               </dt>
               <dd className="mt-0.5 text-sm text-gray-800">
                  {ROBUST_LABELS[combined.top20_robust] ||
                     combined.top20_robust ||
                     "—"}
                  {unstable.length > 0
                     ? ` · ${unstable.length} instável(is)`
                     : ""}
               </dd>
            </div>
         </dl>

         <div className="mt-3 overflow-hidden rounded-2xl border border-sky-200 bg-white/80">
            <div className="border-b border-sky-100 px-3 py-2 text-[11px] font-semibold uppercase tracking-wide text-gray-500">
               Cenários independentes
            </div>
            <table className="w-full text-left text-xs">
               <thead className="bg-sky-50/60 text-[10px] uppercase tracking-wide text-gray-400">
                  <tr>
                     <th className="px-3 py-1.5 font-medium">Eixo</th>
                     <th className="px-3 py-1.5 text-right font-medium">
                        Top-20 mantido
                     </th>
                     <th className="px-3 py-1.5 text-right font-medium">
                        Kendall tau
                     </th>
                     <th className="px-3 py-1.5 text-right font-medium">
                        Instáveis
                     </th>
                     <th className="px-3 py-1.5 text-right font-medium">
                        Leitura
                     </th>
                  </tr>
               </thead>
               <tbody className="divide-y divide-sky-100">
                  {["weights", "inputs", "geometry", "combined"].map((name) => {
                     const s = scenarios[name] || {};
                     return (
                        <tr key={name} className="text-gray-700">
                           <td className="px-3 py-1.5">
                              {SCENARIO_LABELS[name] || name}
                           </td>
                           <td className="px-3 py-1.5 text-right">
                              {pct(s.top20_overlap_mean, 1)}
                           </td>
                           <td className="px-3 py-1.5 text-right">
                              {num(s.kendall_tau_mean, 3)}
                           </td>
                           <td className="px-3 py-1.5 text-right">
                              {s.n_rank_unstable ?? "—"}
                           </td>
                           <td className="px-3 py-1.5 text-right">
                              {ROBUST_LABELS[s.top20_robust] ||
                                 s.top20_robust ||
                                 "—"}
                           </td>
                        </tr>
                     );
                  })}
               </tbody>
            </table>
         </div>

         {unstable.length > 0 && (
            <div className="mt-3 rounded-2xl border border-amber-200 bg-amber-50/80 p-3">
               <p className="text-xs font-semibold text-amber-900">
                  Trechos do top-20 com rank instável
               </p>
               <p className="mt-1 text-[11px] leading-relaxed text-amber-800">
                  Permanecem no top-20 em menos de{" "}
                  {pct(combined.stability_threshold ?? 0.9)} dos sorteios
                  combinados. Entram no planejamento como hipótese, não como
                  certeza.
               </p>
               <div className="mt-2 flex flex-wrap gap-1.5">
                  {unstable.map((row) => (
                     <button
                        key={row.id}
                        type="button"
                        onClick={() => onSelect?.(row.id)}
                        className="rounded-full border border-amber-300 bg-white px-2.5 py-1 text-[11px] text-amber-900 transition-colors hover:bg-amber-100"
                     >
                        #{row.baseline_rank} {row.id.slice(0, 16)} ·{" "}
                        {pct(row.rank_stability, 0)}
                     </button>
                  ))}
               </div>
            </div>
         )}

         <details className="mt-3 rounded-2xl border border-sky-200 bg-white/70 p-3 text-xs text-gray-700">
            <summary className="cursor-pointer font-semibold text-[#2f4538]">
               Como o Monte Carlo funciona
            </summary>
            <p className="mt-2 leading-relaxed">
               Pesos: {uncertainty.draws?.toLocaleString?.("pt-BR") || "—"}{" "}
               sorteios Dirichlet (concentração{" "}
               {uncertainty.weight_concentration ?? "—"}) em torno dos pesos
               v4. Insumos: sigma = metade da largura do intervalo bootstrap de{" "}
               {pct(input.ci_level ?? 0.9)} dividida por 1,645, aplicada aos
               componentes de severidade, regeneração, conectividade e risco.
               Geometria: {geometry.scenarios?.length || "—"} cenários
               declarados — base, buffer fixo de{" "}
               {geometry.buffer_fallback_m ?? 200} m, HAND 2 m e HAND 10 m —
               com elasticidade de severidade{" "}
               {geometry.severity_elasticity ?? 0.5}. O combinado junta os
               três eixos; o intervalo publicado é p5–p95.
            </p>
            <p className="mt-2 leading-relaxed text-gray-500">
               Limitações: {uncertainty.limitations?.slice(0, 3).join("; ")}.
               O relatório de congelamento e os hashes ficam em{" "}
               <code>freeze.json</code> e{" "}
               <code>docs/v5/09-congelamento-v5.md</code>.
            </p>
            {freeze.frozen_at && (
               <p className="mt-2 text-[11px] text-gray-500">
                  Congelada em {freeze.frozen_at}
                  {freeze.change_policy
                     ? ` · ${freeze.change_policy}`
                     : ""}
                  .
               </p>
            )}
         </details>

         <p className="mt-3 text-[10px] leading-relaxed text-gray-500">
            Top-20 = 20 primeiros por escore.{" "}
            {top.length > 0
               ? `${top.filter((r) => r.rank_stability >= 0.9).length}/${top.length} trechos do top-20 ficam acima de 90% de permanência.`
               : ""}{" "}
            Sem campo, robustez não é acurácia; o protocolo de campo valida a
            v5 congelada.
         </p>
      </section>
   );
}
