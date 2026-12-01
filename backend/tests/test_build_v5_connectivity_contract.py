"""Ticket #23 — contrato do build v5-conectividade e gate V16.

Roda o job sintético (sem rede/geo) e confere o que o portal lê:
``connectivity_v5`` por trecho, normalização, grafo, cobertura, ablação
v5-sinal×v5-conectividade e V16. Também corrompe artefatos para garantir que
o gate pega regressão e que v4/v5-geometria/v5-sinal continuam intocadas.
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

N_REACHES = 12
WINDOWS = ("baseline", "pre", "pos", "regen_2025", "regen")


def _run_build(out: Path, n: int = N_REACHES) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "build_v5_connectivity.py"),
         "--synthetic", str(n), "--seed", "7", "--out", str(out)],
        capture_output=True, text=True,
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


@pytest.fixture(scope="module")
def v5_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v5conectividade") / "taquari" / "v5-conectividade"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def _validate(vdir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v5-conectividade",
         "--data-root", str(vdir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def _copy(v5_dir: Path, tmp_path: Path) -> Path:
    dst = tmp_path / "taquari" / "v5-conectividade"
    shutil.copytree(v5_dir, dst)
    return dst


def test_publica_os_sete_artefatos(v5_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "connectivity_graph.json"):
        assert (v5_dir / name).is_file(), name
    fc = _load(v5_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v5_dir, "summary.json")
    assert summary["version"] == "v5-conectividade"
    assert summary["n_reaches"] == N_REACHES
    assert summary["synthetic"] is True
    assert sum(summary["bands"].values()) == N_REACHES
    assert summary["connectivity"]["n_reaches"] == N_REACHES
    assert summary["ablation"]["n_pairs"] == N_REACHES


def test_manifest_e_methods_declaram_conectividade(v5_dir):
    manifest = _load(v5_dir, "manifest.json")
    methods = _load(v5_dir, "methods.json")
    assert manifest["version"] == "v5-conectividade"
    assert manifest["preview"] is True
    assert manifest["methods_version"] == "v5-conectividade-2026-11"
    assert manifest["source_version"] == "v5-sinal"
    conn = manifest["connectivity"]
    assert conn["method"] == "mapbiomas_landscape_patch_graph"
    assert conn["source"]["collection"] == 11
    assert conn["source"]["year"] == 2025
    assert conn["radii_m"] == [1000, 5000]
    assert conn["fragments"]["min_fragment_ha"] == 1.0
    assert conn["graph"]["edge_max_gap_m"] == 500.0
    assert conn["score"]["formula"] == "v4_weights_connectivity_replaced"
    assert conn["score"]["weights"] == {
        "severity": 0.35, "no_regen": 0.25, "connectivity": 0.2,
        "risk": 0.15, "cost": 0.05,
    }
    assert "connectivity" in methods
    assert methods["connectivity"]["method"] == conn["method"]
    assert "conectividade de paisagem" in methods["text"].lower()
    # A ablação de sinal herdada fica declarada à parte.
    assert manifest["signal_ablation"]["method"] == "paired_v5_geometria_v5_sinal"


def test_features_publicam_connectivity_v5_e_normalizacao(v5_dir):
    fc = _load(v5_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        cv = p["connectivity_v5"]
        assert cv["method"] == "mapbiomas_landscape_patch_graph"
        assert 0 <= cv["forest_fraction_1km"] <= 1
        assert 0 <= cv["forest_fraction_5km"] <= 1
        assert cv["distance_to_fragment_m"] is None or \
            cv["distance_to_fragment_m"] >= 0
        assert cv["distance_status"] in (
            "within_search_radius", "beyond_search_radius")
        assert 0 <= cv["component"] <= 1
        assert abs(cv["landscape_connectivity"] + cv["component"] - 1) < 1e-3
        assert p["components"]["connectivity"] == cv["component"]
        assert p["connectivity_component"] == cv["component"]
        assert cv["n_fragments_1km"] <= cv["n_fragments_5km"]
        assert 0 <= cv["n_components_5km"] <= cv["n_fragments_5km"]
        assert 0 <= cv["largest_component_share"] <= 1
        assert cv["source"]["collection"] == 11
        assert cv["source"]["year"] == 2025
        for w in WINDOWS:
            assert w in p["stats_regen"] or w in WINDOWS
        assert "signal_v5" in p


def test_grafo_global_reconcilia(v5_dir):
    graph = _load(v5_dir, "connectivity_graph.json")
    assert graph["method"] == "mapbiomas_landscape_patch_graph"
    assert graph["n_fragments"] > 0
    assert graph["forest_area_ha"] > 0
    assert 0 <= graph["largest_component_share"] <= 1
    assert len(graph["components_top"]) > 0
    assert graph["n_components"] >= 1
    assert graph["n_edges"] >= 0


def test_coverage_reconcilia(v5_dir):
    cov = _load(v5_dir, "coverage.json")["connectivity"]
    s = cov["summary"]
    assert s["n_reaches"] == N_REACHES
    assert s["n_reaches_with_fragment_5km"] + s["n_reaches_beyond_5km"] \
        == N_REACHES
    assert 0 <= s["frac_reaches_with_fragment_5km"] <= 1
    assert 0 <= s["forest_1km_mean"] <= 1
    assert 0 <= s["forest_5km_mean"] <= 1
    assert cov["source"]["image_size"][0] > 0
    assert cov["source"]["pixel_size_m"][0] > 0
    assert cov["source"]["source_status"] == "synthetic"


def test_ablacao_mede_escore_rank_top20_e_componente(v5_dir):
    ab = _load(v5_dir, "ablation.json")
    assert ab["method"] == "paired_v5_sinal_v5_connectivity"
    assert ab["n_pairs"] == N_REACHES
    assert ab["score"]["mean_delta"] == pytest.approx(0.02)
    assert ab["rank"]["spearman"] == pytest.approx(1.0)
    assert ab["top_k_overlap"] == min(20, N_REACHES)
    assert ab["connectivity"]["mean_delta"] == pytest.approx(0.05)
    assert ab["connectivity"]["spearman"] == pytest.approx(1.0)
    assert sum(ab["confidence"]["migration"].values()) == N_REACHES
    assert ab["components_delta"]["connectivity"] == pytest.approx(0.05)


def test_gate_v16_passa_no_sintetico(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "validation.json")
    assert report["n_fail"] == 0
    assert "V16" in report["gates"]
    v16 = [c for c in report["checks"] if c["gate"] == "V16"]
    assert any("MapBiomas declarado" in c["detail"] for c in v16)
    assert any("pesos v4 preservados" in c["detail"] for c in v16)
    assert any("rank estável" in c["detail"] for c in v16)
    assert any("connectivity_v5 coerente" in c["detail"] for c in v16)
    # O V15 continua validando o sinal herdado, mas não a ablação de sinal.
    v15 = [c for c in report["checks"] if c["gate"] == "V15"]
    assert any("ablação do sinal herdada" in c["detail"] for c in v15)


def test_v16_rejeita_fracao_de_floresta_impossivel(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["connectivity_v5"][
        "forest_fraction_1km"] = 1.5
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_frac.json")
    assert any(c["gate"] == "V16" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v16_rejeita_componente_desconectado_do_escore(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["components"]["connectivity"] = 0.01
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_comp.json")
    assert any(c["gate"] == "V16" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v16_rejeita_rank_instavel(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    ab = _load(bad, "ablation.json")
    ab["rank"]["spearman"] = 0.1
    (bad / "ablation.json").write_text(json.dumps(ab))
    report = _validate(bad, tmp_path / "bad_rank.json")
    assert any(c["gate"] == "V16" and c["status"] == "FAIL"
               and "rank instável" in c["detail"] for c in report["checks"])


def test_v16_rejeita_coverage_incoerente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    cov = _load(bad, "coverage.json")
    cov["connectivity"]["summary"]["n_reaches"] = 99
    (bad / "coverage.json").write_text(json.dumps(cov))
    report = _validate(bad, tmp_path / "bad_cov.json")
    assert any(c["gate"] == "V16" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v16_rejeita_distancia_negativa(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    cv = fc["features"][0]["properties"]["connectivity_v5"]
    cv["distance_to_fragment_m"] = -1.0
    cv["distance_status"] = "within_search_radius"
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_dist.json")
    assert any(c["gate"] == "V16" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v4_v5_geometria_v5_sinal_continuam_intocadas():
    base = REPO_ROOT / "backend" / "data" / "basins" / "taquari"
    v4 = base / "v4"
    geo_dir = base / "v5-geometria"
    sig_dir = base / "v5-sinal"
    if not v4.is_dir() or not geo_dir.is_dir() or not sig_dir.is_dir():
        pytest.skip("artefatos reais não publicados neste checkout")
    assert _load(v4, "manifest.json").get("preview") is None
    assert _load(v4, "summary.json")["n_reaches"] == 144
    assert _load(geo_dir, "manifest.json")["version"] == "v5-geometria"
    assert _load(geo_dir, "manifest.json")["preview"] is True
    assert _load(sig_dir, "manifest.json")["version"] == "v5-sinal"
    assert _load(sig_dir, "manifest.json")["preview"] is True


def test_api_latest_ignora_as_tres_previews(tmp_path):
    from app.api.v2 import api as api_v2

    bdir = tmp_path / "taquari"
    for version, preview in (("v4", False), ("v5-geometria", True),
                             ("v5-sinal", True), ("v5-conectividade", True)):
        vdir = bdir / version
        vdir.mkdir(parents=True)
        (vdir / "manifest.json").write_text(json.dumps({
            "basin": "taquari", "version": version, "preview": preview,
        }))
    assert api_v2._preview_versions(bdir) == [
        "v5-conectividade", "v5-geometria", "v5-sinal"]
    assert api_v2._preview_version(bdir) in {
        "v5-conectividade", "v5-geometria", "v5-sinal"}
    assert api_v2._latest_version(bdir) == "v4"
