"""Ticket #24 — contrato do build v5-portfolio e gate V17.

Roda o job sintético (sem rede/geo) e confere o que o portal lê:
``access_v5``/``cost_v5``/``portfolio_v5`` por trecho, custo transparente,
portfólio top-20 sob orçamento, comparação com o top-20 individual, cobertura,
ablação v5-conectividade×v5-portfolio e V17. Também corrompe artefatos para
garantir que o gate pega regressão e que v4/previews continuam intocadas.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

N_REACHES = 24
WINDOWS = ("baseline", "pre", "pos", "regen_2025", "regen")
V4_WEIGHTS = {"severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
              "risk": 0.15, "cost": 0.05}


def _run_build(out: Path, n: int = N_REACHES) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "build_v5_portfolio.py"),
         "--synthetic", str(n), "--seed", "7", "--out", str(out)],
        capture_output=True, text=True,
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


def _validate(vdir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v5-portfolio",
         "--data-root", str(vdir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


@pytest.fixture(scope="module")
def v5_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v5portfolio") / "taquari" / "v5-portfolio"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def _copy(v5_dir: Path, tmp_path: Path) -> Path:
    dst = tmp_path / "taquari" / "v5-portfolio"
    shutil.copytree(v5_dir, dst)
    return dst


def test_publica_os_oito_artefatos(v5_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "portfolio.json", "portfolio_ablation.json", "field.json"):
        assert (v5_dir / name).is_file(), name
    fc = _load(v5_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v5_dir, "summary.json")
    assert summary["version"] == "v5-portfolio"
    assert summary["n_reaches"] == N_REACHES
    assert summary["synthetic"] is True
    assert sum(summary["bands"].values()) == N_REACHES
    assert summary["portfolio"]["n_selected"] <= 20
    assert summary["portfolio"]["n_selected"] > 0
    assert summary["portfolio"]["individual_top20"]["n"] == 20
    assert summary["ablation"]["n_pairs"] == N_REACHES


def test_manifest_e_methods_declaram_portfolio(v5_dir):
    manifest = _load(v5_dir, "manifest.json")
    methods = _load(v5_dir, "methods.json")
    assert manifest["version"] == "v5-portfolio"
    assert manifest["preview"] is True
    assert manifest["methods_version"] == "v5-portfolio-2026-11"
    assert manifest["source_version"] == "v5-conectividade"
    port = manifest["portfolio"]
    assert port["method"] == "osm_dem_access_cost_portfolio"
    assert port["cost"]["method"] == "relative_effort_units"
    assert port["cost"]["real_table"] is False
    assert port["cost"]["currency"] is None
    assert port["cost"]["reference_units"] > 0
    assert port["portfolio"]["top_n"] == 20
    assert port["portfolio"]["max_items"] == 20
    assert port["score"]["formula"] == "v4_weights_cost_replaced"
    assert port["score"]["weights"] == V4_WEIGHTS
    assert port["score"]["cost_weight"] == 0.05
    assert port["sources"]["osm"]["license"] == "ODbL 1.0"
    assert {"track", "unclassified", "service"} <= set(
        port["sources"]["osm"]["classes"])
    assert port["sources"]["dem"]["resolution_m"] > 0
    assert "portfolio" in methods
    assert methods["portfolio"]["method"] == port["method"]
    assert "portfólio" in methods["text"].lower()
    # A ablação de conectividade herdada fica declarada à parte.
    assert manifest["ablation"]["method"] == (
        "paired_v5_sinal_v5_connectivity")


def test_features_publicam_acesso_custo_e_portfolio(v5_dir):
    fc = _load(v5_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        access = p["access_v5"]
        cost = p["cost_v5"]
        pv = p["portfolio_v5"]
        assert access["method"] == "osm_nearest_access_dem_slope"
        assert access["status"] in ("ok", "beyond_search_radius")
        assert access["max_search_m"] > 0
        assert access["source"]["osm"]
        assert cost["method"] == "relative_effort_units"
        assert cost["currency"] is None
        assert cost["real_table"] is False
        assert cost["reference_units"] > 0
        assert 0 <= cost["component"] <= 1
        assert p["components"]["cost"] == cost["component"]
        assert p["cost_component"] == cost["component"]
        assert pv["method"] == "greedy_connectivity_area_per_budget"
        assert pv["selected"] == p["portfolio_selected"]
        assert pv["cost_units"] == cost["cost_units"]
        assert pv["benefit_ha"] >= pv["connectivity_benefit_ha"]
        if pv["selected"]:
            assert 0 <= pv["value_share"] <= 1
        else:
            assert pv["value_share"] is None
        calc = round(sum(
            V4_WEIGHTS[k] * float((p["components"] or {}).get(k, 0.0))
            for k in V4_WEIGHTS), 4)
        assert abs(calc - float(p["score"])) <= 1e-4
        # A conectividade da v5-conectividade é preservada.
        conn = p["connectivity_v5"]
        assert p["components"]["connectivity"] == conn["component"]
        for w in WINDOWS:
            assert f"stats_{w}" in p
        assert "signal_v5" in p


def test_portfolio_json_compara_top20_e_reconcilia(v5_dir):
    port = _load(v5_dir, "portfolio.json")
    fc = _load(v5_dir, "reaches.geojson")
    ids = {f["properties"]["id"] for f in fc["features"]}
    selected = port["selected"]
    assert port["method"] == "osm_dem_access_cost_portfolio"
    assert port["portfolio_method"] == "greedy_connectivity_area_per_budget"
    assert port["budget"]["max_items"] == 20
    assert port["budget"]["units"] > 0
    assert len(selected) == port["portfolio"]["n"] <= 20
    assert len({s["id"] for s in selected}) == len(selected)
    assert {s["id"] for s in selected} <= ids
    assert sum(s["cost_units"] for s in selected) <= (
        port["budget"]["units"] + 1e-6)
    assert port["portfolio"]["value"] >= (
        port["individual_top20"]["value"] - 1e-6)
    assert port["gain"]["value_abs"] == pytest.approx(
        port["portfolio"]["value"] - port["individual_top20"]["value"])
    assert port["gain"]["top20_overlap"] == len(
        {s["id"] for s in selected}
        & set(port["individual_top20"]["ids"]))
    assert len(port["selected"]) > 0
    assert port["cost"]["real_table"] is False
    assert port["sources"]["dem"]["status"] == "synthetic"


def test_coverage_do_portfolio_reconcilia(v5_dir):
    cov = _load(v5_dir, "coverage.json")["portfolio"]
    s = cov["summary"]
    assert s["n_reaches"] == N_REACHES
    assert s["n_with_access"] + s["n_without_access"] == N_REACHES
    assert s["n_with_slope"] + s["n_without_slope"] == N_REACHES
    assert s["n_selected"] <= 20
    assert s["selected_cost_units"] <= s["budget_units"] + 1e-6
    assert 0 <= s["frac_with_access"] <= 1
    assert 0 <= s["frac_with_slope"] <= 1
    assert cov["sources"]["osm"]["license"] == "ODbL 1.0"
    assert cov["sources"]["dem"]["resolution_m"] > 0


def test_gate_v17_passa_no_sintetico(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "validation.json")
    assert report["n_fail"] == 0
    assert "V17" in report["gates"]
    assert "V16" in report["gates"]
    v17 = [c for c in report["checks"] if c["gate"] == "V17"]
    assert any("custo transparente sem tabela real" in c["detail"]
               for c in v17)
    assert any("pesos v4 preservados" in c["detail"] for c in v17)
    assert any("ganho do portfólio" in c["detail"] for c in v17)
    assert any("access_v5/cost_v5/portfolio_v5 coerentes" in c["detail"]
               for c in v17)
    assert any("ablação troca só o componente cost" in c["detail"]
               for c in v17)
    # O V16 continua validando a conectividade herdada.
    v16 = [c for c in report["checks"] if c["gate"] == "V16"]
    assert any("connectivity_v5 coerente" in c["detail"] for c in v16)


def test_v17_rejeita_componente_de_custo_desconectado(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["components"]["cost"] = 0.01
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_cost.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v17_rejeita_orcamento_estourado(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    doc = _load(bad, "portfolio.json")
    doc["budget"]["units"] = 0.01
    (bad / "portfolio.json").write_text(json.dumps(doc))
    report = _validate(bad, tmp_path / "bad_budget.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v17_rejeita_acesso_negativo(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["access_v5"]["distance_m"] = -1.0
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_access.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v17_rejeita_ganho_incoerente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    doc = _load(bad, "portfolio.json")
    doc["gain"]["value_abs"] += 1.0
    (bad / "portfolio.json").write_text(json.dumps(doc))
    report = _validate(bad, tmp_path / "bad_gain.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v17_rejeita_ablacao_com_outro_componente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    doc = _load(bad, "portfolio_ablation.json")
    doc["components_delta"]["connectivity"] = 0.1
    (bad / "portfolio_ablation.json").write_text(json.dumps(doc))
    report = _validate(bad, tmp_path / "bad_abl.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v17_rejeita_portfolio_ausente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    (bad / "portfolio.json").unlink()
    report = _validate(bad, tmp_path / "bad_missing.json")
    assert any(c["gate"] == "V17" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v4_e_previews_continuam_intocadas():
    base = REPO_ROOT / "backend" / "data" / "basins" / "taquari"
    v4 = base / "v4"
    geo_dir = base / "v5-geometria"
    sig_dir = base / "v5-sinal"
    conn_dir = base / "v5-conectividade"
    if not v4.is_dir() or not conn_dir.is_dir():
        pytest.skip("artefatos reais não publicados neste checkout")
    assert _load(v4, "manifest.json").get("preview") is None
    assert _load(v4, "summary.json")["n_reaches"] == 144
    assert _load(geo_dir, "manifest.json")["preview"] is True
    assert _load(sig_dir, "manifest.json")["preview"] is True
    assert _load(conn_dir, "manifest.json")["preview"] is True


def test_api_latest_ignora_as_quatro_previews(tmp_path):
    from app.api.v2 import api as api_v2

    bdir = tmp_path / "taquari"
    built = {
        "v5-geometria": "2026-11-20T00:00:00+00:00",
        "v5-sinal": "2026-11-22T00:00:00+00:00",
        "v5-conectividade": "2026-11-23T00:00:00+00:00",
        "v5-portfolio": "2026-11-24T00:00:00+00:00",
    }
    for version, preview in (("v4", False), ("v5-geometria", True),
                             ("v5-sinal", True), ("v5-conectividade", True),
                             ("v5-portfolio", True)):
        vdir = bdir / version
        vdir.mkdir(parents=True)
        (vdir / "manifest.json").write_text(json.dumps({
            "basin": "taquari", "version": version, "preview": preview,
            "built_at": built.get(version),
        }))
    assert api_v2._preview_versions(bdir) == [
        "v5-conectividade", "v5-geometria", "v5-portfolio", "v5-sinal"]
    assert api_v2._preview_version(bdir) == "v5-portfolio"
    assert api_v2._latest_version(bdir) == "v4"


def test_artefato_v5_portfolio_real_publicado():
    vdir = (REPO_ROOT / "backend" / "data" / "basins" / "taquari"
            / "v5-portfolio")
    if not vdir.is_dir():
        pytest.skip("build real da v5-portfolio não publicado")
    manifest = _load(vdir, "manifest.json")
    assert manifest["version"] == "v5-portfolio"
    assert manifest["preview"] is True
    assert manifest["synthetic"] is False
    assert manifest["source_version"] == "v5-conectividade"
    assert manifest["portfolio"]["cost"]["real_table"] is False
    assert manifest["portfolio"]["cost"]["reference_units"] > 0
    portfolio = _load(vdir, "portfolio.json")
    assert portfolio["method"] == "osm_dem_access_cost_portfolio"
    assert 0 < len(portfolio["selected"]) <= 20
    assert portfolio["budget"]["units"] > 0
    assert portfolio["portfolio"]["cost_units"] <= (
        portfolio["budget"]["units"] + 1e-6)
    validation = _load(vdir, "validation.json")
    assert "V17" in validation["gates"]
    assert validation["n_fail"] == 0
    assert not [c for c in validation["checks"]
                if c["gate"] == "V17" and c["status"] == "FAIL"]
