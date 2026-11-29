"""Ticket #19 — geometria ripária pura da v5 (sem rede, sem I/O).

Seam 2 do spec #15: funções puras sobre raster/DEM sintéticos. Aqui entram a
tabela de faixa marginal do Código Florestal, o buffer variável por largura, o
recorte de linha e o HAND/máscara. Nada toca STAC, OSM, arquivo ou score.

Os valores esperados são a tabela legal (Lei 12.651/2012, art. 4º, I) e
resultados conferidos à mão em grades minúsculas.
"""

import math
import sys
from pathlib import Path

import numpy as np
import pytest
from pyproj import Transformer
from rasterio.transform import from_origin
from shapely.geometry import LineString, MultiLineString

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.riparian_geometry import (  # noqa: E402
    APP_STRIP_TABLE_M,
    DEFAULT_BUFFER_M,
    app_strip_width_m,
    buffer_from_centerline_m,
    clip_line_to_bounds,
    hand_mask,
    hand_raster,
    parse_width_m,
    rasterize_line_mask,
    riparian_buffer_mask,
    river_width_from_tags,
)

UTM = 32722  # zona 22S (Vale do Taquari)
X0, Y0 = 500_000.0, 7_000_000.0
RES = 10.0
ROWS = COLS = 40
SHAPE = (ROWS, COLS)
TRANSFORM = from_origin(X0, Y0, RES, RES)  # canto NW, linhas para o sul

_TO_WGS84 = Transformer.from_crs(f"EPSG:{UTM}", "EPSG:4326", always_xy=True)


def _to_wgs84(x: float, y: float) -> list[float]:
    lon, lat = _TO_WGS84.transform(x, y)
    return [lon, lat]


def _line_feature(
    xs: list[float], ys: list[float], width_m: float | None = None
) -> dict:
    return {
        "geometry": {
            "type": "LineString",
            "coordinates": [_to_wgs84(x, y) for x, y in zip(xs, ys)],
        },
        "width_m": width_m,
    }


def test_tabela_do_codigo_florestal_usa_as_cinco_classes():
    # Lei 12.651/2012, art. 4º, I, a-e: largura do leito regular -> faixa.
    assert APP_STRIP_TABLE_M == (
        (10.0, 30.0),
        (50.0, 50.0),
        (200.0, 100.0),
        (600.0, 200.0),
        (math.inf, 500.0),
    )

    # Limites são semiabertos: no texto que se sobrepõe (10, 50, 200, 600)
    # prevalece a faixa maior, convenção conservadora publicada no módulo.
    expected = {
        0.1: 30.0,
        9.999: 30.0,
        10.0: 50.0,
        49.999: 50.0,
        50.0: 100.0,
        199.999: 100.0,
        200.0: 200.0,
        599.999: 200.0,
        600.0: 500.0,
        2500.0: 500.0,
    }
    for width, strip in expected.items():
        assert app_strip_width_m(width) == pytest.approx(strip)


def test_rio_sem_largura_cai_no_buffer_fixo_da_v4():
    # Sem largura (None/NaN/zero/negativa) não há classe legal: a faixa
    # sozinha é indefinida, mas o buffer cai no fixo de 200 m a partir da
    # linha d'água, que é o buffer publicado da v4 (comparável).
    assert DEFAULT_BUFFER_M == 200.0
    for missing in (None, float("nan"), 0.0, -3.0):
        with pytest.raises(ValueError, match="largura"):
            app_strip_width_m(missing)
        assert buffer_from_centerline_m(missing) == DEFAULT_BUFFER_M


def test_buffer_conta_meia_largura_do_leito_ate_a_margem():
    # A faixa legal é medida da margem do leito regular, não do centro da
    # linha: buffer = largura/2 + faixa.
    assert buffer_from_centerline_m(20.0) == pytest.approx(10.0 + 50.0)
    assert buffer_from_centerline_m(100.0) == pytest.approx(50.0 + 100.0)
    assert buffer_from_centerline_m(600.0) == pytest.approx(300.0 + 500.0)


def test_largura_do_osm_e_lida_de_forma_tolerante():
    # Tags do OSM são texto livre; só o que é inequívoco vira número.
    assert parse_width_m("12") == pytest.approx(12.0)
    assert parse_width_m("12 m") == pytest.approx(12.0)
    assert parse_width_m(" 12.5m ") == pytest.approx(12.5)
    assert parse_width_m(12) == pytest.approx(12.0)
    assert parse_width_m("10-20") == pytest.approx(15.0)  # média da faixa
    assert parse_width_m("10 – 20 m") == pytest.approx(15.0)

    # Incerteza vira "sem largura" (e o buffer cai no fallback), nunca chute.
    for junk in (None, "", "wide", "12,5", "~12", float("nan"), 0, -2, True):
        assert parse_width_m(junk) is None


def test_largura_vem_do_tag_width_do_osm():
    assert river_width_from_tags({"waterway": "river", "width": "35 m"}) == 35.0
    assert river_width_from_tags({"waterway": "river"}) is None
    assert river_width_from_tags({"waterway": "riverbank"}) is None
    with pytest.raises(ValueError, match="tags"):
        river_width_from_tags(None)  # type: ignore[arg-type]


def test_recorte_de_linha_a_caixa_da_grade():
    line = LineString([(-10.0, 0.5), (10.0, 0.5)])

    clipped = clip_line_to_bounds(line, (0.0, 0.0, 1.0, 1.0))

    assert clipped.geom_type == "LineString"
    assert clipped.equals(LineString([(0.0, 0.5), (1.0, 0.5)]))
    assert clipped.length == pytest.approx(1.0)


def test_linha_fora_ou_so_tocando_a_caixa_vira_none():
    # Totalmente fora: nada a bufferizar.
    outside = LineString([(2.0, 2.0), (3.0, 3.0)])
    assert clip_line_to_bounds(outside, (0, 0, 1, 1)) is None
    # Toca só o canto (interseção é um ponto, não uma linha).
    corner = LineString([(1.0, 1.0), (2.0, 2.0)])
    assert clip_line_to_bounds(corner, (0, 0, 1, 1)) is None


def test_recorte_mantem_so_os_trechos_de_linha_e_aceita_geojson():
    multi = MultiLineString([
        [(2.0, 2.0), (3.0, 3.0)],      # fora
        [(-1.0, 0.5), (0.5, 0.5)],     # metade dentro
    ])
    clipped = clip_line_to_bounds(multi, (0, 0, 1, 1))
    assert clipped is not None
    assert clipped.geom_type == "LineString"
    assert clipped.length == pytest.approx(0.5)

    geojson = {
        "type": "LineString",
        "coordinates": [[-1.0, 0.25], [2.0, 0.25]],
    }
    assert clip_line_to_bounds(geojson, (0, 0, 1, 1)).length == pytest.approx(1.0)


def test_recorte_rejeita_caixa_invalida_e_geometria_que_nao_e_linha():
    with pytest.raises(ValueError, match="bounds"):
        clip_line_to_bounds(LineString([(0, 0), (1, 1)]), (1, 0, 1, 1))
    with pytest.raises(ValueError, match="linha"):
        clip_line_to_bounds({"type": "Point", "coordinates": [0, 0]}, (0, 0, 1, 1))


# --- máscaras na grade do DEM ---------------------------------------------


def test_buffer_variavel_usa_a_classe_de_largura_do_rio():
    # Linha horizontal no centro da linha 20; largura 20 m -> faixa 50 m,
    # buffer = 10 + 50 = 60 m (6 pixels de 10 m).
    y = Y0 - 20.5 * RES
    feature = _line_feature([X0, X0 + COLS * RES], [y, y], width_m=20.0)

    mask = riparian_buffer_mask([feature], SHAPE, TRANSFORM, crs=UTM)

    assert mask.dtype == bool
    assert mask.shape == SHAPE
    # 50 m (~5 px) dentro; 70 m (~7 px) fora, com folga p/ o erro do buffer.
    assert mask[20, 20] and mask[15, 20] and mask[25, 20]
    assert not mask[13, 20] and not mask[27, 20]
    # A linha cobre a grade inteira na horizontal.
    assert mask[20, 0] and mask[20, -1]


def test_largura_pequena_usa_a_faixa_de_30_m():
    y = Y0 - 20.5 * RES
    feature = _line_feature([X0, X0 + COLS * RES], [y, y], width_m=5.0)

    mask = riparian_buffer_mask([feature], SHAPE, TRANSFORM, crs=UTM)

    # buffer = 2.5 + 30 = 32.5 m: 30 m dentro, 40 m fora.
    assert mask[17, 20] and mask[23, 20]
    assert not mask[16, 20] and not mask[24, 20]


def test_rio_sem_largura_usa_o_buffer_fixo_de_200_m():
    y = Y0 - 18.5 * RES  # linha 18
    feature = _line_feature([X0, X0 + COLS * RES], [y, y], width_m=None)

    mask = riparian_buffer_mask([feature], SHAPE, TRANSFORM, crs=UTM)

    # 180 m até a linha 0 entra; 210 m até a linha 39 fica fora do buffer.
    assert mask[0, 20]
    assert not mask[39, 20]


def test_buffer_fora_do_raster_e_lista_vazia_dao_mascara_vazia():
    outside = _line_feature(
        [X0, X0 + COLS * RES], [Y0 + 2000.0, Y0 + 2000.0], width_m=None
    )

    empty = riparian_buffer_mask([outside], SHAPE, TRANSFORM, crs=UTM)
    assert empty.shape == SHAPE
    assert empty.dtype == bool
    assert not empty.any()

    no_features = riparian_buffer_mask([], SHAPE, TRANSFORM, crs=UTM)
    assert not no_features.any()


def test_linha_parcialmente_fora_e_recortada_antes_do_buffer():
    y = Y0 - 20.5 * RES
    # Começa 1 km a oeste e termina 195 m antes da borda leste.
    feature = _line_feature([X0 - 1000.0, X0 + 200.0], [y, y], width_m=5.0)

    mask = riparian_buffer_mask([feature], SHAPE, TRANSFORM, crs=UTM)

    assert mask[20, 10]
    # O buffer da ponta (32,5 m) não alcança x0+300.
    assert not mask[20, 30]


def test_buffer_exige_grade_em_crs_projetado():
    y = Y0 - 20.5 * RES
    feature = _line_feature([X0, X0 + COLS * RES], [y, y], width_m=20.0)
    geographic = from_origin(-52.0, -29.5, 0.0001, 0.0001)

    with pytest.raises(ValueError, match="projetado"):
        riparian_buffer_mask([feature], SHAPE, geographic, crs=4326)


def test_buffer_rejeita_geometria_que_nao_e_linha():
    point = {"geometry": {"type": "Point", "coordinates": [-52.0, -29.5]}}

    with pytest.raises(ValueError, match="linha"):
        riparian_buffer_mask([point], SHAPE, TRANSFORM, crs=UTM)


def test_all_touched_inclui_todos_os_pixels_do_buffer():
    diagonal = _line_feature(
        [X0, X0 + COLS * RES], [Y0, Y0 - ROWS * RES], width_m=5.0
    )

    center = riparian_buffer_mask(
        [diagonal], SHAPE, TRANSFORM, crs=UTM, all_touched=False
    )
    touched = riparian_buffer_mask(
        [diagonal], SHAPE, TRANSFORM, crs=UTM, all_touched=True
    )

    assert np.all(~center | touched)  # touched é superconjunto de center
    assert touched.sum() > center.sum()
    assert touched[0, 0] and touched[ROWS - 1, COLS - 1]


def test_mascara_de_drenagem_marca_a_linha_na_grade():
    diagonal = _line_feature(
        [X0, X0 + COLS * RES], [Y0, Y0 - ROWS * RES], width_m=None
    )

    mask = rasterize_line_mask([diagonal], SHAPE, TRANSFORM, crs=UTM)

    assert mask.dtype == bool
    assert mask.shape == SHAPE
    assert mask[0, 0] and mask[ROWS - 1, COLS - 1]
    # all_touched mantém a linha conectada: toda linha tem ao menos 1 pixel.
    assert all(mask[row].any() for row in range(ROWS))
    assert mask.sum() >= ROWS
    assert not rasterize_line_mask([], SHAPE, TRANSFORM, crs=UTM).any()


# --- HAND ------------------------------------------------------------------


def _hand_dem() -> np.ndarray:
    """DEM 3x3 com drenagem no canto esquerdo do meio (elevação 9)."""
    return np.array(
        [
            [10.0, 11.0, 12.0],
            [9.0, 10.0, 11.0],
            [8.0, 9.0, 10.0],
        ]
    )


def _hand_drainage() -> np.ndarray:
    drainage = np.zeros((3, 3), dtype=bool)
    drainage[1, 0] = True
    return drainage


def test_hand_e_a_diferenca_para_a_drenagem_mais_proxima():
    # Distâncias euclidianas na grade até (1,0); alturas conferidas à mão.
    expected = np.array(
        [
            [1.0, 2.0, 3.0],
            [0.0, 1.0, 2.0],
            [-1.0, 0.0, 1.0],
        ]
    )

    hand = hand_raster(_hand_dem(), _hand_drainage())

    assert hand.shape == (3, 3)
    assert hand.dtype == np.float64
    np.testing.assert_allclose(hand, expected)
    # Valor negativo é preservado: DEM abaixo da drenagem é artefato visível,
    # não zero silencioso.
    assert hand[2, 0] == pytest.approx(-1.0)


def test_hand_sem_drenagem_ou_sem_dem_finito_e_tudo_nan():
    dem = _hand_dem()
    no_drain = np.zeros((3, 3), dtype=bool)

    assert np.isnan(hand_raster(dem, no_drain)).all()
    assert np.isnan(hand_raster(np.full((3, 3), np.nan), _hand_drainage())).all()


def test_hand_ignora_dem_nao_finito_sem_contaminar_os_vizinhos():
    dem = _hand_dem()
    dem[0, 1] = np.nan

    hand = hand_raster(dem, _hand_drainage())

    assert np.isnan(hand[0, 1])
    # Só a célula inválida é NaN; as demais continuam iguais.
    expected = np.array(
        [
            [1.0, np.nan, 3.0],
            [0.0, 1.0, 2.0],
            [-1.0, 0.0, 1.0],
        ]
    )
    np.testing.assert_allclose(hand, expected, equal_nan=True)


def test_hand_pula_drenagem_com_dem_nan_e_usa_a_proxima_valida():
    dem = np.array(
        [
            [10.0, 11.0, 12.0],
            [np.nan, 10.0, 11.0],
            [8.0, 9.0, 10.0],
        ]
    )
    drainage = np.zeros((3, 3), dtype=bool)
    drainage[1, 0] = True  # DEM NaN: drenagem inutilizável
    drainage[1, 2] = True  # elevação 11

    hand = hand_raster(dem, drainage)

    expected = np.array(
        [
            [-1.0, 0.0, 1.0],
            [np.nan, -1.0, 0.0],
            [-3.0, -2.0, -1.0],
        ]
    )
    np.testing.assert_allclose(hand, expected, equal_nan=True)


def test_hand_respeita_pixels_nao_quadrados():
    # Drenagem em (0,2)=12 e (1,0)=13. Em pixel quadrado, (1,2)=15 está a 1
    # pixel de (0,2) -> HAND 3. Com coluna de 1 m e linha de 10 m, a mais
    # próxima passa a ser (1,0) -> HAND 2.
    dem = np.array(
        [
            [10.0, 11.0, 12.0],
            [13.0, 14.0, 15.0],
            [16.0, 17.0, 18.0],
        ]
    )
    drainage = np.zeros((3, 3), dtype=bool)
    drainage[0, 2] = True
    drainage[1, 0] = True

    square = hand_raster(dem, drainage)
    metric = hand_raster(dem, drainage, sampling=(10.0, 1.0))

    assert square[1, 2] == pytest.approx(3.0)
    assert metric[1, 2] == pytest.approx(2.0)


def test_hand_rejeita_shape_incompativel_e_eixo_errado():
    with pytest.raises(ValueError, match="shape"):
        hand_raster(np.zeros((3, 3)), np.zeros((3, 2), dtype=bool))
    with pytest.raises(ValueError, match="2-D"):
        hand_raster(np.zeros(3), np.zeros(3, dtype=bool))


def test_hand_mask_usa_o_limiar_declarado_e_exclui_nan():
    mask = hand_mask(_hand_dem(), _hand_drainage(), 1.0)

    expected = np.array(
        [
            [True, False, False],
            [True, True, False],
            [True, True, True],
        ]
    )
    np.testing.assert_array_equal(mask, expected)
    assert mask.dtype == bool

    dem = _hand_dem()
    dem[2, 2] = np.nan
    assert not hand_mask(dem, _hand_drainage(), 1.0)[2, 2]


def test_hand_mask_sem_drenagem_e_vazia_e_limiar_invalido_falha():
    no_drain = np.zeros((3, 3), dtype=bool)
    assert not hand_mask(_hand_dem(), no_drain, 5.0).any()

    for bad in (0.0, -1.0, float("nan")):
        with pytest.raises(ValueError, match="max_hand_m"):
            hand_mask(_hand_dem(), _hand_drainage(), bad)
