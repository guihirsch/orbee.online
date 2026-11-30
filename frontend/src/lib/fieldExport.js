/* Export de campo do trecho — GPX 1.1 e GeoJSON.
 *
 * O kit de campo é cego à banda (protocolo v5 §3): estes arquivos levam só
 * geometria, coordenadas, acesso, localidade, áreas protegidas e declive.
 * Nunca incluem score, banda, rank, componentes ou estatísticas.
 */

const EARTH_RADIUS_M = 6371008.8;
export const OSM_ATTRIBUTION = "© OpenStreetMap contributors (ODbL 1.0)";
export const DEM_ATTRIBUTION = "Mapzen Terrain Tiles / SRTM (~30 m) — CC-BY 4.0";

const ACCESS_LABELS = {
   track: "trilha/estrada vicinal",
   unclassified: "estrada não classificada",
   service: "via de serviço",
   residential: "rua residencial",
};

const PLACE_LABELS = {
   city: "cidade",
   town: "município",
   village: "vila",
   hamlet: "povoado",
   locality: "localidade",
   isolated_dwelling: "domicílio isolado",
};

const SLOPE_CLASSES = {
   plano: "plano",
   suave: "suave",
   ingreme: "íngreme",
};

const toRad = (d) => (d * Math.PI) / 180;

export function haversineM(a, b) {
   const dLat = toRad(b[1] - a[1]);
   const dLon = toRad(b[0] - a[0]);
   const h =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(a[1])) * Math.cos(toRad(b[1])) * Math.sin(dLon / 2) ** 2;
   return 2 * EARTH_RADIUS_M * Math.asin(Math.sqrt(Math.min(1, h)));
}

export function flattenCoords(geometry) {
   const coords = geometry?.coordinates || [];
   if (!coords.length) return [];
   if (typeof coords[0][0] === "number") return coords.map((c) => [c[0], c[1]]);
   return coords.flatMap((part) => part.map((c) => [c[0], c[1]]));
}

function cumulative(coords) {
   const out = [0];
   for (let i = 1; i < coords.length; i += 1) {
      out.push(out[i - 1] + haversineM(coords[i - 1], coords[i]));
   }
   return out;
}

export function pointAtFraction(coords, fraction) {
   if (!coords.length) return null;
   if (coords.length === 1) return [...coords[0]];
   const f = Math.max(0, Math.min(1, fraction));
   const acc = cumulative(coords);
   const total = acc[acc.length - 1];
   if (!total) return [...coords[0]];
   const target = f * total;
   for (let i = 1; i < coords.length; i += 1) {
      if (acc[i] >= target) {
         const seg = acc[i] - acc[i - 1];
         const t = seg > 0 ? (target - acc[i - 1]) / seg : 0;
         return [
            coords[i - 1][0] + t * (coords[i][0] - coords[i - 1][0]),
            coords[i - 1][1] + t * (coords[i][1] - coords[i - 1][1]),
         ];
      }
   }
   return [...coords[coords.length - 1]];
}

export function reachCoordinates(feature, fieldReach) {
   if (fieldReach?.coords) return fieldReach.coords;
   const coords = flattenCoords(feature?.geometry);
   if (!coords.length) return {};
   const centroid = coords.reduce(
      (acc, c) => [acc[0] + c[0] / coords.length, acc[1] + c[1] / coords.length],
      [0, 0]
   );
   return {
      start: pointAtFraction(coords, 0),
      middle: pointAtFraction(coords, 0.5),
      end: pointAtFraction(coords, 1),
      centroid,
   };
}

export function reachLengthM(feature, fieldReach) {
   const coords = flattenCoords(feature?.geometry);
   if (!coords.length) return null;
   const acc = cumulative(coords);
   return acc[acc.length - 1];
}

export function accessLabel(access) {
   if (!access) return "sem via mapeada";
   return access.highway_label || ACCESS_LABELS[access.highway] || access.highway;
}

export function formatDistance(m) {
   if (typeof m !== "number" || Number.isNaN(m)) return "—";
   if (m < 1000) return `${Math.round(m)} m`;
   return `${(m / 1000).toFixed(1).replace(".", ",")} km`;
}

export function placeLabel(place) {
   if (!place?.name) return "—";
   return `${place.name} (${PLACE_LABELS[place.type] || place.type || "localidade"})`;
}

export function slopeLabel(slope) {
   if (!slope || slope.status !== "ok") return "DEM indisponível";
   const pct = slope.median_pct ?? slope.mean_pct;
   const cls = SLOPE_CLASSES[slope.class] || slope.class || "";
   return `${String(pct).replace(".", ",")}% · ${cls}`;
}

function accessSummary(fieldReach) {
   const access = fieldReach?.access;
   const place = fieldReach?.place;
   const slope = fieldReach?.slope;
   const bits = [];
   if (access) {
      const name = access.name ? ` (${access.name})` : "";
      bits.push(`${accessLabel(access)}${name} a ${formatDistance(access.distance_m)}`);
   }
   if (place?.name) bits.push(`Localidade: ${placeLabel(place)}`);
   if (slope?.status === "ok") bits.push(`Declive dominante: ${slopeLabel(slope)}`);
   return bits.join("; ");
}

const round6 = (v) => Math.round(v * 1e6) / 1e6;

function fieldHandoff(feature, fieldReach, meta) {
   const p = feature?.properties || {};
   const coords = reachCoordinates(feature, fieldReach);
   return {
      id: p.id,
      kind: "orbee-field-reach",
      river: p.river || null,
      length_m: reachLengthM(feature, fieldReach),
      coords,
      access: fieldReach?.access || null,
      place: fieldReach?.place || null,
      municipality: fieldReach?.municipality || null,
      protected_areas: fieldReach?.protected_areas || [],
      slope: fieldReach?.slope || null,
      generated_at: meta?.generated_at || new Date().toISOString(),
      attribution: meta?.attribution || `${OSM_ATTRIBUTION}; DEM: ${DEM_ATTRIBUTION}`,
   };
}

export function fieldGeoJSON(feature, fieldReach, meta) {
   return {
      type: "FeatureCollection",
      features: [
         {
            type: "Feature",
            properties: fieldHandoff(feature, fieldReach, meta),
            geometry: feature?.geometry || null,
         },
      ],
   };
}

const escapeXml = (value) =>
   String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");

export function fieldGPX(feature, fieldReach, meta) {
   const p = feature?.properties || {};
   const coords = reachCoordinates(feature, fieldReach);
   const track = flattenCoords(feature?.geometry);
   const access = fieldReach?.access;
   const desc = escapeXml(accessSummary(fieldReach));
   const id = p.id || "trecho";
   const river = p.river || "rio";
   const now = meta?.generated_at || new Date().toISOString();
   const waypoints = [
      ["Início", coords.start],
      ["Meio", coords.middle],
      ["Fim", coords.end],
      ["Centroide", coords.centroid],
   ];
   if (access?.point) waypoints.push(["Acesso", access.point]);

   const lines = [
      '<?xml version="1.0" encoding="UTF-8"?>',
      '<gpx version="1.1" creator="OrBee.Online" xmlns="http://www.topografix.com/GPX/1/1" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd">',
      "  <metadata>",
      `    <name>${escapeXml(`OrBee trecho ${id}`)}</name>`,
      `    <desc>${desc}</desc>`,
      `    <time>${escapeXml(now)}</time>`,
      "  </metadata>",
   ];
   for (const [label, pt] of waypoints) {
      if (!pt) continue;
      lines.push(
         `  <wpt lat="${round6(pt[1])}" lon="${round6(pt[0])}"><name>${escapeXml(
            label
         )}</name><desc>${desc}</desc></wpt>`
      );
   }
   lines.push("  <trk>");
   lines.push(`    <name>${escapeXml(`${id} (${river})`)}</name>`);
   lines.push(`    <desc>${desc}</desc>`);
   lines.push("    <trkseg>");
   for (const pt of track) {
      lines.push(`      <trkpt lat="${round6(pt[1])}" lon="${round6(pt[0])}"/>`);
   }
   lines.push("    </trkseg>");
   lines.push("  </trk>");
   lines.push("</gpx>");
   return `${lines.join("\n")}\n`;
}

export function downloadText(filename, text, type) {
   const blob = new Blob([text], { type });
   const url = URL.createObjectURL(blob);
   const a = document.createElement("a");
   a.href = url;
   a.download = filename;
   a.rel = "noopener";
   document.body.appendChild(a);
   a.click();
   a.remove();
   setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const safeId = (feature) => String(feature?.properties?.id || "trecho");

export function downloadFieldGPX(feature, fieldReach, meta) {
   downloadText(
      `${safeId(feature)}-campo.gpx`,
      fieldGPX(feature, fieldReach, meta),
      "application/gpx+xml;charset=utf-8"
   );
}

export function downloadFieldGeoJSON(feature, fieldReach, meta) {
   downloadText(
      `${safeId(feature)}-campo.geojson`,
      `${JSON.stringify(fieldGeoJSON(feature, fieldReach, meta), null, 2)}\n`,
      "application/geo+json;charset=utf-8"
   );
}
