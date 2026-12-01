import React, { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { API_V2_BASE, BAND_COLORS } from "../../lib/apiV2";

/* Mapa cinematográfico da bacia (revisão R2 — identidade orbee).
 * Base satélite por padrão, com alternância HOT/Topo para o modo campo.
 * Trechos com halo, seleção em branco duplo e, quando o field.json existe,
 * uma camada de acesso (ponto + caminhada até a via mais próxima).
 *
 * Props: reaches, selectedId, onSelect(id), srTiles, srVisible, srOpacity,
 *        onSrToggle(bool), onSrOpacity(number), baseLayer, onBaseLayer(name),
 *        field (doc field.json opcional), portfolio (doc portfolio.json
 *        opcional), portfolioOn, onPortfolioToggle.
 */
export default function BasinMap({
   reaches,
   selectedId,
   onSelect,
   srTiles,
   srVisible,
   srOpacity,
   onSrToggle,
   onSrOpacity,
   baseLayer,
   onBaseLayer,
   field,
   portfolio,
   portfolioOn = true,
   onPortfolioToggle,
}) {
   const containerRef = useRef(null);
   const mapRef = useRef(null);
   const [loaded, setLoaded] = useState(false);
   const [accessOn, setAccessOn] = useState(true);
   const onSelectRef = useRef(onSelect);
   onSelectRef.current = onSelect;

   useEffect(() => {
      if (mapRef.current) return;
      const map = new maplibregl.Map({
         container: containerRef.current,
         // Attribution compacto à direita (a legenda vive na esquerda)
         attributionControl: { compact: true },
         style: {
            version: 8,
            sources: {
               hot: {
                  type: "raster",
                  tiles: [
                     "https://a.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
                     "https://b.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
                     "https://c.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png",
                  ],
                  tileSize: 256,
                  attribution:
                     "© OpenStreetMap contributors · Tiles style: HOT",
               },
               topo: {
                  type: "raster",
                  tiles: [
                     "https://a.tile.opentopomap.org/{z}/{x}/{y}.png",
                     "https://b.tile.opentopomap.org/{z}/{x}/{y}.png",
                     "https://c.tile.opentopomap.org/{z}/{x}/{y}.png",
                  ],
                  tileSize: 256,
                  attribution:
                     "© OpenStreetMap contributors, SRTM · © OpenTopoMap (CC-BY-SA)",
               },
               sat: {
                  type: "raster",
                  tiles: [
                     "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
                  ],
                  tileSize: 256,
                  attribution: "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics",
               },
            },
            layers: [
               { id: "sat", type: "raster", source: "sat", layout: { visibility: "visible" } },
               { id: "hot", type: "raster", source: "hot", layout: { visibility: "none" } },
               { id: "topo", type: "raster", source: "topo", layout: { visibility: "none" } },
            ],
         },
         center: [-52.55, -29.43],
         zoom: 10,
      });
      mapRef.current = map;
      map.on("load", () => {
         /* O card do mapa tem altura própria no mobile (50vh) e o canvas
          * pode ter sido montado antes do layout estabilizar; um resize
          * explícito evita o card branco sem tiles. */
         map.resize();
         /* O attribution compacto nasce expandido no MapLibre 4 e, em
          * telas estreitas, disputa espaço com a legenda. Recolhe para o
          * botão (i): continua visível e abre no toque. */
         const attribution = map
            .getContainer()
            .querySelector(".maplibregl-ctrl-attrib");
         attribution?.classList.remove("maplibregl-compact-show");
         setLoaded(true);
      });

      /* O container muda de altura no mobile (barra de endereço, rotação,
       * teclado) sem disparar window.resize — o observer mantém o canvas
       * do tamanho real do card. */
      const observer =
         typeof ResizeObserver !== "undefined"
            ? new ResizeObserver(() => {
                 if (mapRef.current === map) map.resize();
              })
            : null;
      observer?.observe(containerRef.current);
      map.resize();

      return () => {
         observer?.disconnect();
         map.remove();
         mapRef.current = null;
      };
   }, []);

   /* Alternância satélite/HOT/Topo (satélite é o padrão) */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded) return;
      for (const id of ["sat", "hot", "topo"]) {
         try {
            map.setLayoutProperty(
               id,
               "visibility",
               baseLayer === id ? "visible" : "none"
            );
         } catch {
            /* antes do load completo */
         }
      }
   }, [loaded, baseLayer]);

   /* Fonte + camadas de trechos (halo + linha + seleção branca dupla) */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded || !reaches) return;
      const src = map.getSource("reaches");
      if (src) {
         src.setData(reaches);
      } else {
         map.addSource("reaches", { type: "geojson", data: reaches });
         map.addLayer({
            id: "reaches-halo",
            type: "line",
            source: "reaches",
            paint: {
               "line-width": 9,
               "line-color": "#000000",
               "line-opacity": 0.35,
               "line-blur": 3,
            },
         });
         map.addLayer({
            id: "reaches",
            type: "line",
            source: "reaches",
            paint: {
               "line-width": 4.5,
               "line-color": [
                  "match",
                  ["get", "band"],
                  "Urgente",
                  BAND_COLORS.Urgente,
                  "Alta",
                  BAND_COLORS.Alta,
                  "Média",
                  BAND_COLORS.Média,
                  BAND_COLORS.Baixa,
               ],
               "line-opacity": 0.95,
            },
         });
         map.addLayer({
            id: "reaches-portfolio",
            type: "line",
            source: "reaches",
            paint: {
               "line-width": 9,
               "line-color": "#F59E0B",
               "line-opacity": 0.55,
               "line-blur": 2,
            },
            filter: ["==", ["get", "portfolio_selected"], true],
         });
         map.addLayer({
            id: "reaches-selected-casing",
            type: "line",
            source: "reaches",
            paint: { "line-width": 10, "line-color": "#FFFFFF", "line-opacity": 0.95 },
            filter: ["==", ["get", "id"], "__none__"],
         });
         map.addLayer({
            id: "reaches-selected",
            type: "line",
            source: "reaches",
            paint: { "line-width": 5, "line-color": "#FFFFFF", "line-opacity": 1 },
            filter: ["==", ["get", "id"], "__none__"],
         });
         map.on("click", "reaches", (e) => {
            const f = e.features && e.features[0];
            if (f) onSelectRef.current(f.properties.id);
         });
         map.on("mouseenter", "reaches", () => {
            map.getCanvas().style.cursor = "pointer";
         });
         map.on("mouseleave", "reaches", () => {
            map.getCanvas().style.cursor = "";
         });
      }
      try {
         const xs = [],
            ys = [];
         for (const f of reaches.features || []) {
            const walk = (c) => {
               if (typeof c[0] === "number") {
                  xs.push(c[0]);
                  ys.push(c[1]);
               } else c.forEach(walk);
            };
            walk(f.geometry.coordinates);
         }
         if (xs.length) {
            map.fitBounds(
               [
                  [Math.min(...xs), Math.min(...ys)],
                  [Math.max(...xs), Math.max(...ys)],
               ],
               { padding: 40 }
            );
            map.resize();
         }
      } catch {
         /* mantém vista padrão */
      }
   }, [loaded, reaches]);

   /* Destaque do selecionado (branco duplo) */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded || !map.getLayer("reaches-selected")) return;
      const flt = ["==", ["get", "id"], selectedId || "__none__"];
      map.setFilter("reaches-selected", flt);
      map.setFilter("reaches-selected-casing", flt);
   }, [loaded, selectedId, reaches]);

   /* Destaque do portfólio top-20: halo âmbar nos trechos selecionados. */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded) return;
      if (!map.getLayer("reaches-portfolio")) return;
      map.setLayoutProperty(
         "reaches-portfolio",
         "visibility",
         portfolio && portfolioOn ? "visible" : "none"
      );
   }, [loaded, portfolio, portfolioOn, reaches]);

   /* Camada de acesso do modo campo: ponto na via mais próxima + caminhada
    * reta até o trecho. Só existe quando o field.json da versão foi carregado;
    * o toggle "Acesso" liga/desliga sem refazer o mapa. */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded) return;
      const layerIds = ["field-access-point", "field-access-line"];
      const features = [];
      for (const [id, r] of Object.entries(field?.reaches || {})) {
         const a = r?.access;
         if (!a) continue;
         if (Array.isArray(a.walk_geometry) && a.walk_geometry.length === 2) {
            features.push({
               type: "Feature",
               properties: {
                  id,
                  kind: "walk",
                  highway: a.highway,
                  distance_m: a.distance_m,
               },
               geometry: { type: "LineString", coordinates: a.walk_geometry },
            });
         }
         if (Array.isArray(a.point) && a.point.length === 2) {
            features.push({
               type: "Feature",
               properties: {
                  id,
                  kind: "access",
                  highway: a.highway,
                  distance_m: a.distance_m,
               },
               geometry: { type: "Point", coordinates: a.point },
            });
         }
      }
      const source = map.getSource("field-access");
      if (!features.length) {
         for (const id of layerIds) {
            if (map.getLayer(id)) {
               try {
                  map.removeLayer(id);
               } catch {
                  /* já removida */
               }
            }
         }
         if (source) {
            try {
               map.removeSource("field-access");
            } catch {
               /* já removida */
            }
         }
         return;
      }
      const data = { type: "FeatureCollection", features };
      if (source) {
         source.setData(data);
      } else {
         map.addSource("field-access", { type: "geojson", data });
         const before = map.getLayer("reaches-halo") ? "reaches-halo" : undefined;
         map.addLayer(
            {
               id: "field-access-line",
               type: "line",
               source: "field-access",
               filter: ["==", ["geometry-type"], "LineString"],
               paint: {
                  "line-color": "#F59E0B",
                  "line-width": 2,
                  "line-opacity": 0.9,
                  "line-dasharray": [2, 2],
               },
            },
            before
         );
         map.addLayer(
            {
               id: "field-access-point",
               type: "circle",
               source: "field-access",
               filter: ["==", ["geometry-type"], "Point"],
               paint: {
                  "circle-radius": 4.5,
                  "circle-color": "#F59E0B",
                  "circle-opacity": 0.95,
                  "circle-stroke-color": "#FFFFFF",
                  "circle-stroke-width": 1.5,
               },
            },
            before
         );
      }
      for (const id of layerIds) {
         if (map.getLayer(id)) {
            map.setLayoutProperty(id, "visibility", accessOn ? "visible" : "none");
         }
      }
   }, [loaded, field, accessOn]);

   /* Camada raster SR (TileJSON absoluto) */
   useEffect(() => {
      const map = mapRef.current;
      if (!map || !loaded) return;
      const has = !!map.getSource("sr");
      if (!srTiles) {
         if (has) {
            try {
               map.removeLayer("sr");
               map.removeSource("sr");
            } catch {
               /* já removida */
            }
         }
         return;
      }
      const abs = srTiles.startsWith("/") ? srTiles : new URL(srTiles, API_V2_BASE).href;
      if (has) {
         map.getSource("sr").tiles = [abs];
         try {
            map.removeLayer("sr");
         } catch {
            /* recria abaixo */
         }
      } else {
         map.addSource("sr", {
            type: "raster",
            tiles: [abs],
            tileSize: 256,
            attribution: "NDVI-SR 2,5 m · SEN2SRLite (ESA OpenSR)",
         });
      }
      map.addLayer(
         {
            id: "sr",
            type: "raster",
            source: "sr",
            paint: { "raster-opacity": srVisible ? srOpacity : 0 },
         },
         "reaches-halo"
      );
   }, [loaded, srTiles, srVisible, srOpacity]);

   return (
      <div ref={containerRef} className="absolute inset-0 h-full w-full">
         {/* Controles flutuantes de camada */}
         <div className="absolute left-3 top-3 z-10 flex items-center gap-1 rounded-full bg-black/55 p-1 shadow-lg backdrop-blur-md">
            {[
               { id: "sat", label: "Satélite" },
               { id: "hot", label: "HOT" },
               { id: "topo", label: "Topo" },
            ].map((b) => (
               <button
                  key={b.id}
                  onClick={() => onBaseLayer(b.id)}
                  aria-pressed={baseLayer === b.id}
                  className={`min-h-[40px] rounded-full px-3.5 py-1.5 text-xs font-medium transition-all sm:min-h-0 sm:px-4 ${
                     baseLayer === b.id
                        ? "bg-white text-[#2f4538] shadow"
                        : "text-white/80 hover:text-white"
                  }`}
               >
                  {b.label}
               </button>
            ))}
         </div>
         {(field || portfolio || srTiles) && (
            <div className="absolute left-3 top-16 z-10 flex max-w-[calc(100%-1.5rem)] flex-wrap items-center gap-x-3 gap-y-1 rounded-2xl bg-black/55 px-3 py-1.5 shadow-lg backdrop-blur-md sm:top-14 sm:rounded-full">
               {field && (
                  <label className="flex min-h-[40px] cursor-pointer items-center gap-2 text-xs font-medium text-white sm:min-h-0">
                     <input
                        id="access-toggle"
                        name="access-toggle"
                        type="checkbox"
                        checked={accessOn}
                        onChange={(e) => setAccessOn(e.target.checked)}
                        className="h-4 w-4 rounded accent-[#F59E0B]"
                     />
                     <span
                        className="inline-block h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: "#F59E0B" }}
                     />
                     Acesso
                  </label>
               )}
               {portfolio && (
                  <label className="flex min-h-[40px] cursor-pointer items-center gap-2 text-xs font-medium text-white sm:min-h-0">
                     <input
                        id="portfolio-toggle"
                        name="portfolio-toggle"
                        type="checkbox"
                        checked={portfolioOn}
                        onChange={(e) => onPortfolioToggle?.(e.target.checked)}
                        className="h-4 w-4 rounded accent-[#F59E0B]"
                     />
                     <span
                        className="inline-block h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: "#B45309" }}
                     />
                     Portfólio
                  </label>
               )}
               {srTiles && (
                  <label className="flex min-h-[40px] cursor-pointer items-center gap-2 text-xs font-medium text-white sm:min-h-0">
                     <input
                        id="sr-toggle"
                        name="sr-toggle"
                        type="checkbox"
                        checked={srVisible}
                        onChange={(e) => onSrToggle(e.target.checked)}
                        className="h-4 w-4 rounded accent-[#A3D614]"
                     />
                     SR 2,5 m
                  </label>
               )}
               {srTiles && srVisible && (
                  <input
                     id="sr-opacity"
                     name="sr-opacity"
                     type="range"
                     min="0"
                     max="1"
                     step="0.05"
                     value={srOpacity}
                     onChange={(e) => onSrOpacity(Number(e.target.value))}
                     className="w-20 accent-[#A3D614]"
                     aria-label="Opacidade da camada SR"
                  />
               )}
            </div>
         )}
      </div>
   );
}
