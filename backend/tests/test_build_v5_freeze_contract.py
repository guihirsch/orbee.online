"""Ticket #25 — contrato do build v5 final e gate V18.

Roda o job sintético (sem rede/geo), confere os artefatos publicados,
``uncertainty_v5`` por trecho, o relatório de incerteza, os hashes do
congelamento, a invariância do escore em relação à v5-portfolio e o V18.
Também corrompe artefatos para garantir que o gate pega regressão e que a
v4/previews continuam intocadas.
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

from app.services.v5_freeze import (  # noqa: E402
    freeze_artifact_names,
    sha256_file,
    verify_freeze_hashes,
)

N_REACHES = 24
WINDOWS = ("baseline", "pre", "pos", "regen_2025", "regen")
WEIGHTS = {"severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
           "risk": 0.15, "cost": 0.05}


def _run_build(out: Path, n: int = N_REACHES) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "build_v5_freeze.py"),
         "--synthetic", str(n), "--seed", "7", "--draws", "200",
         "--out", str(out), "--quiet"],
        capture_output=True, text=True,
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


def _validate(vdir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v5",
         "--data-root", str(vdir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def _copy(v5_dir: Path, tmp_path: Path, with_source=True) -> Path:
    basin = tmp_path / "taquari"
    dst = basin / "v5"
    shutil.copytree(v5_dir, dst)
    if with_source:
        shutil.copytree(v5_dir.parent / "v5-portfolio",
                        basin / "v5-portfolio")
    return dst


def _rewrite_hash(vdir: Path, name: str) -> None:
    doc = _load(vdir, "freeze.json")
    doc["artifacts"][name] = sha256_file(vdir / name)
    (vdir / "freeze.json").write_text(json.dumps(doc))


@pytest.fixture(scope="module")
def v5_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v5final") / "taquari" / "v5"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def test_publica_os_doze_artefatos(v5_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "portfolio_ablation.json", "portfolio.json", "field.json",
                 "uncertainty.json", "freeze.json", "validation.json"):
        assert (v5_dir / name).is_file(), name
    fc = _load(v5_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v5_dir, "summary.json")
    assert summary["version"] == "v5"
    assert summary["source_version"] == "v5-portfolio"
    assert summary["frozen"] is True and summary["candidate"] is True
    assert summary["latest"] == "v4"
    assert sum(summary["bands"].values()) == N_REACHES
    # A fonte sintética também fica no data-root, para o V18 recomputar.
    assert (v5_dir.parent / "v5-portfolio" / "reaches.geojson").is_file()


def test_manifest_methods_e_freeze_declaram_congelamento(v5_dir):
    manifest = _load(v5_dir, "manifest.json")
    methods = _load(v5_dir, "methods.json")
    freeze = _load(v5_dir, "freeze.json")
    assert manifest["version"] == "v5"
    assert manifest["preview"] is False
    assert manifest["frozen"] is True and manifest["candidate"] is True
    assert manifest["status"] == "frozen_candidate"
    assert manifest["latest"] == "v4"
    assert manifest["source_version"] == "v5-portfolio"
    assert manifest["methods_version"] == "v5-2026-11"
    unc = manifest["uncertainty"]
    assert unc["method"] == "scenario_monte_carlo"
    assert unc["draws"] == 200 and unc["seed"] == 7
    assert set(unc["scenarios"]) == {
        "weights", "inputs", "geometry", "combined"}
    assert unc["combined"]["top20_robust"] in (
        "robust", "moderate", "fragile")
    assert methods["weights"] == WEIGHTS
    assert methods["uncertainty"]["draws"] == 200
    assert "congelada" in methods["text"].lower()
    assert freeze["frozen"] is True and freeze["candidate"] is True
    assert freeze["latest"] == "v4"
    assert freeze["weights"] == WEIGHTS
    assert set(freeze["artifacts"]) == set(freeze_artifact_names())
    assert freeze["source_artifacts"]
    assert freeze["rules"] and "v6" in freeze["change_policy"]
    assert verify_freeze_hashes(v5_dir, freeze) == []


def test_features_publicam_uncertainty_sem_mudar_escore(v5_dir):
    fc = _load(v5_dir, "reaches.geojson")
    source = _load(v5_dir.parent / "v5-portfolio", "reaches.geojson")
    src_by = {f["properties"]["id"]: f["properties"]
              for f in source["features"]}
    unc = _load(v5_dir, "uncertainty.json")
    entries = {e["id"]: e for e in unc["combined"]["reaches"]}
    for f in fc["features"]:
        p = f["properties"]
        ref = src_by[p["id"]]
        assert p["score"] == ref["score"]
        assert p["band"] == ref["band"]
        assert p["components"] == ref["components"]
        assert p["score_ci"] == ref["score_ci"]
        assert p["portfolio_selected"] == ref["portfolio_selected"]
        u = p["uncertainty_v5"]
        assert u["method"] == "scenario_monte_carlo"
        assert u["draws"] == 200 and u["seed"] == 7
        e = entries[p["id"]]
        assert u["score_interval"] == e["score_interval"]
        assert u["rank_interval"] == e["rank_interval"]
        assert u["rank_stability"] == e["rank_stability"]
        assert u["rank_unstable"] == e["rank_unstable"]
        assert u["top20_probability"] == e["top20_probability"]
        assert set(u["scenarios"]) == {"weights", "inputs", "geometry"}
        lo, hi = u["score_interval"]
        assert 0 <= lo <= p["score"] <= hi <= 1
        rlo, rhi = u["rank_interval"]
        assert 1 <= rlo <= rhi <= N_REACHES
        for w in WINDOWS:
            assert f"stats_{w}" in p
        assert "signal_v5" in p
        assert "geometry_v5" in p
        assert "connectivity_v5" in p
        assert "cost_v5" in p


def test_uncertainty_json_reconcilia_cenarios_e_rank(v5_dir):
    unc = _load(v5_dir, "uncertainty.json")
    assert unc["method"] == "scenario_monte_carlo"
    assert unc["version"] == "v5"
    assert unc["source_version"] == "v5-portfolio"
    assert unc["draws"] == 200 and unc["seed"] == 7
    assert unc["input_model"]["components"] == [
        "severity", "no_regen", "connectivity", "risk"]
    assert [g["name"] for g in unc["geometry"]["scenarios"]] == [
        "geometry_base", "buffer_200", "hand_2m", "hand_10m"]
    for name in ("weights", "inputs", "geometry", "combined"):
        s = unc["scenarios"][name]
        assert s["n_reaches"] == N_REACHES
        assert 0 <= s["top20_overlap_mean"] <= 1
        assert -1 <= s["kendall_tau_mean"] <= 1
        assert s["n_rank_unstable"] == len(s["rank_unstable"])
        assert s["n_rank_unstable"] == sum(
            1 for e in s["reaches"] if e["rank_unstable"])
    combined = unc["combined"]
    assert combined["effective_top_n"] == min(20, N_REACHES)
    assert combined["n_rank_unstable"] == len(combined["rank_unstable"])
    for e in combined["reaches"]:
        assert 0 <= e["rank_stability"] <= 1
        assert e["top20_probability"] == e["rank_stability"]
        assert set(e["scenarios"]) == {"weights", "inputs", "geometry"}
        assert "não é acurácia" in unc["limitations"][0] or unc["limitations"]


def test_gate_v13_le_convergencia_da_v4(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "v13_validation.json")
    assert "V13" in report["gates"]
    v13 = [c for c in report["checks"] if c["gate"] == "V13"]
    assert v13, report["gates"]
    assert not [c for c in v13 if c["status"] == "FAIL"], v13
    assert any("convergencia_v4.json" in c["detail"] for c in v13), v13
    assert any("schema convergencia_v4/v1" in c["detail"] for c in v13), v13
    assert any("fontes e limitações" in c["detail"] for c in v13), v13


def test_gate_v18_passa_no_sintetico(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "validation.json")
    assert report["n_fail"] == 0
    assert "V18" in report["gates"]
    v18 = [c for c in report["checks"] if c["gate"] == "V18"]
    assert any("v5 congelada como candidata" in c["detail"] for c in v18)
    assert any("hashes SHA-256" in c["detail"] for c in v18)
    assert any("idênticos à v5-portfolio" in c["detail"] for c in v18)
    assert any("intervalo p5–p95 contém o escore" in c["detail"]
               for c in v18)
    assert any("v6 ou nada" in c["detail"] for c in v18)
    assert not [c for c in v18 if c["status"] == "FAIL"]


def test_v18_rejeita_hash_divergente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path, with_source=False)
    doc = _load(bad, "freeze.json")
    doc["artifacts"]["coverage.json"] = "0" * 64
    (bad / "freeze.json").write_text(json.dumps(doc))
    report = _validate(bad, tmp_path / "bad_hash.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v18_rejeita_escore_alterado(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["score"] += 0.01
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    _rewrite_hash(bad, "reaches.geojson")
    report = _validate(bad, tmp_path / "bad_score.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])
    assert any(c["gate"] == "V18" and "v5 alterou" in c["detail"]
               for c in report["checks"])


def test_v18_rejeita_peso_alterado(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    methods = _load(bad, "methods.json")
    methods["weights"]["severity"] = 0.36
    (bad / "methods.json").write_text(json.dumps(methods))
    freeze = _load(bad, "freeze.json")
    freeze["weights"]["severity"] = 0.36
    (bad / "freeze.json").write_text(json.dumps(freeze))
    _rewrite_hash(bad, "methods.json")
    report = _validate(bad, tmp_path / "bad_weight.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])
    assert any(c["gate"] == "V18" and "ajustados" in c["detail"]
               for c in report["checks"])


def test_v18_rejeita_uncertainty_ausente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    (bad / "uncertainty.json").unlink()
    report = _validate(bad, tmp_path / "bad_missing_unc.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v18_rejeita_rank_instavel_fora_do_top20(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    unc = _load(bad, "uncertainty.json")
    outside = next(e for e in unc["combined"]["reaches"]
                   if e["baseline_rank"] > unc["combined"]["effective_top_n"])
    outside["rank_unstable"] = True
    outside["rank_stability"] = 0.1
    outside["top20_probability"] = 0.1
    (bad / "uncertainty.json").write_text(json.dumps(unc))
    _rewrite_hash(bad, "uncertainty.json")
    report = _validate(bad, tmp_path / "bad_unstable.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])
    assert any(c["gate"] == "V18" and "instável fora" in c["detail"]
               for c in report["checks"])


def test_v18_rejeita_cenario_por_trecho_divergente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["uncertainty_v5"]["scenarios"][
        "weights"]["rank_stability"] = 0.123
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    _rewrite_hash(bad, "reaches.geojson")
    report = _validate(bad, tmp_path / "bad_feature_scenario.json")
    assert any(c["gate"] == "V18" and c["status"] == "FAIL"
               for c in report["checks"])
    assert any(c["gate"] == "V18"
               and "scenarios.weights" in c["detail"]
               for c in report["checks"])


def test_api_latest_ignora_v5_congelada():
    from app.api.v2 import api as api_v2
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        bdir = Path(tmp) / "taquari"
        for version, payload in (
                ("v4", {"preview": False}),
                ("v5", {"preview": False, "frozen": True,
                        "candidate": True, "latest": "v4"}),
                ("v5-portfolio", {"preview": True})):
            vdir = bdir / version
            vdir.mkdir(parents=True)
            (vdir / "manifest.json").write_text(json.dumps({
                "basin": "taquari", "version": version,
                **payload,
            }))
        assert api_v2._preview_versions(bdir) == ["v5-portfolio"]
        assert api_v2._frozen_versions(bdir) == ["v5"]
        assert api_v2._latest_version(bdir) == "v4"


def test_v4_e_previews_continuam_intocadas():
    base = REPO_ROOT / "backend" / "data" / "basins" / "taquari"
    v4 = base / "v4"
    conn = base / "v5-conectividade"
    port = base / "v5-portfolio"
    if not v4.is_dir() or not conn.is_dir():
        pytest.skip("artefatos reais não publicados neste checkout")
    assert _load(v4, "manifest.json").get("preview") is None
    assert _load(v4, "summary.json")["n_reaches"] == 144
    assert _load(conn, "manifest.json")["preview"] is True
    if port.is_dir():
        assert _load(port, "manifest.json")["preview"] is True
        assert _load(port, "summary.json")["n_reaches"] == 78


def test_artefato_v5_real_publicado():
    vdir = REPO_ROOT / "backend" / "data" / "basins" / "taquari" / "v5"
    if not vdir.is_dir():
        pytest.skip("build real da v5 ainda não publicado")
    manifest = _load(vdir, "manifest.json")
    assert manifest["version"] == "v5"
    assert manifest["synthetic"] is False
    assert manifest["frozen"] is True
    assert manifest["candidate"] is True
    assert manifest["preview"] is False
    assert manifest["latest"] == "v4"
    assert manifest["source_version"] == "v5-portfolio"
    validation = _load(vdir, "validation.json")
    assert "V13" in validation["gates"]
    assert "V18" in validation["gates"]
    assert validation["n_fail"] == 0
    geo = manifest["geometry"]
    assert geo["buffer_method"] == "variable_width_with_fixed_fallback"
    assert geo["buffer_methods"] == {
        "fixed_fallback": 33, "variable_width": 45}
    unc = _load(vdir, "uncertainty.json")
    scenario = next(s for s in unc["geometry"]["scenarios"]
                    if s["name"] == "buffer_200")
    assert "código florestal" not in scenario["description"].lower()
    assert "fallback de método" in scenario["description"].lower()
    freeze = _load(vdir, "freeze.json")
    assert verify_freeze_hashes(vdir, freeze) == []
    assert freeze["synthetic"] is False
    assert len(_load(vdir, "reaches.geojson")["features"]) == 78
    assert _load(vdir, "summary.json")["uncertainty"]["top20_robust"] in (
        "robust", "moderate", "fragile")
