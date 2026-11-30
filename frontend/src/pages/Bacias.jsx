import React, { useCallback, useEffect, useRef, useState } from "react";
import BasinMap from "../components/basin/BasinMap";
import ReachPanel from "../components/basin/ReachPanel";
import FieldKit from "../components/basin/FieldKit";
import PortfolioPanel from "../components/basin/PortfolioPanel";
import UncertaintyPanel from "../components/basin/UncertaintyPanel";
import AuthModal from "../components/AuthModal";
import useAuth from "../hooks/useAuth";
import {
   BAND_COLORS,
   V2_STATIC,
   getField,
   getManifest,
   getMethods,
   getPortfolio,
   getReach,
   getReaches,
   getSrSummary,
   getTilejson,
   getUncertainty,
   getValidation,
   listBasins,
} from "../lib/apiV2";

const SEGMENTOS = [
   { value: "", label: "Todas" },
   { value: "Média", label: "Média+" },
   { value: "Alta", label: "Alta+" },
   { value: "Urgente", label: "Urgente" },
];

const WINDOW_LABELS = {
   baseline: "baseline",
   pre: "pré",
   pos: "pós",
   regen_2025: "regen 2025",
   regen: "regen",
};

function windowLabel([ini, fim]) {
   const month = (d) => String(d || "").slice(5, 7);
   const year = (d) => String(d || "").slice(2, 4);
   return `${month(ini)}–${month(fim)}/${year(fim)}`;
}

function formatCutoff(value) {
   return typeof value === "number" ? value.toFixed(3) : "—";
}

const ROBUST_LABELS = {
   robust: "robusto",
   moderate: "moderado",
   fragile: "frágil",
};

const pct = (value) =>
   typeof value === "number" ? `${Math.round(value * 100)}%` : "—";

/* Janelas do manifest na ordem metodológica. Payloads v1–v3 não declaram
 * janelas; nesse caso não há o que renderizar (sem fallback hard-coded). */
function formatWindows(windows) {
   if (!windows || !Object.keys(windows).length) return "";
   const order = ["baseline", "pre", "pos", "regen_2025", "regen"];
   return order
      .filter((k) => Array.isArray(windows[k]) && windows[k].length === 2)
      .map((k) => `${WINDOW_LABELS[k]} ${windowLabel(windows[k])}`)
      .join(" · ");
}

/* Separa a consistência (V1–V6 + V8–V12) do V7 (crosscheck CBERS) quando o
 * payload traz `validation.checks`. Sem checks (payload antigo), o modal
 * mantém o texto único de antes. */
function splitValidationVerdicts(validation) {
   const checks = Array.isArray(validation?.checks) ? validation.checks : null;
   if (!checks) return null;
   const count = (list, status) =>
      list.filter((c) => c.status === status).length;

   const consistency = checks.filter((c) => c.gate !== "V7");
   const consistencyFail = count(consistency, "FAIL");
   const consistencyWarn = count(consistency, "WARN");
   const consistencyVerdict =
      consistencyFail > 0
         ? "FAIL"
         : consistencyWarn > 0
           ? "PASS_WITH_WARNS"
           : "PASS";

   const v7 = checks.filter((c) => c.gate === "V7");
   const v7Reach = v7.filter((c) =>
      String(c.detail || "").startsWith("reach_")
   );
   const spearmanDetail = v7.find((c) =>
      /Spearman/i.test(String(c.detail || ""))
   );
   const spearmanMatch = String(spearmanDetail?.detail || "").match(
      /Spearman\s+([\d.,]+)/i
   );
   const spearman = spearmanMatch
      ? Number(spearmanMatch[1].replace(",", "."))
      : null;

   return {
      consistency: {
         n: consistency.length,
         fail: consistencyFail,
         warn: consistencyWarn,
         verdict: consistencyVerdict,
      },
      v7: {
         n: v7.length,
         reach: v7Reach.length,
         fail: count(v7Reach, "FAIL"),
         warn: count(v7Reach, "WARN"),
         pass: count(v7Reach, "PASS"),
         spearman,
      },
   };
}

/* Portal comunitário de bacias — revisão R4 (identidade orbee).
 * Leitura PÚBLICA (sem login); login só ao "adotar um trecho".
 */
export default function Bacias() {
   const { isAuthenticated, apiRequest } = useAuth();
   const [basins, setBasins] = useState([]);
   const [basin, setBasin] = useState("pardo");
   const [version, setVersion] = useState("");
   const [versions, setVersions] = useState([]);
   const [previewVersions, setPreviewVersions] = useState([]);
   const [frozenVersions, setFrozenVersions] = useState([]);
   const [bandFilter, setBandFilter] = useState("");
   const [reaches, setReaches] = useState(null);
   const [selectedId, setSelectedId] = useState(null);
   const [detail, setDetail] = useState(null);
   const [srOn, setSrOn] = useState(false);
   const [srOpacity, setSrOpacity] = useState(0.85);
   const [srTiles, setSrTiles] = useState(null);
   const [baseLayer, setBaseLayer] = useState("sat");
   const [methods, setMethods] = useState(null);
   const [manifest, setManifest] = useState(null);
   const [srInfo, setSrInfo] = useState(null);
   const [validation, setValidation] = useState(null);
   const [field, setField] = useState(null);
   const [portfolio, setPortfolio] = useState(null);
   const [portfolioOn, setPortfolioOn] = useState(true);
   const [uncertainty, setUncertainty] = useState(null);
   const [kitFeature, setKitFeature] = useState(null);
   const [showMethods, setShowMethods] = useState(false);
   const [error, setError] = useState("");
   const [loading, setLoading] = useState(true);
   const [showAuth, setShowAuth] = useState(false);
   const [notice, setNotice] = useState("");
   const pendingAdopt = useRef(null);
   const panelRef = useRef(null);

   useEffect(() => {
      listBasins()
         .then((all) => {
            setBasins(all);
            const b = all.find((x) => x.basin === basin) || all[0];
            if (b) {
               setBasin(b.basin);
               setVersions(b.versions || []);
               setPreviewVersions(
                  b.previews || (b.preview ? [b.preview] : [])
               );
               setFrozenVersions(
                  b.frozen || (b.candidate ? [b.candidate] : [])
               );
               setVersion(b.latest || "");
            }
            setLoading(false);
         })
         .catch((e) => {
            setError(e.message);
            setLoading(false);
         });
      // eslint-disable-next-line react-hooks/exhaustive-deps
   }, []);

   useEffect(() => {
      if (!basin) return;
      setLoading(true);
      setSelectedId(null);
      setDetail(null);
      setSrTiles(null);
      getReaches({ basin, version: version || undefined, band: undefined, min_priority: bandFilter || undefined })
         .then((fc) => {
            setReaches(fc);
            setError("");
         })
         .catch((e) => setError(e.message))
         .finally(() => setLoading(false));
   }, [basin, version, bandFilter]);

   /* Modo campo (ticket #18): artefato aditivo por versão. v1–v3 não têm
    * field.json e continuam renderizando só o payload antigo. */
   useEffect(() => {
      if (!basin || !version) return undefined;
      let alive = true;
      setField(null);
      setKitFeature(null);
      getField({ basin, version })
         .then((doc) => {
            if (alive) setField(doc);
         })
         .catch(() => {
            if (alive) setField(null);
         });
      return () => {
         alive = false;
      };
   }, [basin, version]);

   /* Portfólio top-20 (ticket #24): artefato aditivo por versão. Sem o
    * arquivo, o painel e a camada do mapa não aparecem. */
   useEffect(() => {
      if (!basin || !version) return undefined;
      let alive = true;
      setPortfolio(null);
      getPortfolio({ basin, version })
         .then((doc) => {
            if (alive) setPortfolio(doc);
         })
         .catch(() => {
            if (alive) setPortfolio(null);
         });
      return () => {
         alive = false;
      };
   }, [basin, version]);

   /* Incerteza/robustez da v5 congelada (ticket #25): artefato aditivo.
    * Versões antigas não têm `uncertainty.json` e simplesmente não mostram
    * o painel. */
   useEffect(() => {
      if (!basin || !version) return undefined;
      let alive = true;
      setUncertainty(null);
      getUncertainty({ basin, version })
         .then((doc) => {
            if (alive) setUncertainty(doc);
         })
         .catch(() => {
            if (alive) setUncertainty(null);
         });
      return () => {
         alive = false;
      };
   }, [basin, version]);

   const selectReach = useCallback(
      (id) => {
         setSelectedId(id);
         setDetail(null);
         setSrTiles(null);
         getReach(id, { basin, version: version || undefined })
            .then((f) => {
               setDetail(f);
               if (f.sr && f.sr.sr_status === "PASS") {
                  getTilejson({ basin, reach_id: id, version: version || undefined })
                     .then((tj) => setSrTiles(tj.tiles[0]))
                     .catch(() => setSrTiles(null));
               }
            })
            .catch((e) => setError(e.message));
      },
      [basin, version]
   );

   /* No mobile o painel fica abaixo do mapa: quando o detalhe chega,
    * rola até o painel (desktop mantém a coluna ao lado, sem rolagem). */
   useEffect(() => {
      if (!detail) return;
      if (
         typeof window !== "undefined" &&
         window.matchMedia("(max-width: 1023px)").matches
      ) {
         panelRef.current?.scrollIntoView({
            behavior: "smooth",
            block: "start",
         });
      }
   }, [detail]);

   const doAdopt = useCallback(
      async (feature) => {
         const p = feature.properties || {};
         const [lon, lat] = (() => {
            try {
               const flat = [];
               const walk = (c) =>
                  typeof c[0] === "number" ? flat.push(c) : c.forEach(walk);
               walk(feature.geometry.coordinates);
               const n = flat.length || 1;
               return [
                  flat.reduce((a, c) => a + c[0], 0) / n,
                  flat.reduce((a, c) => a + c[1], 0) / n,
               ];
            } catch {
               return [null, null];
            }
         })();
         try {
            await apiRequest("/observations/", {
               method: "POST",
               body: JSON.stringify({
                  location: `Trecho ${p.id} — bacia ${basin} (prioridade ${p.band}, score ${p.score})`,
                  description: `Quero adotar o trecho ${p.id} (rio ${p.river}, banda ${p.band}, score ${p.score}). Técnica sugerida e metodologia em /bacias.`,
                  observation_type: "vegetation",
                  latitude: lat,
                  longitude: lon,
               }),
            });
            setNotice("Trecho adotado! Sua intenção foi registrada como observação.");
         } catch (e) {
            setNotice(`Não foi possível registrar: ${e.message}`);
         }
      },
      [apiRequest, basin]
   );

   const adopt = useCallback(
      (feature) => {
         if (V2_STATIC) {
            setNotice(
               "Versão demonstrativa (dados abertos, sem login): a adoção de trechos entra no ar com o portal completo."
            );
            return;
         }
         if (!isAuthenticated) {
            pendingAdopt.current = feature;
            setShowAuth(true);
            return;
         }
         doAdopt(feature);
      },
      [isAuthenticated, doAdopt]
   );

   const downloadReach = useCallback((feature) => {
      const blob = new Blob([JSON.stringify(feature, null, 2)], {
         type: "application/geo+json",
      });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${feature.properties?.id || "trecho"}.geojson`;
      a.click();
      URL.revokeObjectURL(a.href);
   }, []);

   const openMethods = useCallback(() => {
      const pv = { basin, version: version || undefined };
      if (!methods) {
         getMethods(pv)
            .then(setMethods)
            .catch((e) => setError(e.message));
      }
      if (!manifest) {
         getManifest(pv)
            .then(setManifest)
            .catch(() => setManifest(null));
      }
      if (!srInfo) {
         getSrSummary(pv)
            .then(setSrInfo)
            .catch(() => setSrInfo(null));
      }
      if (!validation) {
         getValidation(pv).then(setValidation);
      }
      setShowMethods(true);
   }, [methods, manifest, srInfo, validation, basin, version]);

   const validationSplit = splitValidationVerdicts(validation);
   const sensitivity = validation?.sensitivity || null;
   const selectedField = selectedId
      ? field?.reaches?.[selectedId] || null
      : null;
   const relativeBands = Boolean(
      reaches?.features?.some(
         (f) => f.properties?.band_method === "percentile"
      )
   );
   const windowsText = formatWindows(manifest?.windows || methods?.windows);
   const hasBaseline = Boolean(
      manifest?.baseline_window || methods?.baseline_window
   );
   const hasConfidence = Boolean(
      manifest?.confidence || methods?.confidence
   );

   return (
      <div className="bg-gradient-to-b from-white via-[#f4f7f2] to-white">
         <div className="mx-auto flex max-w-7xl flex-col gap-4 px-4 py-8 sm:gap-5 sm:px-6 sm:py-10">
            {/* Cabeçalho editorial */}
            <div className="max-w-3xl">
                <span className="inline-block rounded-full bg-[#2f4538]/10 px-3 py-1 text-[11px] font-medium uppercase tracking-widest text-[#2f4538] sm:px-4 sm:text-xs">
                   Portal comunitário · {basin === "taquari" ? "Vale do Taquari" : `Bacia do ${basin}`}
                </span>
               <h1
                  className="mt-3 text-3xl leading-tight text-[#2f4538] sm:text-4xl lg:text-5xl"
                  style={{ fontFamily: '"Fraunces", serif' }}
               >
                  Onde cada real de restauração rende mais
               </h1>
               <p className="mt-2 max-w-xl text-sm leading-relaxed text-gray-600 sm:mt-3 sm:text-[15px]">
                  Trechos de mata ciliar diagnosticados por satélite e ordenados
                  por prioridade, com metodologia aberta. Recursos são finitos —
                  o mapa mostra onde agir primeiro.
               </p>
            </div>

            {error && (
               <div className="rounded-xl bg-red-50 p-3 text-sm text-red-700">
                  {error}
               </div>
            )}
            {notice && (
               <div className="rounded-xl bg-green-50 p-3 text-sm text-green-800">
                  {notice}
               </div>
            )}
            {version && frozenVersions.includes(version) && (
               <div className="rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-sm leading-relaxed text-emerald-950">
                  <strong>v5 congelada (candidata):</strong> a v5 final parte
                  da v5-portfolio e publica a incerteza de pesos, insumos
                  (confiança/sinal) e geometria (buffer/HAND), com intervalo
                  p5–p95 e rank stability por trecho. O escore, as bandas, os
                  componentes e o portfólio são os da v5-portfolio — só campos
                  aditivos. A <strong>v4 continua latest</strong>; a promoção
                  é decidida pelo campo, sem reajustar o alvo. Nenhum peso ou
                  corte muda depois do congelamento; ajuste exige v6.{" "}
                  <a
                     className="underline"
                     href="https://github.com/guihirsch/orbee.online/blob/feat/metodologia-v5/v2_validation/relatorio_v5_final.md"
                     target="_blank"
                     rel="noreferrer"
                  >
                     Relatório de incerteza e congelamento
                  </a>
                  .
               </div>
            )}

            {version && previewVersions.includes(version) && (
               <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm leading-relaxed text-amber-900">
                  {version === "v5-portfolio" ? (
                     <>
                        <strong>Preview {version}:</strong> custo/acesso por
                        trecho (distância à via OSM + declive DEM) e portfólio
                        top-20 otimizado por conectividade/área sob o
                        orçamento do top-20 individual. O componente{" "}
                        <code>cost</code> deixa a heurística de área e passa a
                        ser o custo transparente em unidades relativas (sem
                        tabela real nem moeda); os demais componentes e pesos
                        ficam iguais. A v4 continua <em>latest</em>.{" "}
                        <a
                           className="underline"
                           href="https://github.com/guihirsch/orbee.online/blob/feat/metodologia-v5/v2_validation/relatorio_v4_v5_portfolio.md"
                           target="_blank"
                           rel="noreferrer"
                        >
                           Relatório de custo/acesso e portfólio
                        </a>
                        .
                     </>
                  ) : version === "v5-conectividade" ? (
                     <>
                        <strong>Preview {version}:</strong> conectividade de
                        paisagem MapBiomas (floresta em 1/5 km, distância ao
                        fragmento e grafo de manchas) substituindo o
                        vizinho-de-rio no componente <code>connectivity</code>.
                        Os pesos v4 e os demais componentes ficam iguais; a
                        v4 continua <em>latest</em>.{" "}
                        <a
                           className="underline"
                           href="https://github.com/guihirsch/orbee.online/blob/feat/metodologia-v5/v2_validation/relatorio_v4_v5_conectividade.md"
                           target="_blank"
                           rel="noreferrer"
                        >
                           Relatório de conectividade e ablação
                        </a>
                        .
                     </>
                  ) : version === "v5-sinal" ? (
                     <>
                        <strong>Preview {version}:</strong> Sentinel-1 RTC
                        (VV/VH), NDMI/EVI/SAVI, série 2019–2026 e
                        preenchimento de lacunas (S2 → Landsat →
                        interpolação curta). O escore v4 não muda de pesos;
                        o sinal muda as observações. A cobertura é um piloto
                        declarado; a v4 continua <em>latest</em>.{" "}
                        <a
                           className="underline"
                           href="https://github.com/guihirsch/orbee.online/blob/feat/metodologia-v5/v2_validation/relatorio_v4_v5_sinal.md"
                           target="_blank"
                           rel="noreferrer"
                        >
                           Relatório de sinal e ablação
                        </a>
                        .
                     </>
                  ) : (
                     <>
                        <strong>Preview {version}:</strong> buffer ripário
                        variável pela largura do leito, HAND do Copernicus DEM
                        GLO-30 e máscaras de
                        água/urbano/estrada/infraestrutura. A cobertura é um
                        piloto declarado no relatório; a v4 continua
                        publicada como <em>latest</em>.{" "}
                        <a
                           className="underline"
                           href="https://github.com/guihirsch/orbee.online/blob/feat/metodologia-v5/v2_validation/relatorio_v4_v5_geometria.md"
                           target="_blank"
                           rel="noreferrer"
                        >
                           Relatório de cobertura e ablação
                        </a>
                        .
                     </>
                  )}
               </div>
            )}

            {/* Barra de controles — 2 colunas no mobile, pill no desktop */}
            <div className="grid grid-cols-2 gap-2 rounded-2xl border border-gray-200 bg-white/80 p-3 shadow-sm backdrop-blur sm:flex sm:flex-wrap sm:items-center sm:rounded-full sm:px-3 sm:py-2">
               <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-gray-500 sm:flex-row sm:items-center sm:gap-2 sm:text-sm sm:font-normal sm:text-gray-600">
                  Bacia
                  <select
                     id="bacia-select"
                     name="bacia"
                     value={basin}
                     onChange={(e) => setBasin(e.target.value)}
                     className="h-11 w-full min-w-0 rounded-full border border-gray-200 bg-white px-3 text-sm text-gray-800 focus:border-[#2f4538] focus:outline-none sm:h-auto sm:w-auto sm:py-1.5"
                  >
                     {basins.map((b) => (
                        <option key={b.basin} value={b.basin}>
                           {b.basin}
                        </option>
                     ))}
                  </select>
               </label>
               <label className="flex min-w-0 flex-col gap-1 text-xs font-medium text-gray-500 sm:flex-row sm:items-center sm:gap-2 sm:text-sm sm:font-normal sm:text-gray-600">
                  Versão
                  <select
                     id="versao-select"
                     name="versao"
                     value={version}
                     onChange={(e) => setVersion(e.target.value)}
                     className="h-11 w-full min-w-0 rounded-full border border-gray-200 bg-white px-3 text-sm text-gray-800 focus:border-[#2f4538] focus:outline-none sm:h-auto sm:w-auto sm:py-1.5"
                  >
                     {versions.map((v) => (
                        <option key={v} value={v}>
                           {v}
                           {frozenVersions.includes(v)
                              ? " (congelada)"
                              : previewVersions.includes(v)
                                ? " (preview)"
                                : ""}
                        </option>
                     ))}
                  </select>
               </label>
               <div
                  className="col-span-2 flex items-center gap-1 rounded-full bg-gray-100 p-1 sm:col-span-1 sm:w-auto"
                  role="group"
                  aria-label="Filtro de prioridade"
               >
                  {SEGMENTOS.map((s) => (
                     <button
                        key={s.label}
                        onClick={() => setBandFilter(s.value)}
                        aria-pressed={bandFilter === s.value}
                        className={`min-h-[44px] flex-1 rounded-full px-2 py-1.5 text-xs font-medium transition-all sm:min-h-0 sm:flex-none sm:px-4 ${
                           bandFilter === s.value
                              ? "bg-[#2f4538] text-white shadow"
                              : "text-gray-600 hover:text-[#2f4538]"
                        }`}
                     >
                        {s.label}
                     </button>
                  ))}
               </div>
               <button
                  onClick={openMethods}
                  className="col-span-2 min-h-[44px] w-full rounded-full border border-[#2f4538]/30 px-4 text-xs font-medium text-[#2f4538] transition-colors hover:bg-[#2f4538]/10 sm:col-span-1 sm:ml-auto sm:min-h-0 sm:w-auto sm:py-1.5"
               >
                  Metodologia aberta
               </button>
            </div>

            {/* Mapa + painel */}
            <div className="flex flex-col gap-4 lg:min-h-[68vh] lg:flex-row lg:items-start">
               <div className="relative h-[50vh] min-h-[340px] max-h-[560px] w-full overflow-hidden rounded-3xl shadow-xl ring-1 ring-black/10 lg:sticky lg:top-4 lg:h-[calc(100vh-7rem)] lg:min-h-0 lg:max-h-[calc(100vh-7rem)] lg:flex-1">
                  {loading && !reaches ? (
                     <div className="flex h-full items-center justify-center bg-[#1a241d] p-6 text-sm text-white/70">
                        Carregando trechos…
                     </div>
                  ) : (
                     <BasinMap
                        reaches={reaches}
                        selectedId={selectedId}
                        onSelect={selectReach}
                        srTiles={srTiles}
                        srVisible={srOn}
                        srOpacity={srOpacity}
                        onSrToggle={setSrOn}
                        onSrOpacity={setSrOpacity}
                        baseLayer={baseLayer}
                        onBaseLayer={setBaseLayer}
                        field={field}
                        portfolio={portfolio}
                        portfolioOn={portfolioOn}
                        onPortfolioToggle={setPortfolioOn}
                     />
                  )}
                  {/* Legenda flutuante (inferior-esquerda: o attribution do
                      mapa ocupa a direita; max-w evita cobri-lo no mobile) */}
                  <div className="pointer-events-none absolute bottom-2 left-2 z-10 flex max-w-[calc(100%-3.5rem)] flex-col gap-1 rounded-2xl bg-black/55 px-2.5 py-1.5 shadow-lg backdrop-blur-md sm:bottom-3 sm:left-3 sm:max-w-none sm:px-4 sm:py-2">
                     <span className="hidden text-[9px] font-semibold uppercase tracking-widest text-white/60 min-[360px]:block">
                        {relativeBands ? "Bandas relativas" : "Bandas"}
                     </span>
                     <div className="flex flex-wrap items-center gap-x-2 gap-y-1 sm:gap-x-3">
                        {["Urgente", "Alta", "Média", "Baixa"].map((b) => (
                           <span key={b} className="flex items-center gap-1.5 text-[10px] font-medium text-white sm:text-[11px]">
                              <span
                                 className="inline-block h-2.5 w-2.5 rounded-full"
                                 style={{
                                    backgroundColor: BAND_COLORS[b],
                                    boxShadow: `0 0 8px ${BAND_COLORS[b]}`,
                                 }}
                              />
                              {b}
                           </span>
                        ))}
                     </div>
                  </div>
               </div>
               <div
                  ref={panelRef}
                  className="max-h-[65vh] w-full scroll-mt-3 overflow-x-hidden overflow-y-auto overscroll-contain rounded-3xl border border-gray-200 bg-white shadow-xl lg:h-[calc(100vh-7rem)] lg:max-h-[calc(100vh-7rem)] lg:overflow-hidden lg:w-[390px]"
               >
                  <ReachPanel
                     detail={detail}
                     field={selectedField}
                     fieldMeta={field}
                     onAdopt={adopt}
                     onDownload={downloadReach}
                     onOpenKit={setKitFeature}
                  />
               </div>
            </div>

            <PortfolioPanel
               portfolio={portfolio}
               onSelect={selectReach}
               frozen={frozenVersions.includes(version)}
            />

            <UncertaintyPanel
               uncertainty={uncertainty}
               frozen={frozenVersions.includes(version)}
               onSelect={selectReach}
            />

            {showMethods && (
               <div
                  className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-3 sm:p-4"
                  onClick={(e) => {
                     if (e.target === e.currentTarget) setShowMethods(false);
                  }}
               >
                  <div className="max-h-[85vh] w-full max-w-2xl overflow-y-auto overscroll-contain rounded-3xl bg-white p-4 shadow-2xl sm:p-8">
                     <h2
                        className="text-xl text-[#2f4538] sm:text-2xl"
                        style={{ fontFamily: '"Fraunces", serif' }}
                     >
                        Metodologia aberta
                     </h2>
                     <pre className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-gray-700">
                        {methods ? methods.text : "Carregando…"}
                     </pre>
                     {methods && (
                        <p className="mt-2 text-xs text-gray-500">
                           Versão {methods.methods_version} · pesos:{" "}
                           {Object.entries(methods.weights || {})
                              .map(([k, v]) => `${k} ${Math.round(v * 100)}%`)
                              .join(" · ")}
                        </p>
                     )}
                     {version === "v4" && (
                        <div className="mt-4 rounded-2xl border border-amber-200 bg-amber-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Validade convergente não é acurácia
                           </p>
                           <p className="mt-1">
                              A v4 foi confrontada com MapBiomas, alertas de
                              desmatamento, Hansen/GFW, CAR agregado e OSM
                              (contexto). Concordar com mapas independentes
                              não mede acerto: cada referência tem seus
                              próprios erros, datas e vieses. Acurácia
                              (precisão/recall contra verdade) só depois do
                              protocolo de campo. O relatório de convergência
                              fica em{" "}
                              <code>docs/v5/06-convergencia-v4.md</code>.
                           </p>
                        </div>
                     )}
                     {methods && methods.band_method === "percentile" && (
                        <div className="mt-4 rounded-2xl border border-[#2f4538]/15 bg-[#2f4538]/5 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Bandas relativas (top 10% / 25% / 40% / 25%)
                           </p>
                           <p className="mt-1">
                              Nesta versão as quatro bandas são relativas à
                              distribuição do escore: top 10% Urgente,
                              próximos 25% Alta, próximos 40% Média e 25%
                              Baixa.
                              {methods.band_cutoffs && (
                                 <>
                                    {" "}
                                    Cortes desta versão: Urgente ≥{" "}
                                    {formatCutoff(methods.band_cutoffs.Urgente)}
                                    {" · "}Alta ≥{" "}
                                    {formatCutoff(methods.band_cutoffs.Alta)}
                                    {" · "}Média ≥{" "}
                                    {formatCutoff(methods.band_cutoffs.Média)}.
                                 </>
                              )}
                           </p>
                           <p className="mt-1 text-xs text-gray-600">
                              Os cortes absolutos antigos (0,66 / 0,40 / 0,20)
                              ficam publicados em{" "}
                              <code>band_cutoffs_absolute</code> para
                              comparação e reversão. Um trecho em Alta/Urgente
                              cujo intervalo de confiança cruza o corte de
                              Alta é rebaixado para Média com{" "}
                              <code>band_reason</code>; o intervalo nunca
                              promove um trecho.
                           </p>
                        </div>
                     )}
                     {sensitivity && (
                        <div className="mt-4 rounded-2xl border border-sky-200 bg-sky-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Sensibilidade dos pesos (top-20)
                           </p>
                           <p className="mt-1">
                              Em{" "}
                              {(sensitivity.draws || 1000).toLocaleString(
                                 "pt-BR"
                              )}{" "}
                              sorteios Dirichlet em torno dos pesos aprovados
                              (seed {sensitivity.seed}), o top-20 manteve em
                              média{" "}
                              <strong>
                                 {pct(sensitivity.top20_overlap_mean)}
                              </strong>{" "}
                              dos trechos e a ordenação completa teve Kendall
                              tau médio{" "}
                              <strong>
                                 {formatCutoff(sensitivity.kendall_tau_mean)}
                              </strong>
                              . Leitura:{" "}
                              <strong>
                                 {ROBUST_LABELS[sensitivity.top20_robust] ||
                                    sensitivity.top20_robust ||
                                    "—"}
                              </strong>
                              .
                           </p>
                           {sensitivity.n_rank_unstable > 0 ? (
                              <p className="mt-1 text-xs text-gray-600">
                                 {sensitivity.n_rank_unstable} trecho(s) do
                                 top-20 com rank instável (permanecem no top-20
                                 em menos de{" "}
                                 {pct(
                                    sensitivity.rank_stability_threshold
                                 )}{" "}
                                 dos cenários):{" "}
                                 {(sensitivity.rank_unstable || [])
                                    .map(
                                       (r) =>
                                          `${r.id.slice(0, 18)} (${pct(
                                             r.rank_stability
                                          )})`
                                    )
                                    .join(" · ")}
                                 .
                              </p>
                           ) : (
                              <p className="mt-1 text-xs text-gray-600">
                                 Nenhum trecho do top-20 ficou abaixo do limite
                                 de{" "}
                                 {pct(
                                    sensitivity.rank_stability_threshold
                                 )}{" "}
                                 de permanência.
                              </p>
                           )}
                           <p className="mt-1 text-xs text-gray-600">
                              <code>rank_stability</code> por trecho = fração
                              dos sorteios em que ele permanece no top-20. O
                              relatório completo fica no{" "}
                              <code>validation.json</code> da versão.
                           </p>
                        </div>
                     )}
                     {manifest?.uncertainty && (
                        <div className="mt-4 rounded-2xl border border-emerald-300 bg-emerald-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Incerteza e congelamento da v5
                           </p>
                           <p className="mt-1">
                              Monte Carlo de{" "}
                              {manifest.uncertainty.draws?.toLocaleString?.(
                                 "pt-BR"
                              ) || "—"}{" "}
                              sorteios (seed {manifest.uncertainty.seed}) sobre
                              pesos, insumos (confiança/sinal) e geometria
                              (buffer/HAND). O top-20 combinado manteve{" "}
                              {pct(
                                 manifest.uncertainty.combined
                                    ?.top20_overlap_mean
                              )}{" "}
                              dos trechos, com Kendall tau{" "}
                              {formatCutoff(
                                 manifest.uncertainty.combined?.kendall_tau_mean
                              )}
                              ;{" "}
                              {manifest.uncertainty.combined?.n_rank_unstable ??
                                 "—"}{" "}
                              trecho(s) do top-20 foram sinalizados como
                              instáveis. A v5 é candidata congelada (v4
                              continua latest) e nenhum peso/corte muda sem
                              v6.
                           </p>
                        </div>
                     )}
                     {manifest?.geometry && (
                        <div className="mt-4 rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Geometria v5: buffer variável, HAND e máscaras
                           </p>
                           <p className="mt-1">
                              Faixa marginal do art. 4º, I (30/50/100/200/500 m)
                              medida da margem; buffer = largura/2 + faixa, com
                              fallback fixo de{" "}
                              {manifest.geometry.fallback_m ?? 200} m quando a
                              largura não foi medida. HAND do{" "}
                              {manifest.geometry.hand?.source ||
                                 "Copernicus DEM GLO-30"}{" "}
                              a{" "}
                              {manifest.geometry.hand?.resolution_m ?? 30} m,
                              limiar de{" "}
                              {manifest.geometry.hand?.threshold_m ?? 5} m.
                              Máscaras removem água, urbano, estrada e
                              infraestrutura do buffer restaurável.
                           </p>
                           {manifest.coverage && (
                              <p className="mt-1 text-xs text-gray-600">
                                 Cobertura: bacia{" "}
                                 {manifest.coverage.basin_area_km2?.toLocaleString(
                                    "pt-BR"
                                 )}{" "}
                                 km²; piloto{" "}
                                 {pct(
                                    manifest.coverage.pilot_fraction_of_basin
                                 )}{" "}
                                 da bacia;{" "}
                                 {pct(
                                    manifest.coverage.legal_app_fraction_mean
                                 )}{" "}
                                 do buffer de 200 m cai na APP legal medida.
                                 Ablação v4×v5 e limitações no relatório.
                              </p>
                           )}
                        </div>
                     )}
                     {manifest?.signal && (
                        <div className="mt-4 rounded-2xl border border-sky-200 bg-sky-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Sinal v5: Sentinel-1, NDMI/EVI/SAVI e série
                              2019–2026
                           </p>
                           <p className="mt-1">
                              Sentinel-2 L2A (B02/B04/B08/B11, SCL 4/5) para
                              NDVI, NDMI, EVI e SAVI; Sentinel-1 RTC VV/VH
                              para RVI, razão e dB. Série anual na estação
                              seca (jun–ago), com gap-fill S2 → Landsat 30 m
                              → interpolação só em lacuna interna curta. A
                              interpolação não conta como cena e não é
                              observação. Pesos do escore v4 preservados.
                           </p>
                           {manifest.signal_coverage && (
                              <p className="mt-1 text-xs text-gray-600">
                                 Cobertura do sinal:{" "}
                                 {pct(
                                    manifest.signal_coverage
                                       .frac_windows_observed
                                 )}{" "}
                                 das janelas observadas;{" "}
                                 {pct(
                                    manifest.signal_coverage
                                       .frac_valid_mean
                                 )}{" "}
                                 de pixels válidos em média;{" "}
                                 {manifest.signal_coverage
                                    .n_reaches_with_s1 ?? "—"}{" "}
                                 trechos com S1;{" "}
                                 {manifest.signal_coverage
                                    .n_series_filled ?? "—"}{" "}
                                 anos interpolados. Ablação e limitações no
                                 relatório.
                              </p>
                           )}
                        </div>
                     )}
                     {manifest?.portfolio && (
                        <div className="mt-4 rounded-2xl border border-amber-200 bg-amber-50/70 p-4 text-sm leading-relaxed text-gray-700">
                           <p className="font-medium text-[#2f4538]">
                              Custo/acesso e portfólio: OSM + DEM
                           </p>
                           <p className="mt-1">
                              Acesso pela via OSM mais próxima
                              (track/unclassified/service/residential) e
                              declive do trecho/caminho no DEM ~30 m. Custo em
                              unidades relativas de esforço (área restaurável ×
                              acesso × declive), sem tabela real e sem moeda;
                              o componente <code>cost</code> substitui a
                              heurística de área e a referência é o p90 da
                              versão. O portfólio top-20 maximiza área
                              ponderada por conectividade e adjacência de rio
                              sob o orçamento do top-20 individual.
                           </p>
                           {manifest.portfolio_coverage && (
                              <p className="mt-1 text-xs text-gray-600">
                                 Cobertura:{" "}
                                 {manifest.portfolio_coverage.n_with_access ?? "—"}/
                                 {manifest.portfolio_coverage.n_reaches ?? "—"}{" "}
                                 trechos com acesso e{" "}
                                 {manifest.portfolio_coverage.n_with_slope ?? "—"}{" "}
                                 com declive; portfólio de{" "}
                                 {manifest.portfolio_coverage.n_selected ?? "—"}{" "}
                                 trechos com{" "}
                                 {pct(
                                    manifest.portfolio_coverage
                                       .value_gain_frac
                                 )}{" "}
                                 de ganho de valor. Heurística, não ótimo
                                 global; sem campo, é planejamento.
                              </p>
                           )}
                        </div>
                     )}
                     <h3
                        className="mt-6 text-lg text-[#2f4538]"
                        style={{ fontFamily: '"Fraunces", serif' }}
                     >
                        Dados e proveniência
                     </h3>
                     <ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-gray-700">
                        {windowsText && (
                           <li>
                              Vegetação: NDVI de Sentinel-2 L2A (10 m, bandas
                              B04/B08, máscara SCL) via Planetary Computer,
                              janelas {windowsText} (mediana top-3, nuvens
                              &lt; 20%).
                           </li>
                        )}
                        {hasBaseline && (
                           <li>
                              Risco e déficit do “sem regeneração” comparam a
                              janela pós-enchente com a baseline de mesma
                              estação (jun–ago/2023); a v3 usava o pré de
                              verão/2024.
                           </li>
                        )}
                        {hasConfidence && (
                           <li>
                              Confiança: cada trecho publica o mínimo de cenas
                              entre as janelas do escore, a cobertura válida
                              do buffer e o intervalo do escore [p05, p95] por
                              bootstrap semeado (1000×). É <em>baixa</em> com
                              menos de 3 cenas, cobertura &lt;60% ou intervalo
                              &gt;0,10; <em>média</em> na faixa limítrofe;{" "}
                              <em>alta</em> caso contrário.
                           </li>
                        )}
                        <li>
                           {manifest?.geometry
                              ? "Hidrografia ANA/BHO 2017 1:250.000 como base; OpenStreetMap como fallback, largura e completude"
                              : "Rios do OpenStreetMap"}
                           , trechos de ~500 m
                           {manifest?.buffer_m != null &&
                              ` (fallback de faixa ${manifest.buffer_m} m)`}
                           {manifest?.region != null && ` · ${manifest.region}`}
                           .
                        </li>
                        <li>
                           Realce 2,5 m por IA (SEN2SRLite NonReference_RGBN_x4,
                           pesos abertos
                           {srInfo?.model?.weights_sha256 != null &&
                              `, SHA ${srInfo.model.weights_sha256.slice(0, 12)}…`}
                           ), validado por trecho (G1 fidelidade, G2 viés-solo).
                        </li>
                        {validation != null &&
                           (validationSplit ? (
                              <>
                                 <li>
                                    Validação independente V1–V6 + V8–V12:{" "}
                                    {validationSplit.consistency.verdict} (
                                    {validationSplit.consistency.n} checagens,{" "}
                                    {validationSplit.consistency.fail} FAIL,{" "}
                                    {validationSplit.consistency.warn} WARN).{" "}
                                    {validation.limits}
                                 </li>
                                 {validationSplit.v7.reach > 0 && (
                                    <li>
                                       V7 — segunda opinião CBERS:{" "}
                                       {validationSplit.v7.fail} FAIL /{" "}
                                       {validationSplit.v7.warn} WARN /{" "}
                                       {validationSplit.v7.pass} PASS por trecho
                                       {validationSplit.v7.spearman != null &&
                                          `; Spearman ${validationSplit.v7.spearman.toLocaleString(
                                             "pt-BR",
                                             {
                                                minimumFractionDigits: 3,
                                                maximumFractionDigits: 3,
                                             }
                                          )}`}{" "}
                                       — divergência absoluta DN vs reflectância
                                       é esperada e não invalida a consistência
                                       (V1–V6 + V8–V12).
                                    </li>
                                 )}
                              </>
                           ) : (
                              <li>
                                 Validação independente V1–V6:{" "}
                                 {validation.verdict} ({validation.n_checks}{" "}
                                 checagens, {validation.n_fail} FAIL,{" "}
                                 {validation.n_warn} WARN). {validation.limits}
                              </li>
                           ))}
                        {version === "v4" && (
                           <li>
                              <strong>Convergência da v4 (em andamento):</strong>{" "}
                              MapBiomas IoU de classe 0,255 e de transição 0,200;
                              precisão de Urgente/Alta contra alertas 2,4% no
                              buffer de 200 m (14,6% em 1 km); Hansen/GFW
                              Spearman 0,165. Leitura: a v4 é triagem, não
                              validação; o campo é o teste decisivo.{" "}
                              <a
                                 href="https://github.com/guihirsch/orbee.online/blob/main/docs/convergencia-v4.md"
                                 target="_blank"
                                 rel="noreferrer"
                                 className="font-medium text-[#2f4538] underline"
                              >
                                 Relatório de convergência
                              </a>
                              .
                           </li>
                        )}
                        <li>
                           Leitura da janela pós ’24: após a enchente de
                           mai/2024, queda de NDVI pode ser soterramento ou
                           assoreamento — não só desmate. Escore é prospecção,
                           não diagnóstico (sem verdade de campo).
                        </li>
                     </ul>
                     <p className="mt-4 text-sm leading-relaxed text-gray-700">
                        Evidências, código e dados brutos:{" "}
                        <a
                           className="font-medium text-[#2f4538] underline"
                           href="https://github.com/guihirsch/orbee.online/tree/main/v2_validation/evidencias"
                           target="_blank"
                           rel="noreferrer"
                        >
                           v2_validation/evidencias no GitHub
                        </a>{" "}
                        (notebook Fase 0, relatórios V1–V12, figuras, jobs de
                        build). Impacto v3→v4:{" "}
                        <a
                           className="font-medium text-[#2f4538] underline"
                           href="https://github.com/guihirsch/orbee.online/blob/main/v2_validation/relatorio_v3_v4.md"
                           target="_blank"
                           rel="noreferrer"
                        >
                           relatório v3→v4
                        </a>
                        .
                     </p>
                     <button
                        onClick={() => setShowMethods(false)}
                        className="mt-5 min-h-[44px] rounded-full bg-[#2f4538] px-6 py-2 text-sm font-medium text-white transition-colors hover:bg-[#2f4538]/80 sm:min-h-0"
                     >
                        Fechar
                     </button>
                  </div>
               </div>
            )}

            {kitFeature && (
               <FieldKit
                  feature={kitFeature}
                  field={field?.reaches?.[kitFeature.properties?.id] || null}
                  fieldMeta={field}
                  onClose={() => setKitFeature(null)}
               />
            )}

            <AuthModal
               isOpen={showAuth}
               onClose={() => setShowAuth(false)}
               initialMode="login"
               onSuccessRedirect={() => {
                  setShowAuth(false);
                  if (pendingAdopt.current) {
                     doAdopt(pendingAdopt.current);
                     pendingAdopt.current = null;
                  }
               }}
            />
         </div>
      </div>
   );
}
