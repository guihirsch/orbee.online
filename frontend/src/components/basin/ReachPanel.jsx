import React from "react";
import {
   BarChart,
   Bar,
   XAxis,
   YAxis,
   Tooltip,
   ResponsiveContainer,
} from "recharts";
import { BAND_COLORS } from "../../lib/apiV2";
import { num, pct } from "../../lib/format";
import {
   accessLabel,
   downloadFieldGeoJSON,
   downloadFieldGPX,
   formatDistance,
   placeLabel,
   slopeLabel,
} from "../../lib/fieldExport";

const TECNICA_POR_BANDA = {
   Urgente: "Engenharia natural + plantio de nativas + isolamento da área.",
   Alta: "Plantio de nativas + isolamento para conduzir a regeneração.",
   Média: "Condução da regeneração natural + monitoramento.",
   Baixa: "Monitoramento periódico; manter a cobertura atual.",
};

/* Janelas exibidas derivam dos campos que o payload realmente publica.
 * v1–v3 têm stats_pre/pos/regen (regen 2025) e não têm baseline; a v4
 * acrescenta stats_baseline e stats_regen_2025 (regen 2026). Sem fallback
 * hard-coded de 2023/2026 para versões antigas. */
function windowSeries(properties) {
   const legacy = !properties.stats_regen_2025;
   return [
      ...(properties.stats_baseline
         ? [{ chave: "stats_baseline", rotulo: "baseline 06–08/23" }]
         : []),
      { chave: "stats_pre", rotulo: "pré 01–03/24" },
      { chave: "stats_pos", rotulo: "pós 06–08/24" },
      {
         chave: "stats_regen",
         rotulo: legacy ? "regen 06–08/25" : "regen 06–08/26",
      },
   ];
}

const ROTULOS = {
   severity: "Severidade atual",
   no_regen: "Sem regeneração",
   connectivity: "Isolamento",
   risk: "Dano novo",
   cost: "Custo (inverso)",
};

/* Rótulos da confiança (ticket #7). A regra publicada em methods.json é:
 * low se n_cenas_min < 3, valid_fraction < 0,60 ou largura do CI > 0,10;
 * medium na faixa limítrofe (valid_fraction < 0,75 ou largura > 0,08);
 * high caso contrário. */
const CONFIDENCE_STYLES = {
   low: {
      rotulo: "Confiança baixa",
      bg: "#FEF3C7",
      border: "#FCD34D",
      color: "#92400E",
      dot: "#D97706",
   },
   medium: {
      rotulo: "Confiança média",
      bg: "#FEFCE8",
      border: "#FDE68A",
      color: "#854D0E",
      dot: "#CA8A04",
   },
   high: {
      rotulo: "Confiança alta",
      bg: "#F0FDF4",
      border: "#BBF7D0",
      color: "#166534",
      dot: "#16A34A",
   },
};

const fmt3 = (v) => num(v, 3);

/* Painel editorial do trecho (revisão R3 — identidade orbee).
 * Props: detail (Feature do /v2/reaches/{id}, com bloco `sr` opcional),
 *        field (bloco do field.json p/ o id, opcional), fieldMeta (doc
 *        completo, p/ attribution), onAdopt(feature), onDownload(feature),
 *        onOpenKit(feature).
 */
export default function ReachPanel({
   detail,
   field,
   fieldMeta,
   onAdopt,
   onDownload,
   onOpenKit,
}) {
   if (!detail) {
      return (
         <div className="flex h-full flex-col justify-center p-8 text-center">
            <p
               className="text-2xl text-[#2f4538]"
               style={{ fontFamily: '"Fraunces", serif' }}
            >
               Escolha um trecho
            </p>
            <p className="mt-2 text-sm text-gray-500">
               Clique em uma linha do mapa para ver o diagnóstico, a técnica
               sugerida e como agir.
            </p>
         </div>
      );
   }
   const p = detail.properties || {};
   const comp = p.components || {};
   const compData = Object.entries(comp).map(([k, v]) => ({
      nome: ROTULOS[k] || k,
      valor: v,
   }));
   const serie = windowSeries(p).map((j) => ({
      janela: j.rotulo,
      ndvi: p[j.chave]?.ndvi_mean ?? null,
      n_cenas: p[j.chave]?.n_cenas ?? null,
   }));
   const color = BAND_COLORS[p.band] || BAND_COLORS.Baixa;
   const confidenceStyle = CONFIDENCE_STYLES[p.confidence] || null;
   const ci =
      Array.isArray(p.score_ci) && p.score_ci.length === 2 ? p.score_ci : null;
   const ciWidth = ci ? Math.max(0, ci[1] - ci[0]) : null;
   const hasConfidence = Boolean(confidenceStyle && ci);
   const confidenceNotes = [];
   if (hasConfidence) {
      if (typeof p.n_cenas_min === "number") {
         confidenceNotes.push(
            `mínimo ${p.n_cenas_min} cena${p.n_cenas_min === 1 ? "" : "s"} nas janelas do escore (mínimo 3)`
         );
      }
      if (typeof p.valid_fraction === "number") {
         confidenceNotes.push(
            `cobertura válida ${pct(p.valid_fraction)} (mínimo 60%)`
         );
      }
      if (ciWidth != null) {
         confidenceNotes.push(
            `intervalo ${fmt3(ci[0])}–${fmt3(ci[1])} (largura ${fmt3(ciWidth)}; limite 0,10)`
         );
      }
   }
   const lowValid =
      !hasConfidence &&
      typeof p.valid_fraction === "number" &&
      p.valid_fraction < 0.5;
   const isRelative = p.band_method === "percentile";
   const bandDowngraded =
      isRelative && p.band_reason === "ci_crosses_alta_cutoff";
   const sensitivity = detail.sensitivity || null;
   const rankStability =
      typeof sensitivity?.rank_stability === "number"
         ? sensitivity.rank_stability
         : null;
   const topN = sensitivity?.top_n || 20;
   const inTop20 =
      typeof sensitivity?.baseline_rank === "number" &&
      sensitivity.baseline_rank <= topN;
   const rankUnstable = sensitivity?.rank_unstable === true;
   const stabilityLimit =
      typeof sensitivity?.rank_stability_threshold === "number"
         ? sensitivity.rank_stability_threshold
         : 0.9;
   const draws = sensitivity?.draws || 1000;
   const signal = p.signal_v5 || null;
   const signalSeries =
      Array.isArray(signal?.series?.years)
         ? signal.series.years.map((year, i) => ({
              ano: String(year),
              ndvi:
                 signal.series.ndvi_filled?.[i] ??
                 signal.series.ndvi?.[i] ??
                 null,
              ndmi:
                 signal.series.ndmi_filled?.[i] ??
                 signal.series.ndmi?.[i] ??
                 null,
           }))
         : [];
   const signalTrend = signal?.trend?.ndvi || null;
   const signalGap = signal?.gap_fill || null;
   const signalSar = signal?.sar || null;
   const connectivity = p.connectivity_v5 || null;
   const connectivityDistance =
      typeof connectivity?.distance_to_fragment_m === "number"
         ? connectivity.distance_to_fragment_m
         : null;
   const connectivityNearest = connectivity?.nearest_fragment || null;
   const connectivityLargest = connectivity?.largest_fragment || null;
   const connectivityComponent =
      typeof connectivity?.component === "number"
         ? connectivity.component
         : typeof p.components?.connectivity === "number"
           ? p.components.connectivity
           : null;
   const accessV5 = p.access_v5 || null;
   const costV5 = p.cost_v5 || null;
   const portfolioV5 = p.portfolio_v5 || null;
   const uncertaintyV5 = p.uncertainty_v5 || null;
   const hasCost = Boolean(accessV5 && costV5);
   const regenSignal = p.stats_regen || {};
   const fieldAccess = field?.access || null;
   const fieldPlace = field?.place || null;
   const fieldMunicipality = field?.municipality || null;
   const fieldAreas = field?.protected_areas || [];
   const fieldSlope = field?.slope || null;
   const hasField = Boolean(field);
   const protectedText = fieldAreas.length
      ? fieldAreas
           .map((a) =>
              a.name ? a.name : `${a.label || "Área protegida"} sem nome`
           )
           .join(" · ")
      : "Nenhuma no OSM num raio de 2 km";

   return (
      <div className="flex h-full flex-col gap-5 overflow-y-auto p-5 sm:p-6">
         <div>
            <div className="text-xs uppercase tracking-widest text-gray-400">
               Trecho {(p.id || "").slice(0, 18)} · {p.river || "rio"}
            </div>
            <div className="text-xs text-gray-400">
               Cobertura válida (regen):{" "}
               {typeof p.valid_fraction === "number"
                  ? `${Math.round(p.valid_fraction * 100)}% dos pixels`
                  : "—"}
            </div>
            <div className="mt-2 flex items-end gap-3">
               <span
                  className="leading-none text-[#2f4538]"
                  style={{
                     fontFamily: '"Fraunces", serif',
                     fontSize: "3rem",
                  }}
               >
                  {typeof p.score === "number" ? p.score.toFixed(2) : "—"}
               </span>
               <span
                  className="mb-1 inline-block rounded-full px-4 py-1 text-sm font-medium text-white shadow-sm"
                  style={{ backgroundColor: color }}
               >
                  {p.band || "—"}
               </span>
               {portfolioV5?.selected && (
                  <span className="mb-1 inline-block rounded-full bg-amber-500 px-3 py-1 text-xs font-semibold text-white shadow-sm">
                     Portfólio #{portfolioV5.rank}
                  </span>
               )}
            </div>
            {isRelative && (
               <p className="mt-2 text-xs leading-relaxed text-gray-500">
                  Banda <strong>relativa</strong> ao ranking desta versão:
                  top 10% Urgente · 25% Alta · 40% Média · 25% Baixa.
               </p>
            )}
         </div>

         {hasConfidence && (
            <div
               className="rounded-xl border p-3 text-xs leading-relaxed"
               style={{
                  backgroundColor: confidenceStyle.bg,
                  borderColor: confidenceStyle.border,
                  color: confidenceStyle.color,
               }}
            >
               <div className="flex flex-wrap items-center gap-2">
                  <span
                     className="inline-flex items-center gap-1.5 rounded-full border bg-white px-2.5 py-1 text-[11px] font-semibold uppercase tracking-wide"
                     style={{ borderColor: confidenceStyle.border }}
                  >
                     <span
                        className="inline-block h-2 w-2 rounded-full"
                        style={{ backgroundColor: confidenceStyle.dot }}
                     />
                     {confidenceStyle.rotulo}
                  </span>
                  <span className="font-medium">
                     Escore provável {fmt3(ci[0])}–{fmt3(ci[1])}
                  </span>
               </div>
               <p className="mt-1.5">{confidenceNotes.join(" · ")}.</p>
               <p className="mt-1 opacity-80">
                  Baixa se &lt;3 cenas, cobertura &lt;60% ou intervalo
                  &gt;0,10; média na faixa limítrofe; alta caso contrário. O
                  intervalo é um bootstrap semeado (1000×) dos pixels do
                  buffer — mede ruído de amostragem, não erro de modelo.
               </p>
            </div>
         )}

         {rankStability != null && (
            <div
               className={`rounded-xl border p-3 text-xs leading-relaxed ${
                  rankUnstable
                     ? "border-amber-200 bg-amber-50 text-amber-900"
                     : "border-sky-200 bg-sky-50 text-sky-900"
               }`}
            >
               <strong>
                  {rankUnstable
                     ? "Rank instável sob mudança de pesos."
                     : "Robustez do rank."}
               </strong>{" "}
               {inTop20 ? (
                  <>
                     Este trecho permanece no top-{topN} em{" "}
                     {pct(rankStability)} dos {draws} sorteios de pesos.
                  </>
               ) : (
                  <>
                     Fora do top-{topN} publicado, mas entra nele em{" "}
                     {pct(rankStability)} dos {draws} sorteios de pesos.
                  </>
               )}{" "}
               {rankUnstable && (
                  <>
                     Sinalizado como instável: abaixo do limite de{" "}
                     {pct(stabilityLimit)} de permanência (posição publicada{" "}
                     {sensitivity.baseline_rank}).
                  </>
               )}{" "}
               Monte Carlo Dirichlet sobre os pesos aprovados; detalhes na
               Metodologia.
            </div>
         )}

         {uncertaintyV5 && (
            <div
               className={`rounded-xl border p-3 text-xs leading-relaxed ${
                  uncertaintyV5.rank_unstable
                     ? "border-amber-200 bg-amber-50 text-amber-900"
                     : "border-emerald-200 bg-emerald-50 text-emerald-950"
               }`}
            >
               <strong>
                  {uncertaintyV5.rank_unstable
                     ? "Rank instável no Monte Carlo combinado."
                     : "Robustez no Monte Carlo combinado."}
               </strong>{" "}
               Intervalo de escore p5–p95{" "}
               <strong>
                  {fmt3(uncertaintyV5.score_interval?.[0])}–
                  {fmt3(uncertaintyV5.score_interval?.[1])}
               </strong>
               ; rank{" "}
               {uncertaintyV5.rank_interval?.[0] ?? "—"}–
               {uncertaintyV5.rank_interval?.[1] ?? "—"}; permanece no top-20
               em <strong>{pct(uncertaintyV5.rank_stability)}</strong> dos{" "}
               {uncertaintyV5.draws} sorteios combinados (seed{" "}
               {uncertaintyV5.seed}). Cenários: pesos{" "}
               {pct(uncertaintyV5.scenarios?.weights?.rank_stability)},
               insumos{" "}
               {pct(uncertaintyV5.scenarios?.inputs?.rank_stability)},
               geometria{" "}
               {pct(uncertaintyV5.scenarios?.geometry?.rank_stability)}.{" "}
               {uncertaintyV5.rank_unstable &&
                  "Abaixo do limiar publicado; trate como hipótese de planejamento. "}
               O escore pontual é o da v5 congelada e não foi ajustado; mede
               robustez, não é acurácia.
            </div>
         )}

         {bandDowngraded && (
            <div className="rounded-xl border border-sky-200 bg-sky-50 p-3 text-xs leading-relaxed text-sky-900">
               <strong>Banda relativa rebaixada por confiança.</strong>{" "}
               {ci
                  ? `O intervalo [${fmt3(ci[0])}–${fmt3(ci[1])}] cruza o corte de Alta desta versão.`
                  : "O intervalo de confiança cruza o corte de Alta desta versão."}{" "}
               Por isso o trecho não é promovido a Alta e fica em Média
               (<code>band_reason</code>); o escore pontual continua publicado.
            </div>
         )}

         {lowValid && (
            <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs leading-relaxed text-amber-900">
               Cobertura válida baixa ({Math.round(p.valid_fraction * 100)}%
               dos pixels) — trate este escore como prospecção, não
               diagnóstico.
            </div>
         )}

         <section>
            <h3
               className="mb-2 text-lg text-[#2f4538]"
               style={{ fontFamily: '"Fraunces", serif' }}
            >
               Por que aqui primeiro
            </h3>
            <div className="flex flex-col gap-2">
               {compData.map((c) => (
                  <div key={c.nome}>
                     <div className="mb-0.5 flex justify-between text-xs text-gray-600">
                        <span>{c.nome}</span>
                        <span className="font-medium">{Number(c.valor).toFixed(2)}</span>
                     </div>
                     <div className="h-2 overflow-hidden rounded-full bg-gray-100">
                        <div
                           className="h-full rounded-full transition-all duration-500"
                           style={{
                              width: `${Math.round(Number(c.valor) * 100)}%`,
                              backgroundColor: color,
                           }}
                        />
                     </div>
                  </div>
               ))}
            </div>
            <p className="mt-2 text-xs text-gray-400">
               Pesos públicos em Metodologia.
            </p>
         </section>

         <section>
            <h3
               className="mb-2 text-lg text-[#2f4538]"
               style={{ fontFamily: '"Fraunces", serif' }}
            >
               Fôlego da mata
            </h3>
            <ResponsiveContainer width="100%" height={150}>
               <BarChart data={serie} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                  <XAxis dataKey="janela" tick={{ fontSize: 11, fill: "#6b7280" }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 1]} tick={{ fontSize: 11, fill: "#6b7280" }} axisLine={false} tickLine={false} />
                  <Tooltip
                     formatter={(v) => (v == null ? "—" : Number(v).toFixed(3))}
                     contentStyle={{ borderRadius: 12, border: "1px solid #e5e7eb" }}
                  />
                  <Bar dataKey="ndvi" fill="#2f4538" radius={[8, 8, 0, 0]} />
               </BarChart>
            </ResponsiveContainer>
            {typeof p.delta_regen === "number" && (
               <p className="text-xs text-gray-500">
                  Δ regeneração: {p.delta_regen >= 0 ? "+" : ""}
                  {p.delta_regen.toFixed(3)} (mesma estação)
               </p>
            )}
            {typeof p.stats_regen_2025?.ndvi_mean === "number" && (
               <p className="text-xs text-gray-500">
                  Regen 2025 (comparação):{" "}
                  {p.stats_regen_2025.ndvi_mean.toFixed(3)}
               </p>
            )}
            <p className="mt-1 text-xs text-gray-400">
               Cenas por janela (na ordem exibida):{" "}
               {serie.map((s) => s.n_cenas ?? "—").join(" / ")} · pós ’24 é
               pós-enchente: queda pode ser soterramento, não só desmate.
            </p>
         </section>

         {signal && (
            <section className="rounded-2xl border border-sky-200 bg-sky-50/60 p-4">
               <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3
                     className="text-lg text-[#2f4538]"
                     style={{ fontFamily: '"Fraunces", serif' }}
                  >
                     Sinal 2019–2026
                  </h3>
                  <span className="rounded-full bg-[#2f4538] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
                     S1 · NDMI · EVI
                  </span>
               </div>
               <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        NDMI regen
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {fmt3(regenSignal.ndmi_mean)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        EVI regen
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {fmt3(regenSignal.evi_mean)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        SAVI regen
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {fmt3(regenSignal.savi_mean)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        SAR RVI
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {fmt3(regenSignal.sar_rvi_mean)}
                     </dd>
                  </div>
               </dl>
               {signalSeries.length > 0 && (
                  <ResponsiveContainer width="100%" height={120}>
                     <BarChart
                        data={signalSeries}
                        margin={{ top: 6, right: 4, left: -22, bottom: 0 }}
                     >
                        <XAxis
                           dataKey="ano"
                           tick={{ fontSize: 10, fill: "#6b7280" }}
                           axisLine={false}
                           tickLine={false}
                        />
                        <YAxis
                           domain={[0, 1]}
                           tick={{ fontSize: 10, fill: "#6b7280" }}
                           axisLine={false}
                           tickLine={false}
                        />
                        <Tooltip
                           formatter={(v) =>
                              v == null ? "—" : Number(v).toFixed(3)
                           }
                           contentStyle={{
                              borderRadius: 12,
                              border: "1px solid #e5e7eb",
                           }}
                        />
                        <Bar
                           dataKey="ndvi"
                           fill="#0f766e"
                           radius={[6, 6, 0, 0]}
                        />
                     </BarChart>
                  </ResponsiveContainer>
               )}
               <p className="mt-1 text-[11px] leading-relaxed text-gray-600">
                  Tendência NDVI (Theil–Sen):{" "}
                  {signalTrend?.sufficient
                     ? `${signalTrend.slope >= 0 ? "+" : ""}${Number(
                          signalTrend.slope
                       ).toFixed(4)}/ano (r² ${fmt3(signalTrend.r2)})`
                     : "série insuficiente"}
                  .{" "}
                  {signalGap
                     ? `Gap-fill: ${signalGap.n_observed} anos observados, ${signalGap.n_filled} interpolados de ${signalGap.n_years}.`
                     : ""}{" "}
                  {signalSar?.status === "ok"
                     ? `SAR em ${signalSar.n_years} anos (RVI médio ${fmt3(
                          signalSar.rvi_mean
                       )}).`
                     : "SAR insuficiente nesta janela."}
               </p>
               <p className="mt-1 text-[10px] leading-relaxed text-gray-500">
                  S2 → Landsat 30 m → interpolação só em lacuna curta; a
                  interpolação não conta como cena. NDMI/EVI/SAVI/SAR são
                  camadas interpretáveis; os pesos do escore v4 não mudam.
                  Sem campo, isto é robustez, não acurácia.
               </p>
            </section>
         )}

         {connectivity && (
            <section className="rounded-2xl border border-emerald-200 bg-emerald-50/60 p-4">
               <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3
                     className="text-lg text-[#2f4538]"
                     style={{ fontFamily: '"Fraunces", serif' }}
                  >
                     Conectividade da paisagem
                  </h3>
                  <span className="rounded-full bg-[#2f4538] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
                     MapBiomas · 1/5 km
                  </span>
               </div>
               <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Floresta 1 km
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {pct(connectivity.forest_fraction_1km)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Floresta 5 km
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {pct(connectivity.forest_fraction_5km)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Distância ao fragmento
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {connectivityDistance != null
                           ? formatDistance(connectivityDistance)
                           : "> 5 km"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Componente (isolamento)
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {connectivityComponent != null
                           ? connectivityComponent.toFixed(2)
                           : "—"}
                     </dd>
                  </div>
               </dl>
               <dl className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Manchas em 5 km
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {connectivity.n_fragments_5km ?? "—"} ·{" "}
                        {connectivity.n_components_5km ?? "—"} componentes
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Maior fragmento
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {typeof connectivityLargest?.area_ha === "number"
                           ? `${connectivityLargest.area_ha.toFixed(1)} ha`
                           : "—"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Maior componente
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {pct(connectivity.largest_component_share)} da área
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Fragmento mais próximo
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {typeof connectivityNearest?.area_ha === "number"
                           ? `${connectivityNearest.area_ha.toFixed(1)} ha`
                           : "—"}
                     </dd>
                  </div>
               </dl>
               <p className="mt-2 text-[11px] leading-relaxed text-gray-600">
                  Nesta preview o componente <code>connectivity</code> é a
                  paisagem, não o vizinho-de-rio: floresta em 1/5 km,
                  distância ao fragmento (mancha ≥ 1 ha) e grafo de manchas
                  com arestas de vão ≤ 500 m. Maior = mais isolado. A
                  normalização fixa é 50% de floresta em 1 km, 60% em 5 km,
                  500 m e a maior componente conectada.
               </p>
               <p className="mt-1 text-[10px] leading-relaxed text-gray-500">
                  MapBiomas Coleção 11 ({connectivity.source?.year || 2025}),
                  imagem pública renderizada (~30–40 m no piloto) — não é o
                  COG de 30 m. O CI do escore é herdado da v5-sinal e
                  deslocado pelo delta do componente; sem campo, isto é
                  contexto e hipótese, não acurácia.
               </p>
            </section>
         )}

         {hasCost && (
            <section className="rounded-2xl border border-amber-200 bg-amber-50/70 p-4">
               <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3
                     className="text-lg text-[#2f4538]"
                     style={{ fontFamily: '"Fraunces", serif' }}
                  >
                     Acesso e custo
                  </h3>
                  <span className="rounded-full bg-[#B45309] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
                     OSM + DEM · relativo
                  </span>
               </div>
               <dl className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Acesso mais próximo
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {accessV5.status === "ok"
                           ? `${accessLabel(accessV5)}${
                                accessV5.name ? ` (${accessV5.name})` : ""
                             } · ${formatDistance(accessV5.distance_m)}`
                           : "Sem via no raio de busca"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Declive do trecho
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {slopeLabel(accessV5.reach_slope)}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Custo relativo
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {typeof costV5.cost_units === "number"
                           ? `${costV5.cost_units.toFixed(2)} un.`
                           : "—"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Componente custo
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {typeof costV5.component === "number"
                           ? costV5.component.toFixed(2)
                           : "—"}{" "}
                        <span className="text-[10px] text-gray-500">
                           (maior = mais barato)
                        </span>
                     </dd>
                  </div>
               </dl>
               <dl className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Área restaurável
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {typeof costV5.restore_ha === "number"
                           ? `${costV5.restore_ha.toFixed(2)} ha`
                           : "—"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Benefício do portfólio
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {typeof portfolioV5?.benefit_ha === "number"
                           ? `${portfolioV5.benefit_ha.toFixed(2)} ha-eq.`
                           : "—"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        No portfólio
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {portfolioV5?.selected
                           ? `Sim · #${portfolioV5.rank}`
                           : "Não"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Referência do custo
                     </dt>
                     <dd className="mt-0.5 text-sm text-gray-800">
                        {typeof costV5.reference_units === "number"
                           ? `${costV5.reference_units.toFixed(2)} un.`
                           : "—"}
                     </dd>
                  </div>
               </dl>
               <p className="mt-2 text-[11px] leading-relaxed text-gray-600">
                  Custo = área restaurável × fator de acesso (distância à via)
                  × fator de declive (DEM ~30 m), em unidades relativas de
                  esforço. Não há tabela de custo real nem moeda; a referência
                  é o p90 da versão (heurística). O portfólio top-20
                  maximiza área ponderada por conectividade e adjacência de
                  rio sob o orçamento do top-20 individual — heurística, não
                  ótimo global.
               </p>
               <p className="mt-1 text-[10px] leading-relaxed text-gray-500">
                  Fontes: © OpenStreetMap contributors (ODbL 1.0); DEM
                  Mapzen/SRTM (~30 m, CC-BY 4.0). OSM é esparso no rural e o
                  DEM inclui dossel/edificações; sem campo, é planejamento,
                  não acurácia.
               </p>
            </section>
         )}

         {hasField && (
            <section className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
               <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3
                     className="text-lg text-[#2f4538]"
                     style={{ fontFamily: '"Fraunces", serif' }}
                  >
                     Modo campo
                  </h3>
                  <span className="rounded-full bg-[#2f4538] px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-white">
                     acesso · kit
                  </span>
               </div>
               <dl className="mt-3 grid grid-cols-1 gap-2 text-xs sm:grid-cols-2">
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Acesso mais próximo
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {fieldAccess
                           ? `${accessLabel(fieldAccess)}${
                                fieldAccess.name ? ` (${fieldAccess.name})` : ""
                             } · ${formatDistance(fieldAccess.distance_m)}`
                           : "Sem via mapeada no OSM"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Declive do trecho
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {fieldSlope?.status === "ok"
                           ? slopeLabel(fieldSlope)
                           : "DEM indisponível nesta versão"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Localidade
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {fieldPlace
                           ? `${placeLabel(fieldPlace)} · ${formatDistance(
                                fieldPlace.distance_m
                             )}`
                           : "—"}
                     </dd>
                  </div>
                  <div className="rounded-xl bg-white/80 p-2.5">
                     <dt className="text-[10px] font-semibold uppercase tracking-wide text-gray-400">
                        Áreas protegidas
                     </dt>
                     <dd className="mt-0.5 text-sm leading-snug text-gray-800">
                        {protectedText}
                     </dd>
                  </div>
               </dl>
               {fieldMunicipality && (
                  <p className="mt-2 text-[11px] text-gray-500">
                     Município de referência: {fieldMunicipality.name} ·{" "}
                     {formatDistance(fieldMunicipality.distance_m)}
                  </p>
               )}
               <div className="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
                  <button
                     type="button"
                     onClick={() => downloadFieldGPX(detail, field, fieldMeta)}
                     className="min-h-[44px] rounded-full bg-[#2f4538] px-3 text-xs font-medium text-white shadow-sm transition-colors hover:bg-[#2f4538]/80"
                  >
                     GPX do trecho
                  </button>
                  <button
                     type="button"
                     onClick={() => downloadFieldGeoJSON(detail, field, fieldMeta)}
                     className="min-h-[44px] rounded-full border border-[#2f4538]/30 px-3 text-xs font-medium text-[#2f4538] transition-colors hover:bg-[#2f4538]/10"
                  >
                     GeoJSON de campo
                  </button>
                  <button
                     type="button"
                     onClick={() => onOpenKit(detail)}
                     className="col-span-2 min-h-[44px] rounded-full border border-[#2f4538]/30 px-3 text-xs font-medium text-[#2f4538] transition-colors hover:bg-[#2f4538]/10 sm:col-span-1"
                  >
                     Kit de campo
                  </button>
               </div>
               <p className="mt-2 text-[10px] leading-relaxed text-gray-500">
                  Os arquivos levam coordenadas, acesso e o que medir — sem
                  score, banda ou rank (campo cego à banda). Fontes: OSM (ODbL)
                  e DEM ~30 m; declive é indicativo, não levantamento.
               </p>
            </section>
         )}

         {detail.sr && (
            <section className="rounded-xl bg-[#2f4538] p-4 text-sm leading-relaxed text-white shadow-sm">
               <strong style={{ fontFamily: '"Fraunces", serif' }}>
                  Visão 2,5 m disponível.
               </strong>{" "}
               Status {detail.sr.sr_status}
               {detail.sr.g1 && (
                  <>
                     {" "}· ERGAS {detail.sr.g1.ergas} · SAM {detail.sr.g1.sam}°
                     {typeof detail.sr.g1.psnr_nir === "number" &&
                        ` · PSNR ${detail.sr.g1.psnr_nir}`}
                  </>
               )}
               {detail.sr.g2 && typeof detail.sr.g2.vies_solo === "number" && (
                  <> · viés-solo {detail.sr.g2.vies_solo}</>
               )}
               . Ative a camada SR no mapa.
            </section>
         )}

          {detail.crosscheck && (
            <section className="rounded-xl border border-gray-200 bg-gray-50 p-4 text-sm leading-relaxed text-gray-700">
               <strong style={{ fontFamily: '"Fraunces", serif' }}>
                  Segunda opinião (CBERS-4A).
               </strong>{" "}
               Status {detail.crosscheck.status}
               {Array.isArray(detail.crosscheck.window) &&
                  detail.crosscheck.window.length === 2 && (
                  <> · janela {detail.crosscheck.window[0]}..{detail.crosscheck.window[1]}</>
               )}
               {typeof detail.crosscheck.delta_ndvi_mean === "number" && (
                  <>
                     {" "}· Δ NDVI {detail.crosscheck.delta_ndvi_mean >= 0 ? "+" : ""}
                     {detail.crosscheck.delta_ndvi_mean.toFixed(3)}
                  </>
               )}
               {Array.isArray(detail.crosscheck.scene_ids) && (
                  <> · {detail.crosscheck.scene_ids.length} cenas</>
               )}
               . Divergência absoluta entre sensores é esperada (DN vs
               reflectância); ver V7 na Metodologia.
            </section>
          )}

          <blockquote className="border-l-4 pl-4 text-[15px] italic leading-relaxed text-gray-700" style={{ borderColor: color }}>
            {TECNICA_POR_BANDA[p.band] || "—"}
         </blockquote>

         <div className="mt-auto flex flex-col gap-2 pt-2">
            <button
               onClick={() => onAdopt(detail)}
               className="min-h-[44px] rounded-full bg-[#2f4538] px-6 py-3 text-sm font-medium text-white shadow-sm transition-colors hover:bg-[#2f4538]/80 sm:min-h-0 sm:py-2.5"
            >
               Adotar este trecho
            </button>
            <p className="text-center text-xs leading-relaxed text-gray-500">
               A adoção de trechos estará disponível no portal completo. O
               mapa e os dados públicos continuam abertos.
            </p>
            <button
               onClick={() => onDownload(detail)}
               className="min-h-[44px] rounded-full border border-[#2f4538]/30 px-6 py-3 text-sm font-medium text-[#2f4538] transition-colors hover:bg-[#2f4538]/10 sm:min-h-0 sm:py-2.5"
            >
               Baixar GeoJSON do trecho
            </button>
            <div className="text-center text-xs text-gray-400">
               Metodologia {p.methods_version || "—"} · {p.area_ha ?? "—"} ha
               {isRelative ? " · banda relativa" : ""}
            </div>
         </div>
      </div>
   );
}
