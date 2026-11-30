#!/usr/bin/env python3
"""Build do modo campo (ticket #18) — artefato aditivo `field.json`.

Lê o `reaches.geojson` publicado (v4), consulta o OSM (Overpass) para acesso,
localidades e áreas protegidas, amostra um DEM ~30 m para o declive e grava
`field.json` ao lado do GeoJSON. **Não recalcula nem altera score, banda,
componentes, stats ou geometria**: o artefato é indexado por `id`.

Uso típico (rede; cacheia OSM e tiles DEM fora do repo):

    /tmp/orbee-jobs/bin/python backend/jobs/build_field.py \
      --basin taquari --version v4 --publish

Sem DEM (entrega distância e registra o declive para o #24):

    python backend/jobs/build_field.py --basin taquari --version v4 --no-dem

Teste offline do cálculo (sem rede, com fixture OSM local):

    python backend/jobs/build_field.py --basin taquari --version v4 \
      --osm-fixture caminho/osm.json --no-dem --out /tmp/field.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

DEFAULT_OVERPASS = [
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
DEFAULT_DEM_URL = (
    "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
)
DEFAULT_CACHE_DIR = Path("/tmp/orbee-jobs/field")


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build do modo campo (aditivo)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--version", default="v4")
    p.add_argument("--reaches", default=None,
                   help="GeoJSON de entrada (default: backend/data/basins/<b>/<v>)")
    p.add_argument("--out", default=None,
                   help="Saída field.json (default: ao lado do reaches.geojson)")
    p.add_argument("--publish", action="store_true",
                   help="Copia o field.json para frontend/public/data/basins/...")
    p.add_argument("--publish-dir", default=None,
                   help="Diretório de publicação (default: frontend/public/.../v)")
    p.add_argument(
        "--osm-cache", default=None,
        help="Cache do JSON do Overpass (default: /tmp/orbee-jobs/field/...)",
    )
    p.add_argument("--osm-fixture", default=None,
                   help="JSON do Overpass local (pula a rede; útil em teste)")
    p.add_argument("--refresh", action="store_true",
                   help="Ignora o cache OSM e consulta de novo")
    p.add_argument("--osm-endpoint", action="append", default=None,
                   help="Endpoint Overpass (pode repetir; default: mirrors)")
    p.add_argument("--margin-m", type=float, default=3000.0,
                   help="Margem (m) do bbox de busca de vias/localidades")
    p.add_argument("--protected-margin-m", type=float, default=5000.0,
                   help="Margem (m) do bbox de áreas protegidas")
    p.add_argument("--access-max-m", type=float, default=20000.0)
    p.add_argument("--protected-max-m", type=float, default=2000.0)
    p.add_argument("--dem-zoom", type=int, default=13)
    p.add_argument("--dem-url", default=DEFAULT_DEM_URL)
    p.add_argument("--dem-cache", default=None,
                   help="Cache de tiles PNG (default: /tmp/orbee-jobs/field/dem)")
    p.add_argument("--no-dem", action="store_true",
                   help="Não consulta DEM; publica declive indisponível (#24)")
    p.add_argument("--timeout", type=float, default=240.0)
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, flush=True)


def _load_json(path: Path) -> Any:
    return json.loads(Path(path).read_text())


def _write_json_atomic(path: Path, obj: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _default_paths(args) -> Tuple[Path, Path, Path]:
    base = REPO_ROOT / "backend" / "data" / "basins" / args.basin / args.version
    reaches = Path(args.reaches) if args.reaches else base / "reaches.geojson"
    out = Path(args.out) if args.out else base / "field.json"
    pub_dir = (
        Path(args.publish_dir) if args.publish_dir
        else REPO_ROOT / "frontend" / "public" / "data" / "basins"
        / args.basin / args.version
    )
    return reaches, out, pub_dir


def _reach_bbox(reaches_fc: Dict[str, Any]) -> Tuple[float, float, float, float]:
    lons: List[float] = []
    lats: List[float] = []
    for f in reaches_fc.get("features") or []:
        coords = (f.get("geometry") or {}).get("coordinates") or []
        # LineString ou MultiLineString
        def walk(c):
            if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
                lons.append(float(c[0]))
                lats.append(float(c[1]))
            else:
                for x in c or []:
                    walk(x)
        walk(coords)
    if not lons:
        raise ValueError("GeoJSON sem geometria de trechos")
    return min(lons), min(lats), max(lons), max(lats)


def _expand_bbox(bbox, margin_m: float):
    minx, miny, maxx, maxy = bbox
    lat0 = (miny + maxy) / 2
    dlat = margin_m / 110_574.0
    dlon = margin_m / (111_320.0 * max(0.2, math.cos(math.radians(lat0))))
    return minx - dlon, miny - dlat, maxx + dlon, maxy + dlat


def _overpass_query(bbox, protected_bbox) -> str:
    s, w, n, e = bbox[1], bbox[0], bbox[3], bbox[2]
    ps, pw = protected_bbox[1], protected_bbox[0]
    pn, pe = protected_bbox[3], protected_bbox[2]
    classes = "track|unclassified|service|residential"
    places = "city|town|village|hamlet|locality|isolated_dwelling"
    return (
        "[out:json][timeout:240];\n"
        "(\n"
        f'  way["highway"~"^({classes})$"]({s},{w},{n},{e});\n'
        f'  node["place"~"^({places})$"]({s},{w},{n},{e});\n'
        f'  way["boundary"="protected_area"]({ps},{pw},{pn},{pe});\n'
        f'  relation["boundary"="protected_area"]({ps},{pw},{pn},{pe});\n'
        f'  way["leisure"="nature_reserve"]({ps},{pw},{pn},{pe});\n'
        f'  relation["leisure"="nature_reserve"]({ps},{pw},{pn},{pe});\n'
        ");\n"
        "out geom;\n"
    )


def fetch_overpass(query: str, endpoints: Iterable[str], *, timeout: float,
                   retries: int, quiet: bool = False) -> Dict[str, Any]:
    last_err: Optional[Exception] = None
    for endpoint in endpoints:
        for attempt in range(retries + 1):
            try:
                log(f"OSM: consultando {endpoint} (tentativa {attempt + 1})", quiet)
                req = urllib.request.Request(
                    endpoint,
                    data=query.encode("utf-8"),
                    headers={
                        "User-Agent": "orbee-field-mode/1.0 (portal comunitario)",
                        "Accept": "application/json",
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                doc = json.loads(raw)
                if "elements" not in doc:
                    raise ValueError("resposta Overpass sem 'elements'")
                return doc
            except Exception as exc:  # noqa: BLE001 - job tenta o próximo mirror
                last_err = exc
                wait = min(2 ** attempt, 20)
                log(f"OSM: falha ({exc}); aguardando {wait}s", quiet)
                time.sleep(wait)
    raise RuntimeError(f"Overpass indisponível em todos os endpoints: {last_err}")


def load_osm_doc(args, query: str) -> Dict[str, Any]:
    if args.osm_fixture:
        doc = _load_json(Path(args.osm_fixture))
        n = len(doc.get("elements") or [])
        log(f"OSM: fixture {args.osm_fixture} ({n} elementos)", args.quiet)
        return doc
    cache = Path(args.osm_cache) if args.osm_cache else (
        DEFAULT_CACHE_DIR / f"osm_{args.basin}_{args.version}.json"
    )
    if cache.is_file() and not args.refresh:
        doc = _load_json(cache)
        log(f"OSM: cache {cache} ({len(doc.get('elements') or [])} elementos)",
            args.quiet)
        return doc
    doc = fetch_overpass(
        query,
        args.osm_endpoint or DEFAULT_OVERPASS,
        timeout=args.timeout,
        retries=args.retries,
        quiet=args.quiet,
    )
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    log(f"OSM: {len(doc.get('elements') or [])} elementos → cache {cache}",
        args.quiet)
    return doc


class TerrariumDEM:
    """Sampler de elevação dos tiles Terrarium (Mapzen/SRTM, ~30 m).

    Falha de rede/tile devolve `None` para aquele ponto; o perfil de declive
    decide se ainda há amostras suficientes. Nada é inventado.
    """

    def __init__(self, *, url: str, zoom: int, cache_dir: Path,
                 timeout: float = 30.0, retries: int = 2, quiet: bool = False):
        self.url = url
        self.zoom = zoom
        self.cache_dir = Path(cache_dir)
        self.timeout = timeout
        self.retries = retries
        self.quiet = quiet
        self._tiles: Dict[Tuple[int, int], Optional[Any]] = {}
        self.failures = 0
        self.fetches = 0

    def _tile_xy(self, lon: float, lat: float) -> Tuple[int, int, float, float]:
        n = 2 ** self.zoom
        x = (lon + 180.0) / 360.0 * n
        lat_rad = math.radians(max(-85.05112878, min(85.05112878, lat)))
        y = (
            1.0
            - math.log(math.tan(lat_rad) + 1.0 / math.cos(lat_rad)) / math.pi
        ) / 2.0 * n
        tx, ty = int(math.floor(x)), int(math.floor(y))
        px = (x - tx) * 256.0
        py = (y - ty) * 256.0
        return tx, ty, px, py

    def _load_tile(self, tx: int, ty: int):
        key = (tx, ty)
        if key in self._tiles:
            return self._tiles[key]
        cache_path = self.cache_dir / str(self.zoom) / str(tx) / f"{ty}.png"
        data = None
        if cache_path.is_file():
            data = cache_path.read_bytes()
        else:
            url = self.url.format(z=self.zoom, x=tx, y=ty)
            for attempt in range(self.retries + 1):
                try:
                    req = urllib.request.Request(
                        url, headers={"User-Agent": "orbee-field-mode/1.0"})
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        data = resp.read()
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_bytes(data)
                    self.fetches += 1
                    break
                except Exception:  # noqa: BLE001 - tile ausente vira None
                    if attempt >= self.retries:
                        data = None
                        self.failures += 1
                    else:
                        time.sleep(1 + attempt)
        img = None
        if data:
            try:
                from PIL import Image

                img = Image.open(BytesIO(data)).convert("RGB")
            except Exception:  # noqa: BLE001
                img = None
        self._tiles[key] = img
        return img

    def __call__(self, lon: float, lat: float) -> Optional[float]:
        tx, ty, px, py = self._tile_xy(lon, lat)
        img = self._load_tile(tx, ty)
        if img is None:
            return None
        x = max(0, min(255, int(px)))
        y = max(0, min(255, int(py)))
        r, g, b = img.getpixel((x, y))
        return (r * 256.0 + g + b / 256.0) - 32768.0


def main(argv=None) -> int:
    from app.services.field_mode import build_field_payload

    args = parse_args(argv)
    reaches_path, out_path, publish_dir = _default_paths(args)
    if not reaches_path.is_file():
        print(f"ERRO: reaches.geojson não encontrado: {reaches_path}", file=sys.stderr)
        return 2
    reaches_fc = _load_json(reaches_path)
    n_reaches = len(reaches_fc.get("features") or [])
    if not n_reaches:
        print("ERRO: GeoJSON sem trechos", file=sys.stderr)
        return 2

    bbox = _reach_bbox(reaches_fc)
    access_bbox = _expand_bbox(bbox, args.margin_m)
    protected_bbox = _expand_bbox(bbox, args.protected_margin_m)
    query = _overpass_query(access_bbox, protected_bbox)
    osm_doc = load_osm_doc(args, query)

    dem_sampler = None
    dem_meta = {
        "name": "Mapzen Terrain Tiles (Terrarium)",
        "url": "https://registry.opendata.aws/terrain-tiles/",
        "license": "CC-BY 4.0 (SRTM e outras fontes públicas)",
        "zoom": args.dem_zoom,
    }
    if not args.no_dem:
        cache_dir = (
            Path(args.dem_cache) if args.dem_cache
            else DEFAULT_CACHE_DIR / "dem"
        )
        dem_sampler = TerrariumDEM(
            url=args.dem_url,
            zoom=args.dem_zoom,
            cache_dir=cache_dir,
            quiet=args.quiet,
        )
        log(f"DEM: Terrarium z{args.dem_zoom} (cache {cache_dir})", args.quiet)
    else:
        dem_meta["status"] = "disabled"
        log("DEM: desabilitado (--no-dem); declive fica para o #24", args.quiet)

    generated_at = dt.datetime.now(dt.timezone.utc).isoformat()
    osm_meta = {
        "url": (args.osm_endpoint[0] if args.osm_endpoint else DEFAULT_OVERPASS[0]),
        "queried_at": generated_at,
        "timestamp_osm_base": (osm_doc.get("osm3s") or {}).get("timestamp_osm_base"),
    }
    field = build_field_payload(
        reaches_fc,
        osm_doc.get("elements") or [],
        basin=args.basin,
        version=args.version,
        dem_sampler=dem_sampler,
        generated_at=generated_at,
        osm_meta=osm_meta,
        dem_meta=dem_meta,
        access_max_m=args.access_max_m,
        protected_max_m=args.protected_max_m,
    )
    _write_json_atomic(out_path, field)
    log(f"OK: {n_reaches} trechos → {out_path}", args.quiet)
    counts = field.get("counts") or {}
    log(f"  acesso: {counts.get('with_access')}/{n_reaches} · "
        f"lugar: {counts.get('with_place')} · "
        f"protegidas: {counts.get('with_protected_area')} · "
        f"declive: {counts.get('with_slope')}", args.quiet)
    if dem_sampler is not None:
        log(f"  DEM: {dem_sampler.fetches} tiles baixados, "
            f"{dem_sampler.failures} falhas", args.quiet)
    if args.publish:
        target = publish_dir / "field.json"
        _write_json_atomic(target, field)
        log(f"  publicado: {target}", args.quiet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
