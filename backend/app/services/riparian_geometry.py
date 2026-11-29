"""Geometria ripária pura da v5 (ticket #19, Fase 2).

Sem rede e sem I/O: recebe arrays numpy / geometrias e devolve arrays ou
geometrias. Os imports geo (numpy/shapely/pyproj/rasterio/scipy) são LAZY para
o processo web continuar importável sem as dependências do job offline.

Faixa marginal (Código Florestal)
---------------------------------
Lei 12.651/2012, art. 4º, I: a faixa marginal de curso d'água é medida **da
margem do leito regular** e depende da largura do leito::

    largura do leito (m)   faixa mínima (m)
    < 10                   30
    10 a < 50              50
    50 a < 200             100
    200 a < 600            200
    >= 600                 500

Os limites são semiabertos: exatamente 10 m já cai na classe de 50 m (o texto
legal diz "de 10 a 50 metros"). Nas extremidades em que o texto se sobrepõe
(50, 200 e 600 m), prevalece a classe de **faixa maior** — convenção
conservadora e explícita deste método, não uma escolha silenciosa: 50 m → 100
m, 200 m → 200 m (as duas classes dão 200 m) e 600 m → 500 m.

A geometria de entrada é a **linha central** do rio (convenção OSM
``waterway=river``). Como a faixa começa na margem, o buffer aplicado à linha
é ``largura / 2 + faixa``. Para largura ausente (``None``, NaN, zero ou
negativa) não há classe legal: o buffer cai no fallback fixo de 200 m a partir
da linha (``DEFAULT_BUFFER_M``), que é o buffer publicado da v4 e mantém a v5
comparável quando o OSM não traz ``width``. O fallback é um parâmetro de
método, não uma faixa legal; o build deve publicá-lo no ``methods.json``.

HAND (Height Above Nearest Drainage)
------------------------------------
``HAND(p) = z(p) - z(d(p))``, em que ``d(p)`` é a célula de drenagem mais
próxima em distância euclidiana na grade (``scipy.ndimage.distance_transform_edt``)
e ``z`` é a elevação do DEM. É a definição de HAND sem roteamento de fluxo: não
segue o caminho de menor declive até o rio, então pode superestimar a altura em
vales com níveis de drenagem diferentes e não substitui um HAND hidrológico
roteado. O DEM e a máscara de drenagem precisam estar na mesma grade. Perto da
borda da janela a drenagem mais próxima pode estar fora do raster, o que infla
o HAND local: o build deve trabalhar com margem e recortar a borda.

Política de NaN: células com DEM não finito recebem HAND NaN; células de
drenagem com DEM não finito são ignoradas (o vizinho válido mais próximo é
usado); sem nenhuma drenagem válida, o HAND inteiro é NaN. O HAND não é
truncado em zero: valor negativo indica DEM abaixo da drenagem mais próxima
(artefato de grade) e continua elegível para a máscara.

Máscaras
--------
- ``hand_mask``: pixels com HAND finito e ``HAND <= max_hand_m``. O limiar é
  obrigatório e deve ser declarado no método; não há default escondido.
- ``riparian_buffer_mask``: buffer por feição, cada uma com sua largura de rio;
  pixels cujo centro cai no buffer entram (``all_touched=False``, como na v4).
  Exige grade em CRS projetado (metros). Feição fora da grade contribui zero;
  lista vazia devolve máscara vazia.
- ``rasterize_line_mask``: máscara da linha d'água (drenagem) na grade,
  ``all_touched=True`` para não quebrar a conectividade do rio.

Recorte de linha
----------------
``clip_line_to_bounds`` recorta LineString/MultiLineString à caixa da grade no
mesmo CRS e devolve ``None`` quando não sobra linha (fora, ou toque só num
ponto). É o que evita bufferizar hidrografia fora da bacia/raster.

Fora de escopo: nascentes, lagos/reservatórios e demais hipóteses do art. 4º
(II–IV), APP de encosta/topo, CAR e qualquer estatística de score. Este módulo
não lê nem grava artefato publicado.
"""

from __future__ import annotations

import math
import numbers
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# (limite superior exclusivo da largura, faixa em metros) -- art. 4º, I.
APP_STRIP_TABLE_M: tuple[tuple[float, float], ...] = (
    (10.0, 30.0),
    (50.0, 50.0),
    (200.0, 100.0),
    (600.0, 200.0),
    (math.inf, 500.0),
)

# Buffer fixo (m) a partir da linha quando a largura do rio é desconhecida.
# É o buffer da v4; não é uma faixa legal do Código Florestal.
DEFAULT_BUFFER_M = 200.0

# Segmentos por quadrante do círculo do buffer (shapely). 16 é o default do
# shapely e erra < 1 m num raio de 200 m (bem abaixo do pixel de 10/30 m).
DEFAULT_QUAD_SEGS = 16

_WIDTH_VALUE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*m?\s*$", re.IGNORECASE)
_WIDTH_RANGE_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*m?\s*[-–]\s*(\d+(?:\.\d+)?)\s*m?\s*$",
    re.IGNORECASE,
)


def _width_m(river_width_m: Any) -> float | None:
    """Normaliza a largura: finita e > 0; ausente/inválida vira ``None``."""
    if river_width_m is None or isinstance(river_width_m, bool):
        return None
    try:
        width = float(river_width_m)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(width) or width <= 0:
        return None
    return width


def parse_width_m(value: Any) -> float | None:
    """Largura do rio (m) a partir de uma tag ``width`` do OSM.

    Aceita número ou texto inequívoco (``"12"``, ``"12 m"``, ``"12.5m"``); uma
    faixa (``"10-20"``) usa o ponto médio. Qualquer outra coisa — vírgula
    decimal, ``"~12"``, ``"wide"``, vazio, zero ou negativo — devolve ``None``,
    que o buffer trata como "sem largura" (fallback fixo).
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, numbers.Real):
        return _width_m(value)
    if not isinstance(value, str):
        return None
    text = value.strip()
    match = _WIDTH_VALUE_RE.match(text)
    if match:
        return _width_m(float(match.group(1)))
    match = _WIDTH_RANGE_RE.match(text)
    if match:
        low, high = float(match.group(1)), float(match.group(2))
        if low > high:
            return None
        return _width_m((low + high) / 2.0)
    return None


def app_strip_width_m(river_width_m: Any) -> float:
    """Faixa marginal mínima (m) do art. 4º, I, para a largura do leito.

    A largura é a do leito regular em metros. Faixa ausente/inválida é erro:
    para "rio sem largura" use :func:`buffer_from_centerline_m`, que aplica o
    fallback fixo documentado.
    """
    width = parse_width_m(river_width_m)
    if width is None:
        raise ValueError(
            f"largura do rio ausente ou inválida: {river_width_m!r}"
        )
    for upper, strip in APP_STRIP_TABLE_M:
        if width < upper:
            return strip
    return APP_STRIP_TABLE_M[-1][1]  # inalcançável: a última classe é inf


def buffer_from_centerline_m(river_width_m: Any) -> float:
    """Distância (m) do buffer aplicado à linha central do rio.

    ``largura / 2 + faixa`` (a faixa legal começa na margem). Sem largura,
    devolve ``DEFAULT_BUFFER_M`` (200 m da linha, baseline da v4).
    """
    width = parse_width_m(river_width_m)
    if width is None:
        return DEFAULT_BUFFER_M
    return width / 2.0 + app_strip_width_m(width)


def river_width_from_tags(tags: Mapping[str, Any]) -> float | None:
    """Largura (m) do rio a partir das tags OSM; ``None`` se não declarada.

    Só ``width`` entra: ``waterway=riverbank``/``natural=water`` descrevem
    área, não largura, e ficam para o estágio que tem a geometria.
    """
    if not isinstance(tags, Mapping):
        raise ValueError(f"tags OSM devem ser um mapping: {tags!r}")
    return parse_width_m(tags.get("width"))


def _as_line(geometry: Any) -> Any:
    """Normaliza GeoJSON/shapely LineString|MultiLineString (lazy shapely)."""
    from shapely.geometry import shape

    geom = shape(geometry) if isinstance(geometry, Mapping) else geometry
    if not hasattr(geom, "geom_type") or geom.geom_type not in (
        "LineString",
        "MultiLineString",
    ):
        kind = getattr(geom, "geom_type", type(geom).__name__)
        raise ValueError(
            f"geometria deve ser linha (LineString/MultiLineString), veio {kind}"
        )
    return geom


def _line_parts(geom: Any) -> list[Any]:
    """Partes LineString de uma geometria (recursivo, ignora pontos/áreas)."""
    if geom.is_empty:
        return []
    if geom.geom_type == "LineString":
        return [geom]
    if geom.geom_type in ("MultiLineString", "GeometryCollection"):
        parts: list[Any] = []
        for part in geom.geoms:
            parts.extend(_line_parts(part))
        return parts
    return []


def clip_line_to_bounds(
    geometry: Any, bounds: tuple[float, float, float, float]
) -> Any | None:
    """Recorta a linha à caixa ``(minx, miny, maxx, maxy)`` do mesmo CRS.

    Devolve LineString/MultiLineString com só os trechos dentro da caixa, ou
    ``None`` quando não sobra linha (fora da caixa ou toque apenas num ponto).
    """
    try:
        minx, miny, maxx, maxy = (float(v) for v in bounds)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"bounds deve ser (minx, miny, maxx, maxy): {bounds!r}"
        ) from exc
    if not all(math.isfinite(v) for v in (minx, miny, maxx, maxy)):
        raise ValueError(f"bounds deve ser finito: {bounds!r}")
    if minx >= maxx or miny >= maxy:
        raise ValueError(f"bounds inválido (minx < maxx e miny < maxy): {bounds!r}")

    geom = _as_line(geometry)
    if geom.is_empty:
        return None

    from shapely.geometry import box

    clipped = geom.intersection(box(minx, miny, maxx, maxy))
    parts = _line_parts(clipped)
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    from shapely.geometry import MultiLineString

    return MultiLineString(parts)


# --- grade, CRS e feições --------------------------------------------------


def _grid_shape(shape: Any) -> tuple[int, int]:
    """Valida ``(linhas, colunas)`` positivas e inteiras."""
    try:
        values = list(shape)
    except TypeError as exc:
        raise ValueError(
            f"shape da grade deve ser (linhas, colunas): {shape!r}"
        ) from exc
    if len(values) != 2 or not all(
        isinstance(v, numbers.Integral) and not isinstance(v, bool) and v > 0
        for v in values
    ):
        raise ValueError(
            f"shape da grade deve ser (linhas, colunas) positivas: {shape!r}"
        )
    return int(values[0]), int(values[1])


def _crs(value: Any, *, name: str) -> Any:
    """Normaliza um CRS (EPSG/texto/pyproj) ou falha alto."""
    from pyproj import CRS

    if value is None:
        raise ValueError(f"{name} é obrigatório")
    try:
        return CRS.from_user_input(value)
    except Exception as exc:  # pyproj.CRSError e afins
        raise ValueError(f"{name} inválido: {value!r}") from exc


def _feature_line(feature: Any) -> Any:
    """Linha de uma feição ``{geometry: GeoJSON}``; erro se não for linha."""
    if not isinstance(feature, Mapping) or "geometry" not in feature:
        raise ValueError(
            f"feição deve ser um mapping com 'geometry': {feature!r}"
        )
    return _as_line(feature["geometry"])


def _lines_in_grid(
    features: Iterable[Mapping[str, Any]],
    *,
    crs: Any,
    source_crs: Any,
) -> list[tuple[Any, float | None]]:
    """Reprojeta as linhas para a grade e devolve ``(linha, largura)``."""
    from pyproj import Transformer
    from shapely.ops import transform as shp_transform

    if isinstance(features, (str, bytes, Mapping)):
        raise ValueError(f"features deve ser uma lista de feições: {features!r}")
    try:
        iterator = iter(features)
    except TypeError as exc:
        raise ValueError(
            f"features deve ser uma lista de feições: {features!r}"
        ) from exc

    grid_crs = _crs(crs, name="CRS da grade")
    src_crs = _crs(source_crs, name="source_crs")
    transformer = (
        None
        if src_crs.equals(grid_crs)
        else Transformer.from_crs(src_crs, grid_crs, always_xy=True)
    )

    out: list[tuple[Any, float | None]] = []
    for feature in iterator:
        line = _feature_line(feature)
        if line.is_empty:
            continue
        if transformer is not None:
            line = shp_transform(transformer.transform, line)
        out.append((line, parse_width_m(feature.get("width_m"))))
    return out


def _rasterize(
    geometries: Sequence[Any],
    rows: int,
    cols: int,
    transform: Any,
    *,
    all_touched: bool,
) -> Any:
    """Queima polígonos/linhas em máscara bool na grade (vazio = zeros)."""
    import numpy as np
    import rasterio.features

    if not geometries:
        return np.zeros((rows, cols), dtype=bool)
    burned = rasterio.features.rasterize(
        [(geom, 1) for geom in geometries],
        out_shape=(rows, cols),
        transform=transform,
        fill=0,
        all_touched=all_touched,
        dtype="uint8",
    )
    return burned.astype(bool)


def rasterize_line_mask(
    features: Iterable[Mapping[str, Any]],
    shape: tuple[int, int],
    transform: Any,
    *,
    crs: Any,
    source_crs: Any = "EPSG:4326",
) -> Any:
    """Máscara bool da linha d'água (drenagem) na grade do DEM.

    ``all_touched=True`` para a linha não quebrar entre pixels na diagonal.
    Não exige CRS projetado (não há buffer em metros); feições fora da grade
    simplesmente não aparecem.
    """
    rows, cols = _grid_shape(shape)
    pairs = _lines_in_grid(features, crs=crs, source_crs=source_crs)
    return _rasterize(
        [line for line, _ in pairs],
        rows,
        cols,
        transform,
        all_touched=True,
    )


def riparian_buffer_mask(
    features: Iterable[Mapping[str, Any]],
    shape: tuple[int, int],
    transform: Any,
    *,
    crs: Any,
    source_crs: Any = "EPSG:4326",
    all_touched: bool = False,
    quad_segs: int = DEFAULT_QUAD_SEGS,
) -> Any:
    """Máscara bool do buffer ripário variável por largura do rio.

    Cada feição é ``{"geometry": LineString|MultiLineString, "width_m": ...}``
    com a geometria em ``source_crs``. A distância do buffer vem de
    :func:`buffer_from_centerline_m` (faixa do Código Florestal + meia
    largura; 200 m fixos se ``width_m`` estiver ausente/ilegível).

    A grade precisa estar em CRS projetado (metros). A linha é recortada à
    caixa da grade expandida pelo próprio buffer antes de bufferizar: linha
    fora não contribui, linha parcialmente fora contribui só com a parte que
    alcança a grade. ``all_touched=False`` usa o centro do pixel, como a v4.
    """
    rows, cols = _grid_shape(shape)
    grid_crs = _crs(crs, name="CRS da grade")
    if grid_crs.is_geographic:
        raise ValueError(
            "CRS da grade deve ser projetado (metros) para buffer em metros: "
            f"{grid_crs.to_string()}"
        )
    if not isinstance(quad_segs, numbers.Integral) or quad_segs < 1:
        raise ValueError(f"quad_segs deve ser inteiro >= 1: {quad_segs!r}")

    from rasterio.transform import array_bounds
    from shapely.geometry import box

    minx, miny, maxx, maxy = array_bounds(rows, cols, transform)
    pairs = _lines_in_grid(features, crs=grid_crs, source_crs=source_crs)

    polygons: list[Any] = []
    for line, width in pairs:
        distance = buffer_from_centerline_m(width)
        clipped = clip_line_to_bounds(
            line,
            (minx - distance, miny - distance, maxx + distance, maxy + distance),
        )
        if clipped is None:
            continue
        polygon = clipped.buffer(
            distance,
            quad_segs=int(quad_segs),
            cap_style="round",
            join_style="round",
        )
        if not polygon.is_empty and polygon.area > 0:
            polygons.append(polygon.intersection(box(minx, miny, maxx, maxy)))

    return _rasterize(
        [p for p in polygons if not p.is_empty],
        rows,
        cols,
        transform,
        all_touched=all_touched,
    )


# --- HAND ------------------------------------------------------------------


def _sampling(value: Any) -> tuple[float, float]:
    """Passo físico (linha, coluna) em metros, positivo e finito."""
    try:
        first, second = (float(v) for v in value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"sampling deve ser (passo_linha, passo_coluna) em metros: {value!r}"
        ) from exc
    if not all(math.isfinite(v) and v > 0 for v in (first, second)):
        raise ValueError(
            f"sampling deve ser (passo_linha, passo_coluna) em metros: {value!r}"
        )
    return first, second


def hand_raster(
    dem: Any,
    drainage_mask: Any,
    *,
    sampling: tuple[float, float] | None = None,
) -> Any:
    """HAND (m) por célula: ``z - z(drenagem mais próxima)``.

    Sem roteamento de fluxo: a drenagem mais próxima é a de menor distância
    euclidiana na grade (``scipy.ndimage.distance_transform_edt``); use
    ``sampling=(passo_linha_m, passo_coluna_m)`` se o pixel não for quadrado.

    Célula com DEM não finito vira NaN; drenagem com DEM não finito é ignorada
    (a próxima válida é usada). Sem drenagem válida, tudo NaN. O valor não é
    truncado em zero (negativo = DEM abaixo da drenagem; artefato visível).
    """
    import numpy as np
    from scipy import ndimage

    z = np.asarray(dem, dtype=np.float64)
    drainage = np.asarray(drainage_mask)
    if z.ndim != 2:
        raise ValueError(f"DEM deve ser 2-D, veio shape {z.shape}")
    if z.shape != drainage.shape:
        raise ValueError(
            f"DEM e máscara de drenagem devem ter o mesmo shape: "
            f"{z.shape}, {drainage.shape}"
        )

    finite = np.isfinite(z)
    drainage = drainage.astype(bool) & finite
    if not drainage.any():
        return np.full(z.shape, np.nan, dtype=np.float64)

    step = None if sampling is None else _sampling(sampling)
    # distance_transform_edt mede a distância até o zero mais próximo.
    _, nearest = ndimage.distance_transform_edt(
        ~drainage, sampling=step, return_indices=True
    )
    nearest_elevation = z[tuple(nearest)]
    return np.where(finite, z - nearest_elevation, np.nan)


def hand_mask(
    dem: Any,
    drainage_mask: Any,
    max_hand_m: float,
    *,
    sampling: tuple[float, float] | None = None,
) -> Any:
    """Máscara bool de planície: HAND finito e ``<= max_hand_m``.

    O limiar é obrigatório e deve ser declarado no método (não há default
    escondido). Sem drenagem válida, a máscara é toda falsa.
    """
    import numpy as np

    try:
        threshold = float(max_hand_m)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"max_hand_m deve ser finito e > 0: {max_hand_m!r}"
        ) from exc
    if not math.isfinite(threshold) or threshold <= 0:
        raise ValueError(f"max_hand_m deve ser finito e > 0: {max_hand_m!r}")
    hand = hand_raster(dem, drainage_mask, sampling=sampling)
    return np.isfinite(hand) & (hand <= threshold)
