"""Testes do cálculo/contrato da convergência da v4 (ticket #17)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.services.convergence import spatial_blocks
from app.services.convergence_v4 import (
    AGRO_INTENSO_THRESHOLD,
    CAR_K_MIN,
    FORBIDDEN_KEYS,
    SCHEMA,
    alert_binary,
    block_car_reference,
    build_artifact,
    build_references,
    hansen_binary,
    land_fractions,
    mapbiomas_binary,
    transition_binary,
    validate_artifact,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _synthetic_reaches(n: int = 12) -> list[dict]:
    bands = ("Urgente", "Alta", "Média", "Baixa")
    reaches = []
    for index in range(n):
        reaches.append(
            {
                "id": f"r{index:02d}",
                "band": bands[index % 4],
                "score": round(0.90 - index * 0.05, 4),
                "centroid": [-52.0 + index * 0.001, -29.5 + index * 0.001],
            }
        )
    return reaches


def _synthetic_inputs(reaches: list[dict]) -> dict:
    counts = {}
    transitions = {}
    hansen = {}
    alerts = {200: {}, 500: {}, 1000: {}, 2000: {}}
    for index, reach in enumerate(reaches):
        rid = reach["id"]
        counts[rid] = {
            "floresta": 10 if index % 3 == 0 else 2,
            "campo": 1,
            "agro": 80,
            "silvicultura": 5,
            "nao_vegetado": 3,
            "agua": 100,
            "nodata": 0,
        }
        transitions[rid] = 0.05 if index % 3 == 0 else 0.0
        hansen[rid] = {
            "loss_2023_24": 0.02 if index % 2 == 0 else 0.0,
            "loss_2024": 0.0,
            "treecover2000_mean": 20.0,
        }
        for radius in alerts:
            alerts[radius][rid] = 1 if index < 2 else 0
    blocks = spatial_blocks(
        reaches, 2000.0, reference_lat=-30.0
    )
    car_blocks = [
        {
            "block_id": block["block_id"],
            "n_properties": 6,
            "coverage_frac": 0.4,
            "car_area_ha": 100.0,
            "block_area_ha": 400.0,
        }
        for block in blocks
    ]
    return {
        "mapbiomas_counts": counts,
        "mapbiomas_transition": transitions,
        "alerts_by_radius": alerts,
        "hansen": hansen,
        "car_blocks": car_blocks,
    }


def _sources() -> list[dict]:
    return [
        {
            "name": "mapbiomas",
            "status": "used",
            "n": 12,
            "limitations": ["anual"],
        },
        {
            "name": "mapbiomas_alerta",
            "status": "used",
            "n": 12,
            "limitations": ["positivo enviesado"],
        },
        {
            "name": "hansen_gfw",
            "status": "used",
            "n": 12,
            "limitations": ["dossel"],
        },
        {
            "name": "sos_mata_atlantica",
            "status": "refused",
            "n": 0,
            "limitations": ["sem autorização"],
        },
        {
            "name": "car_sicar",
            "status": "used_aggregated",
            "n": 12,
            "limitations": ["autodeclarado"],
        },
        {
            "name": "osm_landuse",
            "status": "context_only",
            "n": 12,
            "limitations": ["contexto"],
        },
    ]


# --- funções puras --------------------------------------------------------


def test_land_fractions_exclui_agua_e_nodata():
    fractions = land_fractions(
        {
            "floresta": 30,
            "campo": 10,
            "agro": 50,
            "silvicultura": 10,
            "nao_vegetado": 0,
            "agua": 900,
            "nodata": 100,
        }
    )
    assert fractions["floresta"] == pytest.approx(0.30)
    assert fractions["agro"] == pytest.approx(0.50)
    assert sum(
        fractions[key]
        for key in ("floresta", "campo", "agro", "silvicultura", "nao_vegetado")
    ) == pytest.approx(1.0)
    assert fractions["n_land"] == 100
    assert fractions["n_water"] == 900
    assert fractions["water_share"] == pytest.approx(0.9)


def test_land_fractions_sem_terra_nao_explode():
    fractions = land_fractions({"floresta": 0, "agua": 10, "nodata": 5})
    assert fractions["floresta"] == 0.0
    assert fractions["n_land"] == 0
    assert fractions["water_share"] == pytest.approx(1.0)
    assert fractions["n_total"] == 15


def test_land_fractions_rejeita_grupo_desconhecido():
    with pytest.raises(ValueError, match="desconhecido"):
        land_fractions({"floresta": 1, "cerrado": 2})


def test_binarios_de_limiar():
    assert mapbiomas_binary({"agro": AGRO_INTENSO_THRESHOLD, "silvicultura": 0}) == 1
    assert mapbiomas_binary({"agro": AGRO_INTENSO_THRESHOLD - 0.01}) == 0
    assert transition_binary(0.02) == 1
    assert transition_binary(0.019) == 0
    assert hansen_binary(0.01) == 1
    assert hansen_binary(0.0) == 0
    assert alert_binary(0) == 0
    assert alert_binary(3) == 1


def test_binarios_rejeitam_fracao_invalida():
    with pytest.raises(ValueError):
        transition_binary(-0.1)
    with pytest.raises(ValueError):
        hansen_binary(1.1)
    with pytest.raises(ValueError):
        alert_binary(-1)


def test_car_suprime_bloco_com_poucos_imoveis_e_nao_vaza_imovel():
    blocks = [
        {"block_id": "b0:0", "ix": 0, "iy": 0, "reach_ids": ["r1"]},
        {"block_id": "b0:1", "ix": 0, "iy": 1, "reach_ids": ["r2"]},
    ]
    result = block_car_reference(
        blocks,
        {
            "b0:0": {"n_properties": CAR_K_MIN, "coverage_frac": 0.4},
            "b0:1": {"n_properties": CAR_K_MIN - 1, "coverage_frac": 0.9},
        },
    )
    assert result["by_block"]["b0:0"]["status"] == "ok"
    assert result["by_block"]["b0:1"]["status"] == "suppressed_k_lt_min"
    assert result["suppressed_blocks"] == ["b0:1"]
    assert "cod_imovel" not in json.dumps(result)


def test_build_references_marca_subconjunto_de_car_suprimido():
    reaches = _synthetic_reaches()
    inputs = _synthetic_inputs(reaches)
    inputs["car_blocks"][0]["n_properties"] = CAR_K_MIN - 1
    blocks = spatial_blocks(reaches, 2000.0, reference_lat=-30.0)
    car = block_car_reference(
        blocks, {item["block_id"]: item for item in inputs["car_blocks"]}
    )
    block_of = {
        rid: block["block_id"]
        for block in blocks
        for rid in block["reach_ids"]
    }
    prepared = build_references(
        reaches,
        **{key: inputs[key] for key in (
            "mapbiomas_counts",
            "mapbiomas_transition",
            "alerts_by_radius",
            "hansen",
        )},
        car=car,
        block_of=block_of,
    )
    assert prepared["references"]["car_cobertura_bloco"]["type"] == "continuous"
    assert len(prepared["subsets"]["car_cobertura_bloco"]) < len(reaches)


# --- contrato do artefato -------------------------------------------------


def test_build_artifact_contrato_e_determinismo():
    reaches = _synthetic_reaches()
    inputs = _synthetic_inputs(reaches)
    kwargs = dict(
        **inputs,
        osm_context={},
        sources=_sources(),
        v4_meta={"methods_version": "f2-2026-11", "n_reaches": len(reaches)},
        analysis_date="2026-11-29",
        limitations=["sem campo"],
        draws=20,
        block_size_m=2000.0,
        reference_lat=-30.0,
        block_sizes=(1000.0, 2000.0),
    )
    first = build_artifact(reaches, **kwargs)
    second = build_artifact(reaches, **kwargs)
    assert first["schema"] == SCHEMA
    assert first["score_unchanged"] is True
    assert first["design"]["n_reaches"] == len(reaches)
    assert first["references"]["alertas_mapbiomas"]["n"] == len(reaches)
    assert first["alert_precision_by_band"]["Urgente+Alta"]["n_predicted"] > 0
    assert first["per_block"]
    assert first["block_sensitivity"]
    assert json.dumps(first, ensure_ascii=False) == json.dumps(
        second, ensure_ascii=False
    )
    validate_artifact(first)


def test_validate_artifact_rejeita_chave_de_imovel():
    reaches = _synthetic_reaches()
    artifact = build_artifact(
        reaches,
        **_synthetic_inputs(reaches),
        osm_context={},
        sources=_sources(),
        v4_meta={"methods_version": "x"},
        analysis_date="2026-11-29",
        limitations=["x"],
        draws=10,
        block_size_m=2000.0,
        block_sizes=(2000.0,),
    )
    artifact["per_block"][0]["cod_imovel"] = "RS-000"
    with pytest.raises(ValueError, match="proibida"):
        validate_artifact(artifact)


def test_validate_artifact_rejeita_n_fontes_limites_e_hash(tmp_path):
    path = REPO_ROOT / "v2_validation/convergencia_v4.json"
    if not path.exists():
        pytest.skip("artefato ainda não gerado")
    artifact = json.loads(path.read_text(encoding="utf-8"))
    validate_artifact(artifact)

    bad = copy.deepcopy(artifact)
    bad["v4"]["n_reaches"] = 0
    with pytest.raises(ValueError, match="n_reaches"):
        validate_artifact(bad)

    bad = copy.deepcopy(artifact)
    bad["design"]["n_reaches"] = artifact["v4"]["n_reaches"] + 1
    with pytest.raises(ValueError, match="n_reaches"):
        validate_artifact(bad)

    bad = copy.deepcopy(artifact)
    bad["sources"][0]["status"] = "trusted"
    with pytest.raises(ValueError, match="status"):
        validate_artifact(bad)

    bad = copy.deepcopy(artifact)
    bad["limitations"] = []
    with pytest.raises(ValueError, match="limita"):
        validate_artifact(bad)

    v4dir = tmp_path / "v4"
    v4dir.mkdir()
    (v4dir / "manifest.json").write_text("{}\n")
    with pytest.raises(ValueError, match="hash"):
        validate_artifact(artifact, v4_dir=v4dir)


def test_artefato_versionado_tem_contrato_e_sem_privacidade():
    path = REPO_ROOT / "v2_validation/convergencia_v4.json"
    if not path.exists():
        pytest.skip("artefato ainda não gerado")
    artifact = json.loads(path.read_text(encoding="utf-8"))
    validate_artifact(artifact)
    assert artifact["score_unchanged"] is True
    for source in artifact["sources"]:
        assert source["status"] in {
            "used",
            "used_aggregated",
            "context_only",
            "refused",
            "unavailable",
        }
        assert source["n"] >= 0
        assert source["limitations"]
    for name in artifact["references"]:
        assert artifact["references"][name]["n"] > 0
    def walk(value):
        if isinstance(value, dict):
            for key, child in value.items():
                assert key.lower() not in FORBIDDEN_KEYS
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(artifact)
