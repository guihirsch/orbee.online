"""Sinal v5 — índices, composições e tendência (ticket #21, prefactor).

Funções puras sobre arrays: sem STAC, rede, I/O ou leitura de artefato. A
entrada é numpy array-like; a saída é float64. Nada aqui altera dados, escore,
bandas ou o contrato publicado da v4.

Convenções (detalhadas em ``docs/v5/05-sinal-prefactor.md``):

- reflectância óptica em 0..1 (Sentinel-2 L2A / 10000); valores fora da faixa
  não são corrigidos por padrão;
- NaN em qualquer entrada → NaN na saída; denominador zero/não finito → NaN;
- ``clip=True`` só corta o índice final em [-1, 1], não mascara entrada;
- composição usa mediana (padrão) ou média dos pixels válidos por posição;
- cena ausente é ``None`` (ou um array todo NaN), nunca zero;
- o mesmo input produz exatamente o mesmo output (sem RNG, sem arredondamento
  dependente de ordem de dicionário).
"""

from __future__ import annotations

import datetime as dt
import math
import warnings
from dataclasses import dataclass
from typing import Any, Iterable, Sequence

import numpy as np

OPTICAL_DTYPE = np.float64
DENOMINATOR_FLOOR = 1e-12


def _as_float_array(value: Any, name: str) -> np.ndarray:
    """Converte para float64 sem alterar o original."""
    try:
        arr = np.asarray(value, dtype=OPTICAL_DTYPE)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} não é numérico: {value!r}") from exc
    return arr


def _finite_scalar(value: Any, name: str) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve ser numérico: {value!r}") from exc
    if not math.isfinite(out):
        raise ValueError(f"{name} deve ser finito: {value!r}")
    return out


def _check_same_shape(arrays: dict[str, np.ndarray]) -> tuple[int, ...]:
    shapes = {name: arr.shape for name, arr in arrays.items()}
    if len(set(shapes.values())) > 1:
        raise ValueError(f"arrays devem ter o mesmo shape: {shapes}")
    return next(iter(shapes.values()))


def normalized_difference(a: Any, b: Any, *, clip: bool = False) -> np.ndarray:
    """``(a - b) / (a + b)`` com denominador seguro.

    Pixels com ``a``/``b`` não finitos ou ``|a+b| <= 1e-12`` viram NaN. O
    índice não é limitado a [-1, 1] por padrão porque reflectância ruidosa
    pode sair da faixa; ``clip=True`` limita só a saída.
    """
    a_arr = _as_float_array(a, "a")
    b_arr = _as_float_array(b, "b")
    _check_same_shape({"a": a_arr, "b": b_arr})

    denominator = a_arr + b_arr
    valid = (
        np.isfinite(a_arr)
        & np.isfinite(b_arr)
        & np.isfinite(denominator)
        & (np.abs(denominator) > DENOMINATOR_FLOOR)
    )
    out = np.full(denominator.shape, np.nan, dtype=OPTICAL_DTYPE)
    np.divide(a_arr - b_arr, denominator, out=out, where=valid)
    if clip:
        out = np.clip(out, -1.0, 1.0)
    return out


def ndvi(nir: Any, red: Any, *, clip: bool = False) -> np.ndarray:
    """NDVI = ``(NIR - RED) / (NIR + RED)``."""
    return normalized_difference(nir, red, clip=clip)


def ndmi(nir: Any, swir1: Any, *, clip: bool = False) -> np.ndarray:
    """NDMI = ``(NIR - SWIR1) / (NIR + SWIR1)``.

    Sentinel-2: NIR = B08 (842 nm), SWIR1 = B11 (1610 nm). Faixa típica
    -1..1; valores altos indicam dossel mais úmido.
    """
    return normalized_difference(nir, swir1, clip=clip)


def evi(
    nir: Any,
    red: Any,
    blue: Any,
    *,
    g: float = 2.5,
    c1: float = 6.0,
    c2: float = 7.5,
    l: float = 1.0,
    clip: bool = False,
) -> np.ndarray:
    """EVI = ``G*(NIR-RED) / (NIR + C1*RED - C2*BLUE + L)``.

    Constantes padrão da literatura (Huete et al., 2002): G=2.5, C1=6,
    C2=7.5, L=1. O denominador precisa ser positivo; quando não é, o pixel
    vira NaN em vez de publicar um valor sem sentido físico. EVI pode passar
    de 1 em alvos muito verdes; por isso não é limitado por padrão.
    """
    g = _finite_scalar(g, "g")
    c1 = _finite_scalar(c1, "c1")
    c2 = _finite_scalar(c2, "c2")
    l = _finite_scalar(l, "l")

    nir_arr = _as_float_array(nir, "nir")
    red_arr = _as_float_array(red, "red")
    blue_arr = _as_float_array(blue, "blue")
    _check_same_shape({"nir": nir_arr, "red": red_arr, "blue": blue_arr})

    denominator = nir_arr + c1 * red_arr - c2 * blue_arr + l
    valid = (
        np.isfinite(nir_arr)
        & np.isfinite(red_arr)
        & np.isfinite(blue_arr)
        & np.isfinite(denominator)
        & (denominator > DENOMINATOR_FLOOR)
    )
    out = np.full(denominator.shape, np.nan, dtype=OPTICAL_DTYPE)
    np.divide(g * (nir_arr - red_arr), denominator, out=out, where=valid)
    if clip:
        out = np.clip(out, -1.0, 1.0)
    return out


def savi(nir: Any, red: Any, *, l: float = 0.5, clip: bool = False) -> np.ndarray:
    """SAVI = ``((NIR-RED) / (NIR+RED+L)) * (1+L)``.

    ``L`` é o fator de ajuste de solo (0.5 no padrão de Huete, 1998; 0.25
    para solo mais exposto). Não existe clip físico em [-1, 1] para SAVI;
    use ``clip=True`` apenas se o chamador quiser a mesma faixa do NDVI.
    """
    l = _finite_scalar(l, "l")
    if l < 0:
        raise ValueError(f"l deve ser >= 0: {l!r}")

    nir_arr = _as_float_array(nir, "nir")
    red_arr = _as_float_array(red, "red")
    _check_same_shape({"nir": nir_arr, "red": red_arr})

    denominator = nir_arr + red_arr + l
    valid = (
        np.isfinite(nir_arr)
        & np.isfinite(red_arr)
        & np.isfinite(denominator)
        & (denominator > DENOMINATOR_FLOOR)
    )
    out = np.full(denominator.shape, np.nan, dtype=OPTICAL_DTYPE)
    np.divide((nir_arr - red_arr) * (1.0 + l), denominator, out=out, where=valid)
    if clip:
        out = np.clip(out, -1.0, 1.0)
    return out


# --- SAR (Sentinel-1 GRD) ------------------------------------------------
#
# Convenção: sigma0 em potência linear (não dB). Converta antes/depois com
# ``db_to_linear``/``linear_to_db``. A correção de terreno (range-Doppler,
# gamma0) é pré-processamento com DEM e não pertence a este módulo; aqui só
# normalizamos o ângulo de incidência e mascaramos declive excessivo como
# proxy conservador para layover/sombra.


def db_to_linear(db: Any) -> np.ndarray:
    """``10 ** (dB / 10)`` para potência (fator 10, não 20)."""
    arr = _as_float_array(db, "db")
    out = np.full(arr.shape, np.nan, dtype=OPTICAL_DTYPE)
    valid = np.isfinite(arr)
    np.power(10.0, arr / 10.0, out=out, where=valid)
    return out


def linear_to_db(linear: Any) -> np.ndarray:
    """``10 * log10(linear)``; zero/negativo/NaN → NaN (não -inf nem 0)."""
    arr = _as_float_array(linear, "linear")
    out = np.full(arr.shape, np.nan, dtype=OPTICAL_DTYPE)
    valid = np.isfinite(arr) & (arr > 0)
    np.log10(arr, out=out, where=valid)
    np.multiply(out, 10.0, out=out, where=valid)
    return out


def vh_vv_ratio(vh: Any, vv: Any) -> np.ndarray:
    """Razão linear ``VH / VV`` (cross-pol / co-pol).

    VH e VV são potências lineares. VH=0 é válido (razão 0); VV<=0 ou
    entrada não finita vira NaN. A razão em dB é ``linear_to_db`` do
    resultado.
    """
    vh_arr = _as_float_array(vh, "vh")
    vv_arr = _as_float_array(vv, "vv")
    _check_same_shape({"vh": vh_arr, "vv": vv_arr})

    valid = (
        np.isfinite(vh_arr)
        & np.isfinite(vv_arr)
        & (vh_arr >= 0)
        & (vv_arr > DENOMINATOR_FLOOR)
    )
    out = np.full(vh_arr.shape, np.nan, dtype=OPTICAL_DTYPE)
    np.divide(vh_arr, vv_arr, out=out, where=valid)
    return out


def rvi_vh_vv(vh: Any, vv: Any) -> np.ndarray:
    """RVI dual-pol = ``4*VH / (VV + VH)`` (Trudel et al., 2012).

    Formulação para Sentinel-1 VV/VH em potência linear (Nasirzadehdizaji et
    al., 2019). Não é limitado a [0, 1]: quando VH=VV o valor é 2; alvos
    naturais ficam abaixo de 1. VH/VV negativos, soma zero ou NaN → NaN.
    """
    vh_arr = _as_float_array(vh, "vh")
    vv_arr = _as_float_array(vv, "vv")
    _check_same_shape({"vh": vh_arr, "vv": vv_arr})

    denominator = vv_arr + vh_arr
    valid = (
        np.isfinite(vh_arr)
        & np.isfinite(vv_arr)
        & (vh_arr >= 0)
        & (vv_arr >= 0)
        & (denominator > DENOMINATOR_FLOOR)
    )
    out = np.full(vh_arr.shape, np.nan, dtype=OPTICAL_DTYPE)
    np.divide(4.0 * vh_arr, denominator, out=out, where=valid)
    return out


def normalize_sar_backscatter(
    sigma0: Any,
    incidence_deg: Any,
    *,
    reference_deg: float = 38.0,
    exponent: float = 1.0,
    slope_deg: Any | None = None,
    max_slope_deg: float = 20.0,
) -> np.ndarray:
    """Normaliza sigma0 linear para um ângulo de incidência de referência.

    Lei do cosseno (assume resposta lambertiana):

    ``sigma0_ref = sigma0 * (cos(reference) / cos(incidence)) ** exponent``

    ``exponent=1`` é a correção geométrica simples; valores empíricos (ex.:
    2) podem ser usados, mas precisam ser publicados junto do resultado.
    Retorna NaN para: ângulo fora de ``[0, 90)``, sigma0 negativo/não finito,
    declive acima de ``max_slope_deg`` (quando ``slope_deg`` é fornecido) e
    referência inválida (esta falha alto com ``ValueError``).

    Isto NÃO substitui a correção de terreno (range-Doppler/gamma0) nem a
    calibração radiométrica: o SAR de entrada deve vir corrigido do
    pré-processamento. O declive é usado só como máscara de qualidade.
    """
    reference = _finite_scalar(reference_deg, "reference_deg")
    if not 0.0 <= reference < 90.0:
        raise ValueError(f"reference_deg deve estar em [0, 90): {reference!r}")
    exponent = _finite_scalar(exponent, "exponent")
    if exponent < 0:
        raise ValueError(f"exponent deve ser >= 0: {exponent!r}")

    sigma_arr = _as_float_array(sigma0, "sigma0")
    incidence_arr = _as_float_array(incidence_deg, "incidence_deg")
    _check_same_shape({"sigma0": sigma_arr, "incidence_deg": incidence_arr})

    valid = (
        np.isfinite(sigma_arr)
        & (sigma_arr >= 0)
        & np.isfinite(incidence_arr)
        & (incidence_arr >= 0)
        & (incidence_arr < 90.0)
    )

    if slope_deg is not None:
        max_slope = _finite_scalar(max_slope_deg, "max_slope_deg")
        if max_slope < 0:
            raise ValueError(f"max_slope_deg deve ser >= 0: {max_slope!r}")
        slope_arr = _as_float_array(slope_deg, "slope_deg")
        _check_same_shape({"sigma0": sigma_arr, "slope_deg": slope_arr})
        valid = valid & np.isfinite(slope_arr) & (np.abs(slope_arr) <= max_slope)

    # Fora dos ângulos válidos, usa 0° só para evitar divisão por zero; o
    # resultado é mascarado em seguida.
    safe_incidence = np.where(valid, incidence_arr, 0.0)
    factor = (
        math.cos(math.radians(reference))
        / np.cos(np.deg2rad(safe_incidence))
    ) ** exponent
    return np.where(valid, sigma_arr * factor, np.nan)


@dataclass(frozen=True)
class CompositeResult:
    """Resultado de uma composição por pixel.

    ``valid_count`` é o número de cenas finitas naquela posição;
    ``valid_fraction`` divide pelo número de cenas fornecidas (incluindo
    ``None``), então cena ausente reduz a fração em vez de virar zero.
    ``values`` usa NaN onde não há observação suficiente.
    """

    values: np.ndarray
    valid_count: np.ndarray
    valid_fraction: np.ndarray
    n_scenes: int
    n_used: int
    reducer: str


def _parse_date(value: Any) -> dt.date:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value[:10])
        except ValueError as exc:
            raise ValueError(f"data inválida: {value!r}") from exc
    raise ValueError(f"data inválida: {value!r}")


def _parse_months(months: Any) -> set[int]:
    if isinstance(months, int):
        raw = [months]
    else:
        try:
            raw = list(months)
        except TypeError as exc:
            raise ValueError(f"months deve ser iterável de 1..12: {months!r}") from exc
    out: set[int] = set()
    for month in raw:
        try:
            value = int(month)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"mês inválido: {month!r}") from exc
        if not 1 <= value <= 12:
            raise ValueError(f"mês fora de 1..12: {month!r}")
        out.add(value)
    if not out:
        raise ValueError("months não pode ser vazio")
    return out


def composite_scenes(
    scenes: Sequence[Any],
    *,
    reducer: str = "median",
    min_observations: int = 1,
) -> CompositeResult:
    """Compõe uma sequência de cenas (arrays ou ``None``) por pixel.

    ``reducer`` aceita ``"median"`` (padrão, robusto a outliers) ou
    ``"mean"``. Cada posição usa apenas valores finitos; ``None`` representa
    cena ausente e entra em ``n_scenes``/``valid_fraction``, mas não na
    estatística. Com ``min_observations`` maior que o número de observações
    finitas da posição, o valor vira NaN (não 0). Sem nenhuma cena-array,
    falha alto: não existe grade para inventar.

    A ordem das cenas não altera a mediana/média (determinismo); empates da
    mediana ímpar são o próprio valor, e a mediana par é a média dos dois
    centrais.
    """
    if reducer not in ("median", "mean"):
        raise ValueError(f"reducer inválido: {reducer!r}")
    try:
        min_obs = int(min_observations)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"min_observations deve ser inteiro >= 1: {min_observations!r}"
        ) from exc
    if min_obs < 1:
        raise ValueError(f"min_observations deve ser >= 1: {min_observations!r}")

    items = list(scenes)
    if not items:
        raise ValueError("sem cenas para compor")
    arrays = [None if scene is None else _as_float_array(scene, "cena")
              for scene in items]
    used = [arr for arr in arrays if arr is not None]
    if not used:
        raise ValueError("sem cenas-array válidas para compor")

    shape = used[0].shape
    for arr in used[1:]:
        if arr.shape != shape:
            raise ValueError(
                f"cenas devem ter o mesmo shape: {shape} e {arr.shape}"
            )

    stack = np.stack(used)
    finite = np.isfinite(stack)
    valid_count = finite.sum(axis=0).astype(np.int64)

    if reducer == "median":
        with warnings.catch_warnings():
            # Posições sem nenhuma observação são mascaradas abaixo; o
            # warning de "All-NaN slice" é esperado e não deve vazar.
            warnings.simplefilter("ignore", RuntimeWarning)
            values = np.nanmedian(np.where(finite, stack, np.nan), axis=0)
    else:
        total = np.where(finite, stack, 0.0).sum(axis=0)
        values = np.divide(
            total,
            valid_count,
            out=np.full(valid_count.shape, np.nan, dtype=OPTICAL_DTYPE),
            where=valid_count > 0,
        )

    values = np.asarray(values, dtype=OPTICAL_DTYPE)
    values = np.where(valid_count >= min_obs, values, np.nan)
    valid_fraction = valid_count.astype(OPTICAL_DTYPE) / float(len(items))
    return CompositeResult(
        values=values,
        valid_count=valid_count,
        valid_fraction=valid_fraction,
        n_scenes=len(items),
        n_used=len(used),
        reducer=reducer,
    )


def seasonal_composite(
    scenes: Sequence[Any],
    dates: Sequence[Any],
    months: Iterable[int],
    *,
    reducer: str = "median",
    min_observations: int = 1,
) -> CompositeResult:
    """Compõe apenas as cenas cujo mês pertence à estação.

    ``dates`` é paralelo a ``scenes`` e aceita ``date``, ``datetime`` ou ISO
    8601 (os 10 primeiros caracteres viram a data). Cena fora da estação não
    entra nem no numerador nem no denominador. ``None`` dentro da estação é
    cena ausente e reduz ``valid_fraction``. Sem nenhuma cena na estação,
    falha alto em vez de devolver uma grade vazia sem shape.
    """
    items = list(scenes)
    date_items = list(dates)
    if len(items) != len(date_items):
        raise ValueError(
            f"scenes e dates devem ter o mesmo tamanho: "
            f"{len(items)} != {len(date_items)}"
        )
    season = _parse_months(months)
    parsed = [_parse_date(value) for value in date_items]
    selected = [
        scene for scene, day in zip(items, parsed) if day.month in season
    ]
    if not selected:
        raise ValueError(
            f"sem cenas na estação {sorted(season)}: "
            f"{len(parsed)} cenas fornecidas"
        )
    return composite_scenes(
        selected, reducer=reducer, min_observations=min_observations
    )


def seasonal_composites_by_year(
    scenes: Sequence[Any],
    dates: Sequence[Any],
    months: Iterable[int],
    *,
    reducer: str = "median",
    min_observations: int = 1,
) -> dict[int, CompositeResult]:
    """Compõe a estação separadamente por ano, em ordem crescente de ano.

    É o insumo natural da tendência/quebra (uma observação composta por ano).
    Anos sem nenhuma cena na estação não aparecem no dicionário; um ano com
    cenas mas todas ``None`` falha alto, para a lacuna não virar silêncio.
    """
    items = list(scenes)
    date_items = list(dates)
    if len(items) != len(date_items):
        raise ValueError(
            f"scenes e dates devem ter o mesmo tamanho: "
            f"{len(items)} != {len(date_items)}"
        )
    season = _parse_months(months)
    parsed = [_parse_date(value) for value in date_items]
    groups: dict[int, list[Any]] = {}
    for scene, day in zip(items, parsed):
        if day.month in season:
            groups.setdefault(day.year, []).append(scene)
    if not groups:
        raise ValueError(
            f"sem cenas na estação {sorted(season)}: "
            f"{len(parsed)} cenas fornecidas"
        )
    return {
        year: composite_scenes(
            groups[year], reducer=reducer, min_observations=min_observations
        )
        for year in sorted(groups)
    }


# --- tendência e quebra ---------------------------------------------------


@dataclass(frozen=True)
class TrendResult:
    """Ajuste linear ``y = intercept + slope*x`` sobre pares finitos."""

    slope: float
    intercept: float
    r2: float
    n: int
    sufficient: bool


@dataclass(frozen=True)
class SenSlopeResult:
    """Inclinação robusta de Theil–Sen (mediana das inclinações par a par)."""

    slope: float
    n: int
    n_pairs: int
    sufficient: bool


@dataclass(frozen=True)
class BreakResult:
    """Uma quebra de degrau descritiva entre dois segmentos.

    ``index`` é a posição original do primeiro ponto do segundo segmento;
    ``time`` é o tempo correspondente; ``before``/``after`` são as medianas
    dos segmentos; ``delta = after - before``. Não é teste de significância.
    """

    index: int
    time: float
    before: float
    after: float
    delta: float
    magnitude: float
    n_before: int
    n_after: int


def _validate_min_observations(value: Any, *, name: str, minimum: int) -> int:
    try:
        out = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} deve ser inteiro >= {minimum}: {value!r}") from exc
    if out < minimum:
        raise ValueError(f"{name} deve ser >= {minimum}: {value!r}")
    return out


def _paired_series(
    values: Any, times: Any | None
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    y = _as_float_array(values, "values").ravel()
    if times is None:
        x = np.arange(y.size, dtype=OPTICAL_DTYPE)
    else:
        x = _as_float_array(times, "times").ravel()
        if x.size != y.size:
            raise ValueError(
                f"values e times devem ter o mesmo tamanho: {y.size} != {x.size}"
            )
    positions = np.arange(y.size, dtype=np.int64)
    valid = np.isfinite(x) & np.isfinite(y)
    return x[valid], y[valid], positions[valid]


def linear_trend(
    values: Any,
    times: Any | None = None,
    *,
    min_observations: int = 3,
) -> TrendResult:
    """OLS simples sobre pares finitos ``(times, values)``.

    ``times`` numérico (ano, dia, índice); o slope sai na unidade de ``times``.
    Com menos de ``min_observations`` pares ou ``times`` constante, devolve
    ``sufficient=False`` e NaN — não uma reta inventada. Série constante tem
    slope 0 e ``r2=NaN`` (variância total zero, razão indefinida).
    """
    min_obs = _validate_min_observations(
        min_observations, name="min_observations", minimum=2
    )
    x, y, _ = _paired_series(values, times)
    n = int(y.size)
    if n < min_obs:
        return TrendResult(float("nan"), float("nan"), float("nan"), n, False)

    x_bar = float(x.mean())
    y_bar = float(y.mean())
    dx = x - x_bar
    sxx = float(np.sum(dx * dx))
    if not math.isfinite(sxx) or sxx <= 0.0:
        return TrendResult(float("nan"), float("nan"), float("nan"), n, False)

    slope = float(np.sum(dx * (y - y_bar)) / sxx)
    intercept = y_bar - slope * x_bar
    residuals = y - (intercept + slope * x)
    ss_res = float(np.sum(residuals * residuals))
    ss_tot = float(np.sum((y - y_bar) ** 2))
    r2 = float("nan") if ss_tot <= 0.0 else 1.0 - ss_res / ss_tot
    return TrendResult(slope, intercept, r2, n, True)


def sen_slope(
    values: Any,
    times: Any | None = None,
    *,
    min_observations: int = 3,
) -> SenSlopeResult:
    """Theil–Sen: mediana das inclinações entre todos os pares finitos.

    Robusto a outliers; O(n²) no número de pares (séries anuais são curtas).
    Tempos repetidos não geram par (divisão por zero) e são ignorados no par,
    mas contam em ``n``. Sem pares válidos ou série curta → NaN/suficiente
    falso.
    """
    min_obs = _validate_min_observations(
        min_observations, name="min_observations", minimum=2
    )
    x, y, _ = _paired_series(values, times)
    n = int(y.size)
    slopes: list[float] = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            dx = float(x[j] - x[i])
            if dx == 0.0:
                continue
            slopes.append(float((y[j] - y[i]) / dx))
    n_pairs = len(slopes)
    if n < min_obs or n_pairs == 0:
        return SenSlopeResult(float("nan"), n, n_pairs, False)
    return SenSlopeResult(float(np.median(slopes)), n, n_pairs, True)


def detect_step_break(
    values: Any,
    times: Any | None = None,
    *,
    min_segment: int = 3,
    min_effect: float = 0.0,
) -> BreakResult | None:
    """Detecta uma única quebra de degrau pela maior diferença de medianas.

    Para cada corte com pelo menos ``min_segment`` observações finitas de cada
    lado, calcula ``|mediana(depois) - mediana(antes)|``; escolhe o maior
    (empate → corte mais cedo). Se o maior efeito não superar ``min_effect``,
    devolve ``None``. É descritivo, não um teste de significância: não fornece
    p-valor e não deve ser lido como causalidade. A ordem de ``values`` é
    assumida cronológica. NaN é removido antes do corte; ``index``/``time``
    se referem à posição original.
    """
    min_seg = _validate_min_observations(
        min_segment, name="min_segment", minimum=1
    )
    threshold = _finite_scalar(min_effect, "min_effect")
    if threshold < 0:
        raise ValueError(f"min_effect deve ser >= 0: {threshold!r}")

    x, y, positions = _paired_series(values, times)
    n = int(y.size)
    if n < 2 * min_seg:
        return None

    best: BreakResult | None = None
    best_magnitude = -1.0
    for split in range(min_seg, n - min_seg + 1):
        before = float(np.median(y[:split]))
        after = float(np.median(y[split:]))
        delta = after - before
        magnitude = abs(delta)
        # Estritamente maior: empate mantém o corte mais cedo.
        if magnitude > best_magnitude:
            best_magnitude = magnitude
            best = BreakResult(
                index=int(positions[split]),
                time=float(x[split]),
                before=before,
                after=after,
                delta=delta,
                magnitude=magnitude,
                n_before=split,
                n_after=n - split,
            )
    if best is None or best.magnitude <= threshold:
        return None
    return best
