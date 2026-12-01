"""Geometria v5 integrada (ticket #20, Fase 2).

Camada pura entre o prefactor de geometria ripária (#19) e o build publicado:
compõe a máscara restaurável (buffer variável ∩ HAND ∩ exclusões), mede a
sobreposição com a APP legal, casa trechos v4↔v5 para a ablação e agrega a
cobertura. Sem rede e sem I/O; imports geo (numpy/shapely/pyproj) são LAZY
para o processo web continuar importável sem as dependências do job offline.

Convenções publicadas
---------------------
- **Buffer variável**: ``largura/2 + faixa`` do art. 4º, I (ver
  ``riparian_geometry.py``); sem largura medida/declarada cai no fallback fixo
  de 200 m da v4. O fallback é método, não faixa legal.
- **Largura medida no OSM**: quando existem polígonos
  ``waterway=riverbank``/``natural=water``/``water=*``, a largura do leito é
  ``área_do_polígono_no_trecho / comprimento_do_trecho_dentro_dele``. É uma
  medida geométrica do OSM, não uma verdade de campo; o método e a cobertura
  são publicados por trecho.
- **Máscara restaurável**: pixels do buffer que não são água, urbano, estrada
  ou infraestrutura e cujo HAND é finito e ``<= limiar``. O HAND é opcional
  (``None`` = sem filtro); quando ausente, o build deve declarar o motivo.
- **APP legal**: faixa do art. 4º, I calculada a partir da largura do leito.
  ``legal_app_fraction`` mede a fração do buffer de 200 m da v4 que cai dentro
  dessa faixa; sem largura conhecida o valor é ``None`` (nunca um chute).
- **Ablação**: casa trechos v4 e v5 pelo centroide em CRS projetado e compara
  escore/banda/rank. Só entram pares dentro da distância declarada.

Nada aqui grava artefato, consulta STAC/OSM ou altera score: o job
``backend/jobs/build_v5_geometry.py`` orquestra e publica.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from app.services.common import top_k_ids

# Classes MapBiomas (Coleção 10) que não são superfície restaurável.
# 24 = área urbanizada; 30 = mineração; 31 = aquicultura; 33 = rio/lago/oceano.
MAPBIOMAS_NONRESTORABLE: Dict[str, Tuple[int, ...]] = {
    "water": (33,),
    "urban": (24,),
    "mining": (30,),
    "aquaculture": (31,),
}
MAPBIOMAS_ALL_NONRESTORABLE: Tuple[int, ...] = tuple(
    sorted({c for classes in MAPBIOMAS_NONRESTORABLE.values() for c in classes})
)

# Limiares de HAND publicados na sensibilidade (m). O build escolhe um deles
# pela flag --hand-threshold e publica a sensibilidade completa.
HAND_SENSITIVITY_THRESHOLDS_M: Tuple[float, ...] = (2.0, 5.0, 10.0)
DEFAULT_HAND_THRESHOLD_M = 5.0

# Fontes de máscara que o build sabe compor. A ordem é a publicada.
MASK_SOURCES: Tuple[str, ...] = (
    "water", "urban", "road", "infrastructure", "mapbiomas",
)

# Método do buffer por trecho. ``variable_width`` exige largura medida; sem
# largura o trecho usa o fallback fixo de 200 m. O metadado agregado usa o
# valor composto quando os dois métodos coexistem — um único valor nunca
# esconde a mistura publicada.
BUFFER_METHODS: Tuple[str, ...] = ("variable_width", "fixed_fallback")
BUFFER_METHOD_MIXED = "variable_width_with_fixed_fallback"
BUFFER_METHOD_METADATA_VALUES: Tuple[str, ...] = (
    BUFFER_METHODS + (BUFFER_METHOD_MIXED,))


def buffer_method_for(width_m: Any) -> str:
    """Método real do buffer: largura medida → variável; senão fallback."""
    try:
        width = float(width_m)
    except (TypeError, ValueError):
        return "fixed_fallback"
    return "variable_width" if math.isfinite(width) and width > 0 else (
        "fixed_fallback")


def buffer_method_metadata(
    reaches: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Conta o método real por trecho e publica o agregado sem mistura oculta.

    Cada trecho precisa declarar ``geometry_v5.buffer_method`` (ou
    ``buffer_method``) coerente com a largura: ``variable_width`` só com
    largura medida positiva; ``fixed_fallback`` só sem largura. Valores fora
    do contrato ou mistura inconsistente falham alto.
    """
    counts: Counter = Counter()
    for reach in reaches:
        geo = reach.get("geometry_v5") or {}
        method = geo.get("buffer_method", reach.get("buffer_method"))
        width = reach.get("width_m", geo.get("width_m"))
        if method is None:
            method = buffer_method_for(width)
        if method not in BUFFER_METHODS:
            raise ValueError(
                f"buffer_method inválido em {reach.get('id')!r}: {method!r}")
        expected = buffer_method_for(width)
        if method != expected:
            raise ValueError(
                f"buffer_method mistura largura e método em "
                f"{reach.get('id')!r}: {method!r} com width_m={width!r}")
        counts[str(method)] += 1
    if not counts:
        raise ValueError("buffer_method sem trechos")
    method = (next(iter(counts)) if len(counts) == 1
              else BUFFER_METHOD_MIXED)
    return {
        "buffer_method": method,
        "buffer_methods": dict(sorted(counts.items())),
        "n_reaches": sum(counts.values()),
    }


def apply_buffer_method_metadata(
    manifest: Dict[str, Any],
    methods: Dict[str, Any],
    coverage: Optional[Dict[str, Any]],
    reaches: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Atualiza manifest/methods/coverage com o método real do buffer.

    Recalcula a partir dos trechos publicados, nunca do bloco herdado da
    fonte, para que versões encadeadas não carreguem um metadado velho.
    """
    meta = buffer_method_metadata(reaches)
    geometry = manifest.setdefault("geometry", {})
    geometry.update(meta)
    geometry_m = methods.setdefault("geometry", {})
    geometry_m.update(meta)
    buffer_m = methods.setdefault("buffer", {})
    buffer_m.update(meta)
    if isinstance(coverage, dict):
        buffer_cov = coverage.setdefault("buffer", {})
        buffer_cov["method"] = meta["buffer_method"]
        buffer_cov.update(meta)
    return meta


def _as_bool_mask(mask: Any, name: str) -> Any:
    import numpy as np

    arr = np.asarray(mask)
    if arr.ndim != 2:
        raise ValueError(f"{name} deve ser 2-D, veio shape {arr.shape}")
    return arr.astype(bool)


def _same_shape(*arrays: Any) -> Tuple[int, int]:
    shapes = {tuple(getattr(a, "shape", ())) for a in arrays}
    if len(shapes) != 1:
        raise ValueError(f"máscaras com shapes diferentes: {sorted(shapes)}")
    shape = next(iter(shapes))
    if len(shape) != 2:
        raise ValueError(f"máscaras devem ser 2-D: {shape}")
    return shape  # type: ignore[return-value]


def compose_restorable_mask(
    buffer_mask: Any,
    *,
    hand_mask: Any = None,
    exclusions: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compõe a máscara restaurável e devolve contagens por fonte.

    ``buffer_mask`` é a máscara do buffer ripário; ``hand_mask`` (opcional) é
    a planície elegível (``HAND <= limiar``); ``exclusions`` mapeia
    ``water/urban/road/infrastructure/mapbiomas`` para máscaras booleanas do
    mesmo shape. Pixels excluídos por mais de uma fonte contam em cada fonte e
    uma vez em ``n_excluded``.
    """
    import numpy as np

    buffer = _as_bool_mask(buffer_mask, "buffer_mask")
    arrays = [buffer]
    hand = None if hand_mask is None else _as_bool_mask(hand_mask, "hand_mask")
    if hand is not None:
        arrays.append(hand)
    ex = {}
    for name, mask in (exclusions or {}).items():
        if name not in MASK_SOURCES:
            raise ValueError(f"fonte de máscara desconhecida: {name!r}")
        ex[name] = _as_bool_mask(mask, f"exclusion[{name}]")
        arrays.append(ex[name])
    _same_shape(*arrays)

    excluded = np.zeros(buffer.shape, dtype=bool)
    counts: Dict[str, int] = {}
    for name, mask in ex.items():
        inside = buffer & mask
        counts[f"n_pixels_{name}"] = int(inside.sum())
        excluded |= mask
    hand_ok = buffer if hand is None else (buffer & hand)
    restorable = hand_ok & ~excluded
    n_buffer = int(buffer.sum())
    n_excluded = int((buffer & excluded).sum())
    n_restorable = int(restorable.sum())
    if n_excluded > n_buffer or n_restorable > n_buffer:
        raise ValueError("contagens de máscara inconsistentes com o buffer")
    return {
        "mask": restorable,
        "n_pixels_buffer": n_buffer,
        "n_pixels_excluded": n_excluded,
        "n_pixels_restorable": n_restorable,
        "n_pixels_hand": int((buffer & (np.ones_like(buffer) if hand is None
                                       else hand)).sum()),
        "frac_restorable": (n_restorable / n_buffer) if n_buffer else 0.0,
        "frac_excluded": (n_excluded / n_buffer) if n_buffer else 0.0,
        "counts": counts,
        "sources": sorted(ex),
        "hand_applied": hand is not None,
    }


def mask_stats(
    ndvi: Any,
    valid: Any,
    mask: Any,
    *,
    ndvi_critical: float = 0.2,
    ndvi_moderate: float = 0.5,
) -> Dict[str, Any]:
    """Estatísticas de NDVI na máscara, com NaN explícito quando vazia."""
    import numpy as np

    from app.services.buffer_stats import buffer_stats

    arr = np.asarray(ndvi, dtype="float64")
    ok = _as_bool_mask(valid, "valid")
    m = _as_bool_mask(mask, "mask")
    if arr.shape != ok.shape or arr.shape != m.shape:
        raise ValueError(
            f"ndvi/valid/mask com shapes diferentes: {arr.shape}, {ok.shape}, {m.shape}"
        )
    stats = buffer_stats(
        arr, ok, m, ndvi_critical=ndvi_critical, ndvi_moderate=ndvi_moderate
    )
    # buffer_stats devolve chaves compatíveis com o contrato v4.
    return stats


def buffer_legal_fraction(
    buffer_geometry: Any,
    legal_geometry: Any,
    *,
    crs: Any = "EPSG:32722",
    source_crs: Any = "EPSG:4326",
) -> Dict[str, Any]:
    """Fração do buffer (200 m) que cai na APP legal (art. 4º, I).

    As geometrias entram em ``source_crs`` e são reprojetadas para ``crs``
    (metros) antes da interseção. Devolve ``frac``, áreas e se o buffer é
    válido. Buffer vazio é erro de método (não publica 0 silencioso).
    """
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform as shp_transform
    from shapely.validation import make_valid

    def _valid(geom: Any, name: str) -> Any:
        g = shape(geom) if isinstance(geom, Mapping) else geom
        if getattr(g, "is_empty", True) or g.area <= 0:
            raise ValueError(f"{name} vazia: não é possível medir a APP legal")
        if not g.is_valid:
            g = make_valid(g)
        return g

    buf = _valid(buffer_geometry, "buffer")
    legal = _valid(legal_geometry, "APP legal")
    fwd = Transformer.from_crs(source_crs, crs, always_xy=True)
    buf_m = shp_transform(fwd.transform, buf)
    legal_m = shp_transform(fwd.transform, legal)
    inter = buf_m.intersection(legal_m)
    buf_area = float(buf_m.area)
    legal_area = float(legal_m.area)
    overlap = float(inter.area)
    return {
        "frac": max(0.0, min(1.0, overlap / buf_area)) if buf_area > 0 else None,
        "buffer_area_m2": round(buf_area, 2),
        "legal_area_m2": round(legal_area, 2),
        "overlap_area_m2": round(overlap, 2),
    }


def measure_channel_width(
    line_geometry: Any,
    water_geometries: Iterable[Any],
    *,
    crs: Any = "EPSG:32722",
    source_crs: Any = "EPSG:4326",
    water_crs: Any = None,
    max_width_m: float = 5000.0,
) -> Dict[str, Any]:
    """Largura média do leito a partir de polígonos d'água do OSM.

    A área do polígono é recortada a um corredor de ~meio comprimento em volta
    do trecho antes de dividir pelo comprimento da linha dentro dele. Sem esse
    recorte, um lago grande inflaria a largura (área total / trecho curto).
    ``water_crs`` permite passar polígonos já projetados (evita reprojetar
    milhares de feições por trecho no build). Devolve ``width_m=None`` e
    ``status`` explícito quando não há polígono/largura plausível.
    """
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform as shp_transform

    line = shape(line_geometry) if isinstance(line_geometry, Mapping) else line_geometry
    if getattr(line, "geom_type", None) not in ("LineString", "MultiLineString"):
        raise ValueError(f"linha inválida para largura: {getattr(line, 'geom_type', None)}")
    fwd = Transformer.from_crs(source_crs, crs, always_xy=True)
    line_m = shp_transform(fwd.transform, line)
    water_src = source_crs if water_crs is None else water_crs
    wfwd = (
        None if water_src == crs
        else Transformer.from_crs(water_src, crs, always_xy=True)
    )
    corridor = line_m.buffer(max(50.0, 0.5 * line_m.length + 50.0))
    total_area = 0.0
    total_length = 0.0
    n = 0
    for geom in water_geometries:
        poly = shape(geom) if isinstance(geom, Mapping) else geom
        if getattr(poly, "is_empty", True) or poly.area <= 0:
            continue
        if poly.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        poly_m = poly if wfwd is None else shp_transform(wfwd.transform, poly)
        inter = line_m.intersection(poly_m)
        length = float(getattr(inter, "length", 0.0))
        if length <= 1e-6:
            continue
        local = poly_m.intersection(corridor)
        total_area += float(local.area)
        total_length += length
        n += 1
    if total_length <= 1e-6:
        return {
            "width_m": None, "status": "no_water_polygon",
            "n_polygons": 0, "method": "osm_water_area_over_length",
        }
    width = total_area / total_length
    if not math.isfinite(width) or width <= 0 or width > max_width_m:
        return {
            "width_m": None, "status": "implausible_width",
            "n_polygons": n, "raw_width_m": round(width, 2),
            "method": "osm_water_area_over_length",
        }
    return {
        "width_m": round(width, 2),
        "status": "measured_osm_water_polygon",
        "n_polygons": n,
        "method": "osm_water_area_over_length",
    }


def mapbiomas_mask(class_raster: Any, category: str) -> Any:
    """Máscara bool de uma categoria MapBiomas (água/urbano/mineração/etc.)."""
    import numpy as np

    if category not in MAPBIOMAS_NONRESTORABLE:
        raise ValueError(f"categoria MapBiomas desconhecida: {category!r}")
    arr = np.asarray(class_raster)
    if arr.ndim != 2:
        raise ValueError(f"raster de classes deve ser 2-D: {arr.shape}")
    classes = MAPBIOMAS_NONRESTORABLE[category]
    return np.isin(arr, classes)


def hand_sensitivity(
    hand_values: Any, thresholds: Sequence[float] = HAND_SENSITIVITY_THRESHOLDS_M
) -> Dict[str, Any]:
    """Fração de pixels finitos com ``HAND <= limiar`` para cada limiar."""
    import numpy as np

    arr = np.asarray(hand_values, dtype="float64").ravel()
    finite = arr[np.isfinite(arr)]
    out = {}
    for t in thresholds:
        thr = float(t)
        if not math.isfinite(thr) or thr <= 0:
            raise ValueError(f"limiar de HAND inválido: {t!r}")
        out[f"{thr:g}m"] = (
            float((finite <= thr).mean()) if finite.size else None
        )
    return {"n_finite": int(finite.size), "by_threshold": out}


def match_reaches_by_distance(
    reference: Sequence[Mapping[str, Any]],
    candidate: Sequence[Mapping[str, Any]],
    *,
    max_distance_m: float = 100.0,
    crs: Any = "EPSG:32722",
    source_crs: Any = "EPSG:4326",
) -> List[Dict[str, Any]]:
    """Casa cada trecho de ``reference`` ao candidato mais próximo.

    Entrada: sequências com ``id`` e ``centroid`` ``[lon, lat]``. Distância em
    CRS projetado (metros); empate desempata pelo id do candidato. Devolve só
    pares dentro de ``max_distance_m``, em ordem de ``reference``.
    """
    from pyproj import Transformer

    if max_distance_m <= 0:
        raise ValueError("max_distance_m deve ser > 0")
    transformer = Transformer.from_crs(source_crs, crs, always_xy=True)

    def xy(item: Mapping[str, Any]) -> Tuple[float, float]:
        c = item.get("centroid")
        if not c or len(c) != 2:
            raise ValueError(f"trecho sem centroide: {item.get('id')!r}")
        x, y = transformer.transform(float(c[0]), float(c[1]))
        return float(x), float(y)

    cand_xy = [(str(c.get("id")), *xy(c)) for c in candidate]
    out: List[Dict[str, Any]] = []
    for ref in reference:
        rx, ry = xy(ref)
        best = None
        for cid, cx, cy in cand_xy:
            d = math.hypot(cx - rx, cy - ry)
            if best is None or d < best[0] or (d == best[0] and cid < best[1]):
                best = (d, cid)
        if best is not None and best[0] <= max_distance_m:
            out.append({
                "reference_id": str(ref.get("id")),
                "candidate_id": best[1],
                "distance_m": round(best[0], 2),
            })
    return out


def ablation_summary(
    pairs: Sequence[Mapping[str, Any]],
    *,
    top_k: int = 20,
    band_order: Sequence[str] = ("Baixa", "Média", "Alta", "Urgente"),
) -> Dict[str, Any]:
    """Resume a ablação v4×v5 a partir de pares já casados.

    Cada par: ``v4_id``, ``v5_id``, ``v4_score``, ``v5_score``, ``v4_band``,
    ``v5_band``. Devolve delta, matriz de migração, top-k e rank (Spearman e
    tau-b via ``convergence.rank_agreement``). Sem pares, erro — a ablação não
    pode virar 0 silencioso.
    """
    from app.services.convergence import rank_agreement

    if not pairs:
        raise ValueError("ablação sem pares casados: nada a comparar")
    ids_ref, s4, s5 = [], [], []
    migration: Counter = Counter()
    improved = worsened = same = 0
    deltas = []
    for p in pairs:
        a = float(p["v4_score"])
        b = float(p["v5_score"])
        if not (math.isfinite(a) and math.isfinite(b)):
            raise ValueError(f"escore não finito no par {p}")
        ids_ref.append(str(p["v4_id"]))
        s4.append(a)
        s5.append(b)
        deltas.append(b - a)
        b4, b5 = str(p.get("v4_band")), str(p.get("v5_band"))
        if b4 not in band_order or b5 not in band_order:
            raise ValueError(f"banda inválida no par {p}: {b4!r}/{b5!r}")
        migration[f"{b4}->{b5}"] += 1
        if band_order.index(b5) > band_order.index(b4):
            improved += 1
        elif band_order.index(b5) < band_order.index(b4):
            worsened += 1
        else:
            same += 1
    rank = rank_agreement(s4, s5)
    # O top-k é dos mesmos pares: usamos o id v4 como rótulo nos dois rankings
    # para que a sobreposição meça permanência no topo, não um id novo.
    top4 = top_k_ids(ids_ref, s4, top_k)
    top5 = top_k_ids(ids_ref, s5, top_k)
    common = set(top4) & set(top5)
    n = len(pairs)
    return {
        "method": "paired_v4_v5_geometry",
        "n_pairs": n,
        "score": {
            "mean_v4": round(sum(s4) / n, 4),
            "mean_v5": round(sum(s5) / n, 4),
            "mean_delta": round(sum(deltas) / n, 4),
            "median_delta": round(sorted(deltas)[n // 2], 4),
            "min_delta": round(min(deltas), 4),
            "max_delta": round(max(deltas), 4),
            "n_v5_higher": sum(1 for d in deltas if d > 1e-9),
            "n_v5_lower": sum(1 for d in deltas if d < -1e-9),
            "n_equal": sum(1 for d in deltas if abs(d) <= 1e-9),
        },
        "band_migration": dict(sorted(migration.items())),
        "band_counts": {
            "improved": improved, "worsened": worsened, "same": same,
        },
        "rank": rank,
        "top_k": top_k,
        "top_k_overlap": len(common),
        "top_k_overlap_frac": round(len(common) / max(len(top5), 1), 4),
    }


def coverage_by(
    rows: Sequence[Mapping[str, Any]],
    key: str,
    *,
    length_key: str = "length_m",
) -> List[Dict[str, Any]]:
    """Agrega contagem/comprimento por um campo, em ordem determinística."""
    groups: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        name = str(row.get(key) or "sem_nome")
        g = groups.setdefault(name, {"name": name, "n": 0, "length_m": 0.0})
        g["n"] += 1
        try:
            g["length_m"] += float(row.get(length_key) or 0.0)
        except (TypeError, ValueError):
            raise ValueError(f"comprimento não numérico em {name!r}")
    out = []
    for g in sorted(groups.values(), key=lambda x: (-x["length_m"], x["name"])):
        out.append({
            "name": g["name"],
            "n": g["n"],
            "length_km": round(g["length_m"] / 1000.0, 3),
        })
    return out


def basin_area_km2(geometry: Any, *, crs: Any = "EPSG:32722") -> float:
    """Área geodésica aproximada da bacia (m² → km²) em CRS projetado."""
    from pyproj import Transformer
    from shapely.geometry import shape
    from shapely.ops import transform as shp_transform

    geom = shape(geometry) if isinstance(geometry, Mapping) else geometry
    if getattr(geom, "is_empty", True) or geom.area <= 0:
        raise ValueError("bacia vazia: área não mensurável")
    fwd = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    return round(float(shp_transform(fwd.transform, geom).area) / 1e6, 3)


def summarize_pilot(
    *,
    basin_area_km2_value: float,
    ana_length_km: float,
    pilot_area_km2_value: float,
    n_ana_trechos: int,
    n_reaches: int,
    n_reaches_scored: int,
    n_reaches_with_width: int,
    n_reaches_with_hand: int,
    n_reaches_with_osm: int,
    legal_fraction_mean: Optional[float],
    mask_fractions: Mapping[str, float],
) -> Dict[str, Any]:
    """Resumo publicado no coverage.json (sem inventar cobertura)."""
    if basin_area_km2_value <= 0 or ana_length_km <= 0:
        raise ValueError("bacia/rede ANA precisa de área e comprimento positivos")
    if n_reaches < 0 or n_reaches_scored < 0 or n_reaches_scored > n_reaches:
        raise ValueError("contagem de trechos inválida")
    pilot_frac = pilot_area_km2_value / basin_area_km2_value
    if not 0 <= pilot_frac <= 1.000001:
        raise ValueError("piloto maior que a bacia: recorte inconsistente")
    return {
        "basin_area_km2": round(float(basin_area_km2_value), 3),
        "ana_network_length_km": round(float(ana_length_km), 3),
        "n_ana_trechos": int(n_ana_trechos),
        "pilot_area_km2": round(float(pilot_area_km2_value), 3),
        "pilot_fraction_of_basin": round(pilot_frac, 4),
        "n_reaches": int(n_reaches),
        "n_reaches_scored": int(n_reaches_scored),
        "scored_fraction": round(n_reaches_scored / max(n_reaches, 1), 4),
        "n_reaches_with_width": int(n_reaches_with_width),
        "n_reaches_with_hand": int(n_reaches_with_hand),
        "n_reaches_with_osm_match": int(n_reaches_with_osm),
        "legal_app_fraction_mean": (
            None if legal_fraction_mean is None
            else round(float(legal_fraction_mean), 4)
        ),
        "mask_fractions": {
            k: round(float(v), 4) for k, v in sorted(mask_fractions.items())
        },
    }


def assert_coverage_consistent(coverage: Mapping[str, Any]) -> None:
    """Falha alto se o coverage.json publicar cobertura impossível."""
    n = int(coverage.get("n_reaches") or 0)
    scored = int(coverage.get("n_reaches_scored") or 0)
    if n <= 0:
        raise ValueError("coverage sem trechos")
    if not 0 <= scored <= n:
        raise ValueError(f"n_reaches_scored={scored} fora de [0,{n}]")
    if not 0 < float(coverage.get("basin_area_km2") or 0):
        raise ValueError("coverage sem área de bacia")
    if not 0 < float(coverage.get("ana_network_length_km") or 0):
        raise ValueError("coverage sem comprimento ANA")
    frac = coverage.get("legal_app_fraction_mean")
    if frac is not None and not 0 <= float(frac) <= 1:
        raise ValueError(f"legal_app_fraction_mean fora de [0,1]: {frac}")
    for key, value in (coverage.get("mask_fractions") or {}).items():
        if not 0 <= float(value) <= 1:
            raise ValueError(f"mask_fraction {key} fora de [0,1]: {value}")
