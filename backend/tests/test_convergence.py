"""Ticket #16 — harness de convergência (métricas puras + blocos espaciais).

Seam 3 do spec #15: funções puras sobre tabelas sintéticas, com seed e blocos
fixos. Nada aqui lê rede, raster ou artefato da v4; a fixture sintética é a
fonte de verdade e os valores esperados foram calculados à mão (ou por uma
implementação independente, scipy, e fixados como literal).
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services.convergence import (  # noqa: E402
    BAND_ORDER,
    POSITIVE_BANDS,
    alert_precision,
    block_bootstrap,
    confusion_matrix,
    evaluate_convergence,
    iou,
    rank_agreement,
    spatial_blocks,
)

FIXTURE = Path(__file__).parent / "fixtures" / "convergence" / "synthetic_v4.json"

EXPECTED_BLOCKS = {
    "r01": "A",
    "r02": "A",
    "r03": "A",
    "r04": "A",
    "r05": "B",
    "r06": "B",
    "r07": "B",
    "r08": "B",
    "r09": "C",
    "r10": "C",
    "r11": "C",
    "r12": "C",
}


def _fixture():
    return json.loads(FIXTURE.read_text())


def _reaches():
    return _fixture()["reaches"]


def _labels(name):
    return _fixture()["references"][name]["labels"]


def _is_positive(reach):
    return reach["band"] in POSITIVE_BANDS


def _positive_by_id():
    return {r["id"]: _is_positive(r) for r in _reaches()}


def _rows_with_reference(name):
    labels = _labels(name)
    return [dict(r, reference=labels[r["id"]]) for r in _reaches()]


# --- métricas puras -------------------------------------------------------


def test_matriz_de_confusao_binaria_conta_tp_fp_tn_fn():
    cm = confusion_matrix([1, 1, 0, 0, 1], [1, 0, 1, 0, 1])
    assert cm == {"tp": 2, "fp": 1, "tn": 1, "fn": 1, "n": 5}


def test_matriz_de_confusao_rejeita_tamanho_e_rotulo_invalido():
    with pytest.raises(ValueError, match="tamanhos diferentes"):
        confusion_matrix([0, 1], [0])
    with pytest.raises(ValueError, match="0/1"):
        confusion_matrix([0, 2], [0, 1])


def test_iou_e_um_quando_os_dois_conjuntos_sao_vazios():
    assert iou([0, 0, 1], [0, 1, 1]) == pytest.approx(1 / 2)
    assert iou([0, 0], [0, 0]) == 1.0
    assert iou([1, 1], [0, 0]) == 0.0


def test_precisao_de_alerta_usa_apenas_urgente_alta_como_positivo():
    reaches = _reaches()
    result = alert_precision(reaches, _labels("alertas"))

    # Urgente/Alta: r01,r02,r03,r04,r05,r09; alertas em r01,r03,r05,r09.
    assert result == {
        "tp": 4,
        "fp": 2,
        "n_predicted": 6,
        "n_positive": 4,
        "precision": pytest.approx(2 / 3),
    }


def test_precisao_de_alerta_exige_referencia_para_todo_trecho():
    reaches = _reaches()
    labels = dict(_labels("alertas"))
    labels.pop("r12")
    with pytest.raises(ValueError, match="r12"):
        alert_precision(reaches, labels)


def test_precisao_de_alerta_sem_positivo_previsto_e_zero_com_denominador():
    reaches = [
        {"id": "a", "band": "Média"},
        {"id": "b", "band": "Baixa"},
    ]
    result = alert_precision(reaches, {"a": 1, "b": 0})
    assert result["tp"] == 0
    assert result["fp"] == 0
    assert result["n_predicted"] == 0
    assert result["n_positive"] == 1
    assert result["precision"] == 0.0


def test_rank_perfeito_e_inverso():
    perfect = rank_agreement([1, 2, 3, 4], [10, 20, 30, 40], top_k=2)
    assert perfect["n"] == 4
    assert perfect["spearman"] == pytest.approx(1.0)
    assert perfect["kendall_tau"] == pytest.approx(1.0)
    assert perfect["top_k"] == 2
    assert perfect["top_k_overlap"] == 1.0

    inverse = rank_agreement([1, 2, 3, 4], [40, 30, 20, 10], top_k=2)
    assert inverse["spearman"] == pytest.approx(-1.0)
    assert inverse["kendall_tau"] == pytest.approx(-1.0)
    assert inverse["top_k_overlap"] == 0.0


def test_rank_com_empates_e_direcao_usa_ordem_estavel():
    # Empate no topo: o desempate é pela ordem de entrada (índice 2 vence).
    result = rank_agreement([1, 1, 2], [1, 2, 3], top_k=1)
    assert result["top_k_overlap"] == 1.0
    assert -1.0 <= result["spearman"] <= 1.0

    # direction=-1 serve para referência em que maior = melhor (ex.: ganho).
    flipped = rank_agreement([1, 2, 3, 4], [1, 2, 3, 4], direction=-1)
    assert flipped["spearman"] == -1.0
    assert flipped["kendall_tau"] == -1.0


def test_rank_constante_nao_inventa_correlacao():
    result = rank_agreement([0.5, 0.5, 0.5], [1, 2, 3], top_k=1)
    assert result["spearman"] == 0.0
    assert result["kendall_tau"] == 0.0
    # Sem sinal no escore, o top-1 é o empate da ordem de entrada (índice 0),
    # que não coincide com o top-1 da referência (índice 2).
    assert result["top_k_overlap"] == 0.0


# --- blocos espaciais -----------------------------------------------------


def test_blocos_agrupam_trechos_vizinhos_e_sao_deterministicos():
    reaches = _reaches()
    blocks = spatial_blocks(reaches, block_size_m=2000.0)

    assert len(blocks) == 3
    seen = {}
    for block in blocks:
        assert block["n_reaches"] == 4
        for reach_id in block["reach_ids"]:
            seen[reach_id] = block["block_id"]
    assert len(set(seen.values())) == 3
    for group in ("r01", "r02", "r03", "r04"):
        assert seen[group] == seen["r01"]
    for group in ("r05", "r06", "r07", "r08"):
        assert seen[group] == seen["r05"]
    for group in ("r09", "r10", "r11", "r12"):
        assert seen[group] == seen["r09"]
    assert seen["r01"] != seen["r05"] != seen["r09"]
    assert len({seen["r01"], seen["r05"], seen["r09"]}) == 3
    assert spatial_blocks(reaches, block_size_m=2000.0) == blocks


def test_bloco_maior_junta_vizinhos_e_separa_o_resto():
    blocks = spatial_blocks(_reaches(), block_size_m=20000.0)
    assert 1 <= len(blocks) <= 2
    assert sum(b["n_reaches"] for b in blocks) == 12


def test_blocos_usam_geometria_quando_nao_ha_centroide():
    reach = {
        "id": "geom",
        "band": "Alta",
        "geometry": {
            "type": "LineString",
            "coordinates": [[-52.0, -29.5], [-51.999, -29.5]],
        },
    }
    blocks = spatial_blocks([reach], block_size_m=2000.0)
    assert blocks[0]["reach_ids"] == ["geom"]


def test_bloco_sem_centroide_nem_geometria_falha():
    with pytest.raises(ValueError, match="centroide"):
        spatial_blocks([{"id": "x", "band": "Baixa"}], block_size_m=2000.0)


# --- bootstrap por bloco --------------------------------------------------


def test_bootstrap_por_bloco_e_deterministico_e_reporta_o_intervalo():
    rows = _rows_with_reference("mapbiomas")

    def metric(items):
        return iou(
            [item["reference"] for item in items],
            [_is_positive(item) for item in items],
        )

    first = block_bootstrap(
        rows, metric, block_size_m=2000.0, draws=200, seed=42)
    again = block_bootstrap(
        rows, metric, block_size_m=2000.0, draws=200, seed=42)

    assert first == again
    assert first["estimate"] == pytest.approx(0.5)
    assert first["n_blocks"] == 3
    assert first["n_units"] == 12
    assert first["draws"] == 200
    assert first["seed"] == 42
    assert 0.0 <= first["ci"][0] <= first["mean"] <= first["ci"][1] <= 1.0
    # Blocos homogêneos (IoU 0.5 em todos) => qualquer reamostragem dá 0.5.
    assert first["ci"] == [0.5, 0.5]

    # A seed muda o reamostramento quando a métrica varia por bloco.
    def mean_score(items):
        return sum(float(item["score"]) for item in items) / len(items)

    seed_a = block_bootstrap(
        rows, mean_score, block_size_m=2000.0, draws=200, seed=42)
    seed_b = block_bootstrap(
        rows, mean_score, block_size_m=2000.0, draws=200, seed=7)
    assert seed_a["ci"] != seed_b["ci"]


# --- avaliação completa da fixture ---------------------------------------


def test_fixture_sintetica_produz_convergencia_conferivel():
    report = evaluate_convergence(
        _reaches(),
        _fixture()["references"],
        block_size_m=2000.0,
        draws=100,
        seed=42,
        top_k=4,
    )

    assert report["method"] == "spatial_block_bootstrap"
    assert report["n_reaches"] == 12
    assert report["band_counts"] == {
        "Urgente": 2, "Alta": 4, "Média": 3, "Baixa": 3}
    assert report["positive_bands"] == list(POSITIVE_BANDS)
    assert report["block_size_m"] == 2000.0
    assert len(report["blocks"]) == 3
    assert all(b["n_reaches"] == 4 for b in report["blocks"])

    mapbiomas = report["references"]["mapbiomas"]
    assert mapbiomas["confusion_matrix"] == {
        "tp": 4, "fp": 2, "tn": 4, "fn": 2, "n": 12}
    assert mapbiomas["iou"]["estimate"] == pytest.approx(0.5)
    assert mapbiomas["precision"]["estimate"] == pytest.approx(2 / 3)
    assert mapbiomas["precision"]["tp"] == 4
    assert mapbiomas["precision"]["fp"] == 2
    assert mapbiomas["precision"]["n_predicted"] == 6
    assert len(mapbiomas["by_block"]) == 3

    alertas = report["references"]["alertas"]
    assert alertas["confusion_matrix"] == {
        "tp": 4, "fp": 2, "tn": 6, "fn": 0, "n": 12}
    assert alertas["iou"]["estimate"] == pytest.approx(2 / 3)
    assert alertas["precision"]["estimate"] == pytest.approx(2 / 3)

    hansen = report["references"]["hansen"]
    assert hansen["rank"]["spearman"] == pytest.approx(0.2746546979)
    assert hansen["rank"]["kendall_tau"] == pytest.approx(0.2946533333)
    assert hansen["rank"]["top_k_overlap"] == 0.5
    for key in ("spearman", "kendall_tau", "top_k_overlap"):
        assert hansen["bootstrap"][key]["n_blocks"] == 3
        assert 0.0 <= hansen["bootstrap"][key]["ci"][0] <= (
            hansen["bootstrap"][key]["mean"])
        assert hansen["bootstrap"][key]["mean"] <= (
            hansen["bootstrap"][key]["ci"][1])


def test_avaliacao_e_reprodutivel_com_a_mesma_seed():
    args = dict(block_size_m=2000.0, draws=50, seed=42, top_k=4)
    first = evaluate_convergence(
        _reaches(), _fixture()["references"], **args)
    again = evaluate_convergence(
        _reaches(), _fixture()["references"], **args)
    assert first == again


def test_avaliacao_rejeita_banda_desconhecida_e_referencia_ausente():
    reaches = _reaches()
    bad_band = [dict(reaches[0], band="Altíssima")] + reaches[1:]
    with pytest.raises(ValueError, match="banda"):
        evaluate_convergence(
            bad_band,
            {"alertas": _fixture()["references"]["alertas"]},
            draws=10,
        )

    labels = dict(_labels("alertas"))
    labels.pop("r01")
    with pytest.raises(ValueError, match="r01"):
        evaluate_convergence(
            reaches,
            {"alertas": {"type": "binary", "labels": labels}},
            draws=10,
        )

    with pytest.raises(ValueError, match="desconhecido"):
        evaluate_convergence(
            reaches,
            {"x": {"type": "ordinal"}},
            draws=10,
        )


def test_avaliacao_continua_aceita_direcao_invertida():
    base = evaluate_convergence(
        _reaches(),
        {"hansen": _fixture()["references"]["hansen"]},
        block_size_m=2000.0,
        draws=20,
        seed=42,
        top_k=4,
    )
    inverted_values = {
        reach_id: -value
        for reach_id, value in _fixture()["references"]["hansen"]["values"].items()
    }
    inverted = evaluate_convergence(
        _reaches(),
        {
            "hansen": {
                "type": "continuous",
                "values": inverted_values,
                "direction": -1,
            }
        },
        block_size_m=2000.0,
        draws=20,
        seed=42,
        top_k=4,
    )
    assert inverted["references"]["hansen"]["direction"] == -1
    assert inverted["references"]["hansen"]["rank"] == (
        base["references"]["hansen"]["rank"])

    with pytest.raises(ValueError, match="direction"):
        evaluate_convergence(
            _reaches(),
            {
                "hansen": {
                    "type": "continuous",
                    "values": inverted_values,
                    "direction": 0,
                }
            },
            draws=10,
        )


def test_avaliacao_rejeita_top_k_invalido_e_referencia_continua_sem_score():
    with pytest.raises(ValueError, match="top_k"):
        evaluate_convergence(
            _reaches(),
            {"alertas": _fixture()["references"]["alertas"]},
            top_k=0,
            draws=10,
        )

    sem_score = [
        {"id": "a", "band": "Alta", "centroid": [-52.0, -29.5]},
    ]
    with pytest.raises(ValueError, match="score"):
        evaluate_convergence(
            sem_score,
            {"hansen": {"type": "continuous", "values": {"a": 0.1}}},
            draws=10,
        )


def test_blocos_e_bandas_sao_ordenados_e_nao_dependem_do_input():
    reaches = list(reversed(_reaches()))
    report = evaluate_convergence(
        reaches,
        _fixture()["references"],
        block_size_m=2000.0,
        draws=20,
        seed=42,
        top_k=4,
    )
    # A ordem é (iy, ix): sul -> norte, oeste -> leste.
    assert [(b["iy"], b["ix"]) for b in report["blocks"]] == sorted(
        (b["iy"], b["ix"]) for b in report["blocks"])
    assert list(report["band_counts"]) == list(BAND_ORDER)


# --- CLI ------------------------------------------------------------------


def test_cli_grava_relatorio_json_reprodutivel(tmp_path):
    out_a = tmp_path / "a.json"
    out_b = tmp_path / "b.json"
    cmd = [
        sys.executable,
        str(BACKEND / "jobs" / "convergence_harness.py"),
        "--fixture", str(FIXTURE),
        "--out", str(out_a),
        "--draws", "50",
    ]
    first = subprocess.run(cmd, capture_output=True, text=True)
    assert first.returncode == 0, first.stderr
    cmd[cmd.index(str(out_a))] = str(out_b)
    second = subprocess.run(cmd, capture_output=True, text=True)
    assert second.returncode == 0, second.stderr

    report = json.loads(out_a.read_text())
    assert report["n_reaches"] == 12
    assert report["references"]["alertas"]["precision"]["estimate"] == (
        pytest.approx(2 / 3))
    assert out_a.read_bytes() == out_b.read_bytes()
