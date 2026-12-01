"""API v2 — portal comunitário de bacias (leitura PÚBLICA, sem login).

Tudo aqui serve artefatos versionados gerados offline por
backend/jobs/build_basin.py. Sem acesso a banco, sem credencial externa,
sem import pesado: o processo web só lê arquivos JSON.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse

from app.core.config import settings

router = APIRouter()

CACHE_HEADERS = {"Cache-Control": "public, max-age=3600"}
CACHE_TILES = {"Cache-Control": "public, max-age=86400, immutable"}

_SAFE = re.compile(r"^[A-Za-z0-9_-]+$")
LAYERS = {"ndvi_sr"}
MIN_ZOOM, MAX_ZOOM = 13, 17


def _data_root() -> Path:
    # backend/data/basins (JOBS_DATA_DIR relativo à pasta backend/)
    root = Path(__file__).resolve().parents[3] / settings.JOBS_DATA_DIR
    return root


def _basin_dir(basin: str, version: Optional[str]) -> Path:
    root = _data_root()
    bdir = root / basin
    if not bdir.is_dir():
        raise HTTPException(status_code=404, detail=f"Bacia desconhecida: {basin}")
    if version is None:
        version = _latest_version(bdir)
        if version is None:
            raise HTTPException(status_code=404, detail=f"Bacia sem versões: {basin}")
    vdir = bdir / version
    if not vdir.is_dir():
        raise HTTPException(status_code=404, detail=f"Versão inexistente: {basin}/{version}")
    return vdir


def _version_state(bdir: Path) -> Dict[str, Any]:
    """Lê cada manifest uma vez e deriva preview/frozen/latest da bacia.

    Antes, ``list_basins`` chamava quatro helpers e cada um relia os mesmos
    manifest 5–6×. Aqui a varredura é única; ``built_at`` e o nome desempatam
    a versão mais recente de cada categoria.
    """
    versions: List[str] = []
    records: Dict[str, Dict[str, Any]] = {}
    if bdir.is_dir():
        for vdir in sorted(p for p in bdir.iterdir() if p.is_dir()):
            versions.append(vdir.name)
            try:
                doc = json.loads((vdir / "manifest.json").read_text())
            except (OSError, json.JSONDecodeError):
                continue
            records[vdir.name] = {
                "version": vdir.name,
                "built_at": str(doc.get("built_at") or ""),
                "preview": doc.get("preview") is True,
                "frozen": (doc.get("frozen") is True
                           or doc.get("candidate") is True),
            }
    previews = [v for v in versions
                if records.get(v, {}).get("preview")]
    frozen = [v for v in versions
              if records.get(v, {}).get("frozen")]

    def newest(names: List[str]) -> Optional[str]:
        if not names:
            return None
        return max(names, key=lambda name: (
            records.get(name, {}).get("built_at", ""), name))

    excluded = set(previews) | set(frozen)
    stable = [v for v in versions if v not in excluded]
    return {
        "versions": versions,
        "previews": previews,
        "frozen": frozen,
        "preview": newest(previews),
        "candidate": newest(frozen),
        "latest": ((stable or versions)[-1] if versions else None),
    }


def _preview_versions(bdir: Path) -> List[str]:
    """Todas as versões marcadas com ``preview: true`` no manifest (v5+)."""
    return _version_state(bdir)["previews"]


def _frozen_versions(bdir: Path) -> List[str]:
    """Versões congeladas/candidatas: não são preview e não viram latest."""
    return _version_state(bdir)["frozen"]


def _frozen_version(bdir: Path) -> Optional[str]:
    """Candidata congelada mais recente (v5), se houver."""
    return _version_state(bdir)["candidate"]


def _preview_version(bdir: Path) -> Optional[str]:
    """Preview mais recente (``built_at``; nome é só desempate)."""
    return _version_state(bdir)["preview"]


def _latest_version(bdir: Path) -> Optional[str]:
    """Versão estável mais recente; previews e candidatas nunca viram latest.

    Pode haver mais de uma preview (v5-geometria, v5-sinal, ...) e uma
    candidata congelada (v5). Todas ficam fora do ``latest``; a v4 continua
    sendo a última versão estável até a promoção explícita.
    """
    return _version_state(bdir)["latest"]


def _read_json(path: Path) -> Any:
    if not path.is_file():
        raise HTTPException(status_code=404, detail=f"Artefato ausente: {path.name}")
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        raise HTTPException(status_code=500, detail=f"Artefato inválido: {path.name}") from e


def _ok(payload: Any) -> JSONResponse:
    return JSONResponse(content=payload, headers=CACHE_HEADERS)


@router.get("/basins")
async def list_basins() -> JSONResponse:
    """Lista bacias publicadas e suas versões."""
    root = _data_root()
    out: List[Dict[str, Any]] = []
    if root.is_dir():
        for bdir in sorted(root.iterdir()):
            if not bdir.is_dir():
                continue
            state = _version_state(bdir)
            out.append({
                "basin": bdir.name,
                "versions": state["versions"],
                "latest": state["latest"],
                "preview": state["preview"],
                "previews": state["previews"],
                "frozen": state["frozen"],
                "candidate": state["candidate"],
            })
    return _ok(out)


@router.get("/methods")
async def get_methods(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Metodologia aberta do índice (pesos versionados — antídoto a greenwashing)."""
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "methods.json"))


@router.get("/reaches")
async def list_reaches(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
    min_priority: Optional[str] = Query(
        None, description="Filtra banda mínima: Baixa|Média|Alta|Urgente"),
    band: Optional[str] = Query(None, description="Filtra banda exata"),
) -> JSONResponse:
    """GeoJSON de trechos com score + breakdown + stats por janela."""
    vdir = _basin_dir(basin, version)
    fc = _read_json(vdir / "reaches.geojson")
    feats = fc.get("features", [])
    order = {"Baixa": 0, "Média": 1, "Alta": 2, "Urgente": 3}
    if band is not None:
        if band not in order:
            raise HTTPException(status_code=422, detail=f"Banda inválida: {band}")
        feats = [f for f in feats if f["properties"].get("band") == band]
    if min_priority is not None:
        if min_priority not in order:
            raise HTTPException(status_code=422, detail=f"Banda inválida: {min_priority}")
        feats = [f for f in feats
                 if order.get(f["properties"].get("band"), -1) >= order[min_priority]]
    return _ok({**fc, "features": feats})


@router.get("/reaches/{reach_id}")
async def get_reach(
    reach_id: str,
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Detalhe de um trecho (score, componentes, stats, geometria)."""
    vdir = _basin_dir(basin, version)
    fc = _read_json(vdir / "reaches.geojson")
    for f in fc.get("features", []):
        if f["properties"].get("id") == reach_id:
            doc = _sr_summary(vdir)
            if doc:
                for r in doc.get("reaches", []):
                    if r.get("id") == reach_id:
                        return _ok({**f, "sr": r})
            return _ok(f)
    raise HTTPException(status_code=404, detail=f"Trecho inexistente: {reach_id}")


@router.get("/summary")
async def get_summary(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Resumo agregado da bacia/versão."""
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "summary.json"))


@router.get("/manifest")
async def get_manifest(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Proveniência do build (quando, como, com o quê)."""
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "manifest.json"))


@router.get("/field")
async def get_field(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Modo campo (aditivo): acesso, lugar, áreas protegidas e declive.

    404 em versões sem o artefato (v1–v3 continuam servindo o payload antigo).
    """
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "field.json"))


@router.get("/portfolio")
async def get_portfolio(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Portfólio top-20 da v5-portfolio (custo/acesso e comparação).

    404 em versões sem o artefato; o portal cai no payload antigo.
    """
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "portfolio.json"))


@router.get("/uncertainty")
async def get_uncertainty(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Incerteza/robustez da v5 congelada (ticket #25).

    404 em versões sem o artefato; o portal cai no payload antigo.
    """
    vdir = _basin_dir(basin, version)
    return _ok(_read_json(vdir / "uncertainty.json"))


def _sr_summary(vdir: Path) -> Optional[Dict[str, Any]]:
    p = vdir / "sr_summary.json"
    if not p.is_file():
        return None
    return _read_json(p)


@router.get("/sr-summary")
async def get_sr_summary(
    basin: str = Query("pardo"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Gates G1/G2 por trecho + proveniência do modelo (404 se sem SR)."""
    vdir = _basin_dir(basin, version)
    doc = _sr_summary(vdir)
    if doc is None:
        raise HTTPException(status_code=404, detail="Sem build de SR nesta versão")
    return _ok(doc)


def _checked(value: str, what: str) -> str:
    if not _SAFE.match(value or ""):
        raise HTTPException(status_code=422, detail=f"{what} inválido: {value}")
    return value


@router.get("/tilejson")
async def get_tilejson(
    basin: str = Query("pardo"),
    reach_id: str = Query(...),
    layer: str = Query("ndvi_sr"),
    version: Optional[str] = Query(None),
) -> JSONResponse:
    """Documento TileJSON 2.2.0 p/ consumo direto no MapLibre."""
    _checked(basin, "bacia")
    _checked(reach_id, "trecho")
    if layer not in LAYERS:
        raise HTTPException(status_code=422, detail=f"Camada inválida: {layer}")
    vdir = _basin_dir(basin, version)
    tdir = vdir / "sr" / reach_id / "tiles" / layer
    if not tdir.is_dir():
        raise HTTPException(status_code=404, detail="Tiles inexistentes p/ este trecho")
    # bounds do trecho (reaches.geojson), fallback: bacia toda
    bounds = [-52.8, -29.6, -52.4, -29.3]
    try:
        fc = _read_json(vdir / "reaches.geojson")
        for f in fc.get("features", []):
            if f["properties"].get("id") == reach_id:
                import math

                xs = [c[0] for c in f["geometry"]["coordinates"]]
                ys = [c[1] for c in f["geometry"]["coordinates"]]
                bounds = [min(xs), min(ys), max(xs), max(ys)]
                break
    except HTTPException:
        pass
    return _ok({
        "tilejson": "2.2.0",
        "name": f"{basin}/{reach_id}/{layer}",
        "tiles": [f"/api/v2/tiles/{basin}/{reach_id}/{layer}/{{z}}/{{x}}/{{y}}.png"],
        "bounds": bounds,
        "minzoom": MIN_ZOOM,
        "maxzoom": MAX_ZOOM,
        "tileSize": 256,
    })


@router.get("/tiles/{basin}/{reach_id}/{layer}/{z}/{x}/{y_png}")
async def get_tile(
    basin: str, reach_id: str, layer: str, z: int, x: int, y_png: str,
    version: Optional[str] = Query(None),
):
    """Tile PNG pré-renderizado (XYZ). Fora do range → 404."""
    _checked(basin, "bacia")
    _checked(reach_id, "trecho")
    if layer not in LAYERS:
        raise HTTPException(status_code=422, detail=f"Camada inválida: {layer}")
    if not (MIN_ZOOM <= z <= MAX_ZOOM and 0 <= x < 2 ** z):
        raise HTTPException(status_code=404, detail="Tile fora do range")
    if not y_png.endswith(".png") or not y_png[:-4].isdigit():
        raise HTTPException(status_code=404, detail="Tile inválido")
    y = int(y_png[:-4])
    if not (0 <= y < 2 ** z):
        raise HTTPException(status_code=404, detail="Tile fora do range")
    vdir = _basin_dir(basin, version)
    tile = (vdir / "sr" / reach_id / "tiles" / layer / str(z) / str(x) / f"{y}.png")
    try:
        resolved = tile.resolve()
        vdir_resolved = vdir.resolve()
    except OSError:
        raise HTTPException(status_code=404, detail="Tile inexistente")
    if not resolved.is_relative_to(vdir_resolved) or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Tile inexistente")
    return FileResponse(resolved, media_type="image/png", headers=CACHE_TILES)
