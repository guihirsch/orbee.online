"""Ticket #21 — funções puras de sinal (índices, composições e tendência).

Seam 2 do spec #15: funções puras sobre arrays sintéticos, sem STAC, rede ou
I/O. Os valores esperados foram calculados à mão a partir das fórmulas
documentadas em ``docs/v5/05-sinal-prefactor.md``.

Convenções exercitadas aqui:

- reflectância óptica em 0..1; entrada fora da faixa não é corrigida por
  padrão (o chamador decide);
- NaN em qualquer banda de entrada → NaN na saída (nunca 0 silencioso);
- denominador zero/não finito → NaN;
- cena ausente (``None``) não vira zero na composição: fica fora da contagem
  válida e reduz ``valid_fraction``;
- série curta devolve resultado explicitamente insuficiente, sem inventar
  tendência.
"""

import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.signal import (  # noqa: E402
    BreakResult,
    CompositeResult,
    SenSlopeResult,
    TrendResult,
    composite_scenes,
    db_to_linear,
    detect_step_break,
    evi,
    linear_to_db,
    linear_trend,
    ndmi,
    ndvi,
    normalize_sar_backscatter,
    normalized_difference,
    rvi_vh_vv,
    savi,
    seasonal_composite,
    seasonal_composites_by_year,
    sen_slope,
    vh_vv_ratio,
)


# --- índices ópticos ------------------------------------------------------


def test_ndvi_formula_e_valores_conferiveis_a_mao():
    red = np.array([0.1, 0.2, 0.4])
    nir = np.array([0.5, 0.2, 0.1])

    out = ndvi(nir, red)

    # (0.5-0.1)/(0.5+0.1)=2/3; (0.2-0.2)/(0.4)=0; (0.1-0.4)/(0.5)=-0.6
    assert out == pytest.approx([2.0 / 3.0, 0.0, -0.6])
    assert out.dtype == np.float64


def test_ndvi_nan_e_denominador_zero_viram_nan_sem_zerar_o_pixel():
    nir = np.array([0.5, np.nan, 0.0, 0.4])
    red = np.array([0.1, 0.2, 0.0, np.nan])

    out = ndvi(nir, red)

    assert out[0] == pytest.approx(2.0 / 3.0)
    assert math.isnan(out[1])
    assert math.isnan(out[2])
    assert math.isnan(out[3])


def test_ndvi_nao_clipa_por_padrao_mas_aceita_clip_opcional():
    nir = np.array([1.0, 0.2])
    red = np.array([-0.1, 0.5])

    raw = ndvi(nir, red)
    clipped = ndvi(nir, red, clip=True)

    assert raw[0] == pytest.approx(1.1 / 0.9)
    assert clipped.tolist() == pytest.approx([1.0, -0.3 / 0.7])
    # O array de entrada não é alterado (função pura, sem in-place).
    assert nir.tolist() == [1.0, 0.2]
    assert red.tolist() == [-0.1, 0.5]


def test_ndvi_exige_mesmo_shape():
    with pytest.raises(ValueError, match="shape"):
        ndvi(np.zeros((2, 2)), np.zeros((3,)))


def test_normalized_difference_e_a_base_dos_indices():
    a = np.array([0.6, 0.2])
    b = np.array([0.2, 0.2])

    out = normalized_difference(a, b)

    assert out == pytest.approx([0.5, 0.0])


def test_ndmi_usa_nir_e_swir1_e_preserva_nan():
    nir = np.array([0.40, 0.20, np.nan])
    swir1 = np.array([0.20, 0.40, 0.10])

    out = ndmi(nir, swir1)

    # (0.4-0.2)/(0.6)=1/3; (0.2-0.4)/(0.6)=-1/3; NaN propaga.
    assert out[0] == pytest.approx(1.0 / 3.0)
    assert out[1] == pytest.approx(-1.0 / 3.0)
    assert math.isnan(out[2])


def test_evi_formula_com_constantes_publicadas():
    nir = np.array([0.5])
    red = np.array([0.1])
    blue = np.array([0.05])

    out = evi(nir, red, blue)

    # 2.5*(0.5-0.1) / (0.5 + 6*0.1 - 7.5*0.05 + 1) = 1.0/1.725
    assert out[0] == pytest.approx(1.0 / 1.725)


def test_evi_denominador_nao_positivo_nao_publica_valor_enganoso():
    # Denominador negativo: EVI perde sentido físico → NaN, não um número
    # negativo qualquer.
    nir = np.array([0.1, np.nan])
    red = np.array([0.1, 0.1])
    blue = np.array([0.5, 0.05])

    out = evi(nir, red, blue)

    assert math.isnan(out[0])
    assert math.isnan(out[1])


def test_savi_aplica_fator_de_solo_e_aceita_l_customizado():
    nir = np.array([0.5, 0.2, np.nan])
    red = np.array([0.1, 0.5, 0.1])

    default = savi(nir, red)
    custom = savi(nir, red, l=0.25)

    # ((0.4)/(0.6+0.5))*1.5 = 0.4/1.1*1.5
    assert default[0] == pytest.approx(0.4 / 1.1 * 1.5)
    assert default[1] == pytest.approx(-0.3 / 1.2 * 1.5)
    assert math.isnan(default[2])
    assert custom[0] == pytest.approx(0.4 / 0.85 * 1.25)


def test_savi_rejeita_l_negativo():
    with pytest.raises(ValueError, match="l"):
        savi(np.array([0.5]), np.array([0.1]), l=-0.1)


# --- SAR (Sentinel-1 GRD, potência linear) --------------------------------


def test_conversao_db_linear_e_ida_e_volta():
    linear = db_to_linear(np.array([0.0, -10.0]))
    db = linear_to_db(np.array([1.0, 0.1]))

    assert linear == pytest.approx([1.0, 0.1])
    assert db == pytest.approx([0.0, -10.0])
    assert linear_to_db(db_to_linear(np.array([-3.5]))) == pytest.approx([-3.5])


def test_conversao_db_nao_inventa_valor_para_nao_positivo():
    out = linear_to_db(np.array([1.0, 0.0, -1.0, np.nan]))

    assert out[0] == pytest.approx(0.0)
    assert math.isnan(out[1])
    assert math.isnan(out[2])
    assert math.isnan(out[3])


def test_rvi_vh_vv_formula_dual_pol_e_casos_de_borda():
    vh = np.array([0.02, 0.0, -0.1, np.nan, 0.1])
    vv = np.array([0.18, 0.0, 0.2, 0.2, 0.1])

    out = rvi_vh_vv(vh, vv)

    # 4*0.02/(0.18+0.02)=0.4; VH=VV=0.1 → 0.4/0.2=2.0
    assert out[0] == pytest.approx(0.4)
    assert math.isnan(out[1])  # soma zero
    assert math.isnan(out[2])  # backscatter negativo
    assert math.isnan(out[3])
    assert out[4] == pytest.approx(2.0)


def test_razao_vh_vv_e_nan_quando_vv_nao_positivo():
    out = vh_vv_ratio(np.array([0.02, 0.0, 0.1]), np.array([0.18, 0.1, 0.0]))

    assert out[0] == pytest.approx(1.0 / 9.0)
    assert out[1] == pytest.approx(0.0)
    assert math.isnan(out[2])


def test_normalizacao_por_angulo_de_incidencia_e_lei_do_cosseno():
    sigma0 = np.ones(4)
    incidence = np.array([0.0, 38.0, 60.0, 90.0])

    out = normalize_sar_backscatter(sigma0, incidence, reference_deg=38.0)

    assert out[0] == pytest.approx(math.cos(math.radians(38.0)))
    assert out[1] == pytest.approx(1.0)
    assert out[2] == pytest.approx(math.cos(math.radians(38.0)) / 0.5)
    assert math.isnan(out[3])  # 90° não tem correção finita


def test_normalizacao_por_angulo_mascara_terreno_ingreme_e_entrada_invalida():
    sigma0 = np.array([1.0, 1.0, -0.1, np.nan])
    incidence = np.array([40.0, 40.0, 40.0, np.nan])
    slope = np.array([10.0, 25.0, 5.0, 5.0])

    out = normalize_sar_backscatter(
        sigma0, incidence, slope_deg=slope, max_slope_deg=20.0
    )

    expected = math.cos(math.radians(38.0)) / math.cos(math.radians(40.0))
    assert out[0] == pytest.approx(expected)
    assert math.isnan(out[1])  # declive > 20°
    assert math.isnan(out[2])  # backscatter negativo
    assert math.isnan(out[3])


def test_normalizacao_por_angulo_rejeita_referencia_invalida():
    with pytest.raises(ValueError, match="reference_deg"):
        normalize_sar_backscatter(np.ones(1), np.ones(1) * 40.0,
                                  reference_deg=90.0)


# --- composições sazonais -------------------------------------------------


def test_composicao_mediana_ignora_nan_e_cena_ausente_mas_conta_na_fracao():
    a = np.array([[1.0, 2.0], [3.0, np.nan]])
    b = np.array([[3.0, 4.0], [5.0, 6.0]])

    result = composite_scenes([a, b, None])

    assert isinstance(result, CompositeResult)
    np.testing.assert_allclose(result.values, [[2.0, 3.0], [4.0, 6.0]])
    assert result.valid_count.tolist() == [[2, 2], [2, 1]]
    # A cena ausente entra no denominador: 2 de 3 cenas válidas.
    np.testing.assert_allclose(
        result.valid_fraction, [[2 / 3, 2 / 3], [2 / 3, 1 / 3]]
    )
    assert result.n_scenes == 3
    assert result.n_used == 2
    assert result.reducer == "median"


def test_composicao_respeita_minimo_de_observacoes_por_pixel():
    a = np.array([[1.0, 2.0], [3.0, np.nan]])
    b = np.array([[3.0, 4.0], [5.0, 6.0]])

    result = composite_scenes([a, b], min_observations=2)

    np.testing.assert_allclose(
        result.values, [[2.0, 3.0], [4.0, np.nan]], equal_nan=True
    )
    assert result.valid_count.tolist() == [[2, 2], [2, 1]]


def test_composicao_media_e_pixel_sem_nenhuma_observacao_vira_nan():
    result = composite_scenes(
        [np.array([[1.0, np.nan]]), np.array([[3.0, np.nan]])],
        reducer="mean",
    )

    assert result.values[0, 0] == pytest.approx(2.0)
    assert math.isnan(result.values[0, 1])
    assert result.valid_count.tolist() == [[2, 0]]
    np.testing.assert_allclose(result.valid_fraction, [[1.0, 0.0]])


def test_composicao_sem_cena_ou_com_shape_divergente_falha_alto():
    with pytest.raises(ValueError, match="cena"):
        composite_scenes([None, None])
    with pytest.raises(ValueError, match="shape"):
        composite_scenes([np.zeros((2, 2)), np.zeros((3,))])
    with pytest.raises(ValueError, match="reducer"):
        composite_scenes([np.zeros((1,))], reducer="max")


def test_composicao_nao_altera_os_arrays_de_entrada():
    a = np.array([[1.0, np.nan]])
    b = np.array([[3.0, 4.0]])
    before_a = a.copy()
    before_b = b.copy()

    composite_scenes([a, b])

    assert np.array_equal(a, before_a, equal_nan=True)
    assert np.array_equal(b, before_b, equal_nan=True)


def test_composicao_sazonal_filtra_meses_e_nao_esconde_cena_ausente():
    scenes = [np.array([[1.0]]), None, np.array([[3.0]]), np.array([[9.0]])]
    dates = [
        date(2023, 6, 1),
        date(2023, 7, 1),
        date(2023, 8, 1),
        date(2023, 12, 1),
    ]

    result = seasonal_composite(scenes, dates, months=[6, 7, 8])

    np.testing.assert_allclose(result.values, [[2.0]])
    assert result.valid_count.tolist() == [[2]]
    # 3 cenas na estação, 2 observações válidas; dezembro fica fora.
    assert result.n_scenes == 3
    assert result.n_used == 2
    np.testing.assert_allclose(result.valid_fraction, [[2 / 3]])


def test_composicao_sazonal_aceita_data_iso_e_estacao_vazia_falha_alto():
    result = seasonal_composite(
        [np.array([[1.0]])], ["2023-06-01T10:00:00"], months=[6]
    )
    np.testing.assert_allclose(result.values, [[1.0]])

    with pytest.raises(ValueError, match="estação"):
        seasonal_composite([np.array([[1.0]])], [date(2023, 12, 1)], months=[6])
    with pytest.raises(ValueError, match="data"):
        seasonal_composite([np.array([[1.0]])], ["2023-13-01"], months=[6])


def test_composicoes_sazonais_por_ano_ordenam_e_preservam_cena_ausente():
    scenes = [
        np.array([[1.0]]), np.array([[2.0]]),  # 2022
        np.array([[3.0]]), None,               # 2023 (julho ausente)
        np.array([[9.0]]),                     # dezembro, fora da estação
    ]
    dates = [
        date(2022, 6, 1), date(2022, 7, 1),
        date(2023, 6, 1), date(2023, 7, 1),
        date(2023, 12, 1),
    ]

    series = seasonal_composites_by_year(scenes, dates, months=[6, 7])

    assert list(series) == [2022, 2023]
    np.testing.assert_allclose(series[2022].values, [[1.5]])
    np.testing.assert_allclose(series[2023].values, [[3.0]])
    assert series[2023].n_scenes == 2
    assert series[2023].n_used == 1
    np.testing.assert_allclose(series[2023].valid_fraction, [[0.5]])


# --- tendência e quebra ---------------------------------------------------


def test_tendencia_linear_recupera_reta_conhecida():
    result = linear_trend([1.0, 3.0, 5.0, 7.0], times=[0.0, 1.0, 2.0, 3.0])

    assert isinstance(result, TrendResult)
    assert result.slope == pytest.approx(2.0)
    assert result.intercept == pytest.approx(1.0)
    assert result.r2 == pytest.approx(1.0)
    assert result.n == 4
    assert result.sufficient is True


def test_tendencia_linear_ignora_pares_com_nan():
    result = linear_trend([1.0, np.nan, 5.0, 7.0], times=[0.0, 1.0, 2.0, 3.0])

    assert result.slope == pytest.approx(2.0)
    assert result.intercept == pytest.approx(1.0)
    assert result.r2 == pytest.approx(1.0)
    assert result.n == 3


def test_tendencia_linear_serie_curta_ou_sem_variavel_e_insuficiente():
    short = linear_trend([1.0, 2.0])
    constant_x = linear_trend([1.0, 2.0, 3.0], times=[2.0, 2.0, 2.0])

    assert short.sufficient is False
    assert short.n == 2
    assert math.isnan(short.slope)
    assert math.isnan(short.intercept)
    assert math.isnan(short.r2)
    assert constant_x.sufficient is False
    assert math.isnan(constant_x.slope)


def test_tendencia_linear_serie_constante_tem_slope_zero_r2_indefinido():
    result = linear_trend([3.0, 3.0, 3.0, 3.0])

    assert result.sufficient is True
    assert result.slope == pytest.approx(0.0)
    assert result.intercept == pytest.approx(3.0)
    assert math.isnan(result.r2)


def test_sen_slope_e_robusto_a_um_outlier():
    result = sen_slope([1.0, 2.0, 3.0, 4.0, 100.0], times=[0, 1, 2, 3, 4])

    assert isinstance(result, SenSlopeResult)
    # Seis pares dos quatro primeiros pontos têm inclinação 1; o outlier não
    # desloca a mediana.
    assert result.slope == pytest.approx(1.0)
    assert result.n == 5
    assert result.n_pairs == 10
    assert result.sufficient is True


def test_sen_slope_serie_curta_nao_inventa_inclinacao():
    result = sen_slope([1.0, 2.0])

    assert result.sufficient is False
    assert result.n == 2
    assert result.n_pairs == 1
    assert math.isnan(result.slope)


def test_quebra_degrau_recupera_indice_tempo_e_medianas():
    result = detect_step_break(
        [1.0, 1.0, 1.0, 5.0, 5.0, 5.0], times=[0, 1, 2, 3, 4, 5]
    )

    assert isinstance(result, BreakResult)
    assert result.index == 3
    assert result.time == pytest.approx(3.0)
    assert result.before == pytest.approx(1.0)
    assert result.after == pytest.approx(5.0)
    assert result.delta == pytest.approx(4.0)
    assert result.magnitude == pytest.approx(4.0)
    assert result.n_before == 3
    assert result.n_after == 3


def test_quebra_com_nan_reporta_indice_original_e_empate_mais_cedo():
    result = detect_step_break(
        [1.0, 1.0, np.nan, 5.0, 5.0, 5.0],
        times=[0, 1, 2, 3, 4, 5],
        min_segment=2,
    )

    # Sequência válida: 1,1,5,5,5; empate em 3/4 resolvido pelo mais cedo.
    assert result.index == 3
    assert result.n_before == 2
    assert result.n_after == 3


def test_quebra_serie_curta_sem_efeito_ou_abaixo_do_limiar_devolve_none():
    assert detect_step_break([1.0, 2.0, 3.0], min_segment=3) is None
    assert detect_step_break([1.0] * 6, min_segment=3) is None
    assert detect_step_break([1.0] * 3 + [2.0] * 3,
                             min_effect=2.0) is None


def test_serie_sazonal_composta_alimenta_tendencia_e_quebra():
    # Cinco anos, três cenas por ano na estação; 2023 tem uma cena ausente.
    years = [2019, 2020, 2021, 2022, 2023]
    scenes = []
    dates = []
    for offset, year in enumerate(years):
        for month in (6, 7, 8):
            if year == 2023 and month == 7:
                scenes.append(None)
            else:
                scenes.append(np.array([[float(offset)]]))
            dates.append(date(year, month, 1))

    series = seasonal_composites_by_year(scenes, dates, months=[6, 7, 8])
    values = [float(series[y].values[0, 0]) for y in years]
    trend = sen_slope(values, times=years)

    assert series[2023].valid_fraction[0, 0] == pytest.approx(2 / 3)
    assert values == [0.0, 1.0, 2.0, 3.0, 4.0]
    assert trend.slope == pytest.approx(1.0)
    assert detect_step_break(values, times=years, min_segment=2).magnitude > 0


# --- determinismo e bordas vazias ----------------------------------------


def test_determinismo_mesmo_input_produz_o_mesmo_output_bit_a_bit():
    red = np.array([[0.1, np.nan], [0.4, 0.2]])
    nir = np.array([[0.5, 0.3], [0.1, 0.2]])
    scenes = [np.array([[1.0, np.nan]]), np.array([[3.0, 4.0]]), None]

    first_ndvi = ndvi(nir, red)
    second_ndvi = ndvi(nir, red)
    first_composite = composite_scenes(scenes)
    second_composite = composite_scenes(scenes)
    first_series = seasonal_composites_by_year(
        [np.array([[1.0]]), np.array([[3.0]])],
        [date(2022, 6, 1), date(2023, 6, 1)],
        months=6,
    )
    second_series = seasonal_composites_by_year(
        [np.array([[1.0]]), np.array([[3.0]])],
        [date(2022, 6, 1), date(2023, 6, 1)],
        months=6,
    )

    assert np.array_equal(first_ndvi, second_ndvi, equal_nan=True)
    assert np.array_equal(
        first_composite.values, second_composite.values, equal_nan=True
    )
    assert np.array_equal(
        first_composite.valid_count, second_composite.valid_count
    )
    assert list(first_series) == list(second_series)
    for year in first_series:
        assert np.array_equal(
            first_series[year].values,
            second_series[year].values,
            equal_nan=True,
        )


def test_series_vazias_ou_todas_nan_nao_quebram_e_sao_insuficientes():
    empty_trend = linear_trend([])
    nan_sen = sen_slope([np.nan, np.nan])
    empty_break = detect_step_break([])

    assert empty_trend.n == 0
    assert empty_trend.sufficient is False
    assert math.isnan(empty_trend.slope)
    assert nan_sen.n == 0
    assert nan_sen.sufficient is False
    assert math.isnan(nan_sen.slope)
    assert empty_break is None


def test_composicao_rejeita_minimo_de_observacoes_invalido():
    with pytest.raises(ValueError, match="min_observations"):
        composite_scenes([np.zeros((1,))], min_observations=0)
