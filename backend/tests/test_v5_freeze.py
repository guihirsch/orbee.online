"""Ticket #25 — incerteza e congelamento da v5.

Testa o contrato público da camada pura: Monte Carlo semeado sobre pesos,
insumos e geometria, intervalos por trecho, rank stability do top-20,
cenários de buffer/HAND e hashes do congelamento. Sem rede e sem I/O.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.services.sensitivity import sensitivity_report  # noqa: E402
from app.services.v5_freeze import (  # noqa: E402
    DRAWS,
    GEOMETRY_DESCRIPTIONS,
    GEOMETRY_SCENARIOS,
    METHOD,
    SEED,
    STABILITY_THRESHOLD,
    TOP_N,
    annotate_uncertainty,
    assert_uncertainty_consistent,
    build_uncertainty,
    freeze_metadata,
    scenario_adjustments,
    verify_freeze_hashes,
)


def _reach(i, *, severity=None, area=10.0, buffer_m=200.0, width_m=None,
           ci_width=0.02, cost_units=None):
    severity = 0.10 + (i % 7) * 0.06 if severity is None else severity
    connectivity = 0.15 + (i % 5) * 0.14
    score = round(
        0.35 * severity + 0.25 * (0.2 + (i % 4) * 0.15)
        + 0.20 * connectivity + 0.15 * (0.1 + (i % 3) * 0.1)
        + 0.05 * (0.4 + (i % 5) * 0.1), 4)
    half = ci_width / 2.0
    units = (5.0 + (i % 6) * 2.0) if cost_units is None else cost_units
    return {
        "id": f"reach_{i:03d}",
        "river": f"rio_{i % 3}",
        "order": i,
        "score": score,
        "band": "Média",
        "confidence": "high",
        "area_ha": area,
        "buffer_m": buffer_m,
        "width_m": width_m,
        "score_ci": [round(max(0.0, score - half), 4),
                     round(min(1.0, score + half), 4)],
        "components": {
            "severity": severity,
            "no_regen": 0.2 + (i % 4) * 0.15,
            "connectivity": connectivity,
            "risk": 0.1 + (i % 3) * 0.1,
            "cost": 0.4 + (i % 5) * 0.1,
        },
        "geometry_v5": {
            "buffer_m": buffer_m,
            "width_m": width_m,
            "buffer_method": "fallback" if width_m is None else "variable_width",
        },
        "cost_v5": {
            "cost_units": units,
            "reference_units": 12.0,
            "component": round(max(0.0, min(1.0, 1.0 - units / 12.0)), 4),
        },
    }


def _reaches(n=30):
    widths = [None, 20.0, 120.0, 60.0, None]
    buffers = [200.0, 60.0, 400.0, 160.0, 200.0]
    return [
        _reach(i, buffer_m=buffers[i % len(buffers)],
               width_m=widths[i % len(widths)],
               ci_width=(0.02, 0.12, 0.04)[i % 3])
        for i in range(n)
    ]


def _manifest():
    return {
        "geometry": {
            "fallback_m": 200.0,
            "hand": {
                "threshold_m": 5.0,
                "sensitivity_thresholds_m": [2.0, 5.0, 10.0],
                "sensitivity": {
                    "by_threshold": {
                        "2m": 0.25327846704645246,
                        "5m": 0.3105322201385114,
                        "10m": 0.3818486089353667,
                    }
                },
            },
        }
    }


def test_incerteza_e_deterministica_por_seed():
    reaches = _reaches(24)
    a = build_uncertainty(reaches, _manifest(), draws=120, seed=7)
    b = build_uncertainty(reaches, _manifest(), draws=120, seed=7)
    c = build_uncertainty(reaches, _manifest(), draws=120, seed=8)
    assert a == b
    assert a["combined"]["top20_overlap_mean"] != (
        c["combined"]["top20_overlap_mean"])
    assert a["method"] == METHOD
    assert a["seed"] == 7 and a["draws"] == 120


def test_cenarios_cobrem_pesos_insumos_e_geometria():
    import json as _json
    report = build_uncertainty(
        _reaches(24), _manifest(), draws=120, seed=7)
    assert set(report["scenarios"]) == {
        "weights", "inputs", "geometry", "combined"}
    for name in report["scenarios"]:
        s = report["scenarios"][name]
        assert s["n_reaches"] == 24
        assert 0 <= s["top20_overlap_mean"] <= 1
        assert -1 <= s["kendall_tau_mean"] <= 1
        assert s["top20_robust"] in ("robust", "moderate", "fragile")
    geo = report["geometry"]
    assert [g["name"] for g in geo["scenarios"]] == list(GEOMETRY_SCENARIOS)
    assert geo["buffer_fallback_m"] == 200.0
    assert geo["severity_elasticity"] == 0.5
    assert report["input_model"]["ci_level"] == 0.90
    assert report["input_model"]["components"] == [
        "severity", "no_regen", "connectivity", "risk"]
    assert report["intervals"]["score"] == "p5_p95"
    _json.dumps(report, allow_nan=False)


def test_rank_stability_reconcilia_top20():
    reaches = _reaches(30)
    report = build_uncertainty(
        reaches, _manifest(), draws=200, seed=7, top_n=TOP_N)
    combined = report["combined"]
    assert combined["n_reaches"] == 30
    assert len(combined["reaches"]) == 30
    unstable = [e for e in combined["reaches"] if e["rank_unstable"]]
    assert combined["n_rank_unstable"] == len(unstable) == len(
        combined["rank_unstable"])
    for entry in unstable:
        assert entry["baseline_rank"] <= min(TOP_N, 30)
        assert entry["rank_stability"] < STABILITY_THRESHOLD
    for entry in combined["reaches"]:
        assert 0 <= entry["rank_stability"] <= 1
        assert entry["top20_probability"] == entry["rank_stability"]
        lo, hi = entry["rank_interval"]
        assert 1 <= lo <= hi <= 30
        slo, smid, shi = entry["score_interval"][0], entry["score_p50"], entry["score_interval"][1]
        assert 0 <= slo <= smid <= shi <= 1
        assert set(entry["scenarios"]) == {"weights", "inputs", "geometry"}
    # O cenário de pesos reproduz o relatório de sensibilidade existente.
    sens = sensitivity_report(reaches, draws=200, seed=7, top_n=TOP_N)
    assert report["scenarios"]["weights"]["top20_overlap_mean"] == (
        sens["top20_overlap_mean"])
    assert report["scenarios"]["weights"]["kendall_tau_mean"] == (
        sens["kendall_tau_mean"])


def test_anota_uncertainty_sem_mudar_o_escore_publicado():
    reaches = _reaches(24)
    original = copy.deepcopy(reaches)
    report = build_uncertainty(
        reaches, _manifest(), draws=120, seed=7)
    annotate_uncertainty(reaches, report)
    for before, after in zip(original, reaches):
        assert after["score"] == before["score"]
        assert after["band"] == before["band"]
        assert after["components"] == before["components"]
        assert after["score_ci"] == before["score_ci"]
        unc = after["uncertainty_v5"]
        assert unc["method"] == METHOD
        assert unc["draws"] == 120 and unc["seed"] == 7
        assert unc["score_interval"] == next(
            e["score_interval"] for e in report["combined"]["reaches"]
            if e["id"] == after["id"])
        assert unc["rank_stability"] == next(
            e["rank_stability"] for e in report["combined"]["reaches"]
            if e["id"] == after["id"])
        assert unc["rank_unstable"] == next(
            e["rank_unstable"] for e in report["combined"]["reaches"]
            if e["id"] == after["id"])
        assert isinstance(unc["rank_interval"], list)
        assert set(unc["scenarios"]) == {"weights", "inputs", "geometry"}
        assert "não é acurácia" in unc["note"]


def test_cenario_buffer_200_e_fallback_de_metodo_nao_faixa_legal():
    description = GEOMETRY_DESCRIPTIONS["buffer_200"].lower()
    assert "código florestal" not in description
    assert "fallback" in description
    assert "método" in description or "metodo" in description
    report = build_uncertainty(
        _reaches(24), _manifest(), draws=120, seed=7)
    scenarios = {s["name"]: s["description"].lower()
                 for s in report["geometry"]["scenarios"]}
    assert "código florestal" not in scenarios["buffer_200"]
    assert "fallback de método" in scenarios["buffer_200"] or (
        "fallback de metodo" in scenarios["buffer_200"])
    assert "não faixa legal" in scenarios["buffer_200"] or (
        "nao faixa legal" in scenarios["buffer_200"])


def test_geometria_buffer_e_hand_alteram_area_e_custo():
    reaches = _reaches(6)
    factors = scenario_adjustments(reaches, _manifest())
    assert set(factors) == set(GEOMETRY_SCENARIOS)
    wide = next(i for i, r in enumerate(reaches)
                if r["buffer_m"] > 200 and r["width_m"] is not None)
    narrow = next(i for i, r in enumerate(reaches)
                  if 0 < r["buffer_m"] < 200 and r["width_m"] is not None)
    fallback = factors["buffer_200"]
    assert fallback[wide]["area_factor"] < 1.0
    assert fallback[narrow]["area_factor"] > 1.0
    assert factors["hand_2m"][0]["area_factor"] < 1.0
    assert factors["hand_10m"][0]["area_factor"] > 1.0
    assert factors["geometry_base"][0]["area_factor"] == 1.0
    # Severidade e custo andam na mesma direção, com elasticidade declarada.
    for scenario in factors.values():
        for row in scenario:
            assert row["severity_factor"] == pytest.approx(
                max(0.5, min(1.5, 1 + (row["area_factor"] - 1) * 0.5)))
            assert 0 <= row["cost_component"] <= 1


def test_freeze_hashes_e_metadados(tmp_path):
    (tmp_path / "summary.json").write_text('{"n": 1}\n')
    (tmp_path / "manifest.json").write_text('{"frozen": true}\n')
    hashes = {
        name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
        for name in ("summary.json", "manifest.json")
    }
    doc = freeze_metadata(
        basin="taquari", version="v5", source_version="v5-portfolio",
        methods_version="v5-2026-11", seed=SEED, draws=DRAWS,
        weights={"severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
                 "risk": 0.15, "cost": 0.05},
        band_cutoffs={"Urgente": 0.6, "Alta": 0.4, "Média": 0.2,
                      "Baixa": 0.0},
        artifact_hashes=hashes, frozen_at="2026-11-30T00:00:00+00:00",
        synthetic=True,
    )
    assert doc["frozen"] is True and doc["candidate"] is True
    assert doc["latest"] == "v4"
    assert doc["version"] == "v5"
    assert doc["artifacts"] == hashes
    assert set(doc["rules"])
    assert "v6" in doc["change_policy"]
    assert verify_freeze_hashes(tmp_path, doc) == []
    (tmp_path / "summary.json").write_text('{"n": 2}\n')
    assert verify_freeze_hashes(tmp_path, doc) == ["summary.json"]


def test_assert_uncertainty_consistent_rejeita_relatorio_invalido():
    report = build_uncertainty(
        _reaches(24), _manifest(), draws=120, seed=7)
    assert_uncertainty_consistent(report, _reaches(24))
    bad = copy.deepcopy(report)
    bad["combined"]["reaches"][0]["rank_stability"] = 1.5
    with pytest.raises(ValueError):
        assert_uncertainty_consistent(bad, _reaches(24))
    bad = copy.deepcopy(report)
    bad["combined"]["reaches"].pop()
    with pytest.raises(ValueError):
        assert_uncertainty_consistent(bad, _reaches(24))
    bad = copy.deepcopy(report)
    bad["combined"]["reaches"][0]["id"] = "reach_fora"
    with pytest.raises(ValueError):
        assert_uncertainty_consistent(bad, _reaches(24))
