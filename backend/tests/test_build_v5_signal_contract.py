"""Ticket #22 — contrato do build v5-sinal e gate V15.

Roda o job sintético (sem rede/geo) e confere o que o portal lê: sinal por
trecho, série 2019–2026, gap-fill, SAR, cobertura, ablação e V15. Também
corrompe artefatos para garantir que o gate pega regressão.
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
        [sys.executable, str(BACKEND / "jobs" / "build_v5_signal.py"),
         "--synthetic", str(n), "--seed", "7", "--out", str(out)],
        capture_output=True, text=True,
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


@pytest.fixture(scope="module")
def v5_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v5sinal") / "taquari" / "v5-sinal"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def _validate(vdir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v5-sinal",
         "--data-root", str(vdir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def _copy(v5_dir: Path, tmp_path: Path) -> Path:
    dst = tmp_path / "taquari" / "v5-sinal"
    shutil.copytree(v5_dir, dst)
    return dst


def test_v5_sinal_publica_os_sete_artefatos(v5_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json",
                 "signal_series.json"):
        assert (v5_dir / name).is_file(), name
    fc = _load(v5_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v5_dir, "summary.json")
    assert summary["version"] == "v5-sinal"
    assert summary["n_reaches"] == N_REACHES
    assert sum(summary["bands"].values()) == N_REACHES
    assert summary["signal"]["n_reaches"] == N_REACHES
    assert summary["ablation"]["n_pairs"] == N_REACHES


def test_manifest_e_methods_declaram_sinal(v5_dir):
    manifest = _load(v5_dir, "manifest.json")
    methods = _load(v5_dir, "methods.json")
    assert manifest["version"] == "v5-sinal"
    assert manifest["preview"] is True
    assert manifest["synthetic"] is True
    assert manifest["methods_version"] == "v5-sinal-2026-11"
    sig = manifest["signal"]
    assert sig["method"] == "optical_multi_index_s1_annual"
    assert sig["optical"]["indices"] == ["ndvi", "ndmi", "evi", "savi"]
    assert sig["sar"]["collection"] == "sentinel-1-rtc"
    assert set(sig["sar"]["polarizations"]) == {"VV", "VH"}
    assert sig["series"]["years"] == list(range(2019, 2027))
    assert sig["gap_fill"]["order"][:2] == ["sentinel-2", "landsat-c2-l2"]
    assert sig["score"]["formula"] == "v4_weights_unchanged"
    assert "signal" in methods and methods["signal"]["method"] == sig["method"]
    assert methods["series"]["years"] == list(range(2019, 2027))
    assert "sinal v5" in methods["text"].lower()


def test_features_publicam_serie_gap_fill_e_sar(v5_dir):
    fc = _load(v5_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        sig = p["signal_v5"]
        assert sig["status"] == "ok"
        assert sig["series"]["years"] == list(range(2019, 2027))
        assert len(sig["series"]["ndvi"]) == 8
        assert len(sig["series"]["ndvi_filled"]) == 8
        assert len(sig["series"]["n_optical"]) == 8
        assert len(sig["series"]["n_s1"]) == 8
        gap = sig["gap_fill"]
        assert gap["n_observed"] + gap["n_filled"] + gap["n_missing"] == 8
        assert sig["trend"]["ndvi"]["sufficient"] is True
        assert sig["trend"]["ndvi"]["slope"] is not None
        assert sig["sar"]["status"] == "ok"
        assert sig["windows"].keys() == set(WINDOWS)
        for w in WINDOWS:
            s = p[f"stats_{w}"]
            assert s["n_cenas"] == s["n_s2"] + s["n_landsat"]
            assert s["n_cenas"] >= 3
            assert s["n_s2"] == 3 and s["n_landsat"] == 1
            assert 0 <= s["frac_validos"] <= 1
            assert s["ndmi_mean"] is not None
            assert s["evi_mean"] is not None
            assert s["savi_mean"] is not None
            assert s["sar_rvi_mean"] is not None
            row = sig["windows"][w]
            assert row["n_cenas"] == row["n_s2"] + row["n_landsat"]
            assert 0 <= row["valid_fraction"] <= 1
    assert any(f["properties"]["signal_v5"]["gap_fill"]["n_filled"] >= 1
               for f in fc["features"])


def test_ablacao_mede_escore_rank_e_confianca(v5_dir):
    ab = _load(v5_dir, "ablation.json")
    assert ab["n_pairs"] == N_REACHES
    assert ab["score"]["mean_delta"] == pytest.approx(0.02)
    assert ab["rank"]["spearman"] == pytest.approx(1.0)
    assert ab["top_k_overlap"] == min(20, N_REACHES)
    assert ab["confidence"]["n_low_geometria"] == 4
    assert ab["confidence"]["n_low_sinal"] == 0
    assert ab["confidence"]["n_low_reduced"] == 4
    assert sum(ab["confidence"]["migration"].values()) == N_REACHES


def test_coverage_do_sinal_reconcilia(v5_dir):
    cov = _load(v5_dir, "coverage.json")["signal"]
    s = cov["summary"]
    assert s["n_reaches"] == N_REACHES
    assert s["n_windows_expected"] == N_REACHES * len(WINDOWS)
    assert s["n_windows_observed"] == s["n_windows_expected"]
    assert 0 <= s["frac_valid_mean"] <= 1
    assert s["frac_landsat_fill_mean"] == pytest.approx(0.1)
    assert s["n_reaches_with_s1"] == N_REACHES
    assert cov["series"]["n_observed"] + cov["series"]["n_filled"] \
        + cov["series"]["n_missing"] == N_REACHES * 8
    assert set(cov["by_window"]) == set(WINDOWS)


def test_gate_v15_passa_no_sintetico(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "validation.json")
    assert report["n_fail"] == 0
    assert "V15" in report["gates"]
    v15 = [c for c in report["checks"] if c["gate"] == "V15"]
    assert any("rank estável" in c["detail"] for c in v15)
    assert any("confiança menos saturada" in c["detail"] for c in v15)
    assert any("signal_v5 coerente" in c["detail"] for c in v15)


def test_v15_rejeita_serie_quebrada(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["signal_v5"]["series"]["years"] = [2020]
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad.json")
    assert report["n_fail"] > 0
    assert any(c["gate"] == "V15" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v15_rejeita_rank_instavel(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    ab = _load(bad, "ablation.json")
    ab["rank"]["spearman"] = 0.1
    (bad / "ablation.json").write_text(json.dumps(ab))
    report = _validate(bad, tmp_path / "bad_rank.json")
    assert any(c["gate"] == "V15" and c["status"] == "FAIL"
               and "rank instável" in c["detail"] for c in report["checks"])


def test_v15_rejeita_cobertura_impossivel(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    cov = _load(bad, "coverage.json")
    cov["signal"]["summary"]["frac_valid_mean"] = 1.5
    (bad / "coverage.json").write_text(json.dumps(cov))
    report = _validate(bad, tmp_path / "bad_cov.json")
    assert any(c["gate"] == "V15" and c["status"] == "FAIL"
               for c in report["checks"])


def test_v15_rejeita_contagem_de_cenas_incoerente(v5_dir, tmp_path):
    bad = _copy(v5_dir, tmp_path)
    fc = _load(bad, "reaches.geojson")
    fc["features"][0]["properties"]["stats_regen"]["n_cenas"] = 1
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "bad_scenes.json")
    assert any(c["gate"] == "V15" and c["status"] == "FAIL"
               for c in report["checks"])


def test_osm_aceita_geometria_overpass_e_lista_do_cache():
    from jobs.build_v5_geometry import _osm_way_geom

    overpass = {
        "type": "way",
        "tags": {"waterway": "river"},
        "geometry": [{"lon": -52.0, "lat": -29.0},
                     {"lon": -51.99, "lat": -29.01}],
    }
    cache = {
        "type": "way",
        "tags": {"waterway": "river"},
        "geometry": [[-52.0, -29.0], [-51.99, -29.01]],
    }
    nested = {
        "type": "way",
        "tags": {"natural": "water"},
        "geometry": [[[-52.0, -29.0], [-51.99, -29.0],
                      [-51.99, -29.01], [-52.0, -29.01], [-52.0, -29.0]]],
    }
    assert _osm_way_geom(overpass).geom_type == "LineString"
    assert _osm_way_geom(cache).geom_type == "LineString"
    assert _osm_way_geom(nested).geom_type == "Polygon"


def test_api_latest_ignora_multiplas_previews(tmp_path):
    from app.api.v2 import api as api_v2

    bdir = tmp_path / "taquari"
    for version, preview in (("v4", False), ("v5-geometria", True),
                             ("v5-sinal", True)):
        vdir = bdir / version
        vdir.mkdir(parents=True)
        (vdir / "manifest.json").write_text(json.dumps({
            "basin": "taquari", "version": version, "preview": preview,
        }))
    assert api_v2._preview_versions(bdir) == ["v5-geometria", "v5-sinal"]
    assert api_v2._preview_version(bdir) == "v5-sinal"
    assert api_v2._latest_version(bdir) == "v4"


def test_v4_e_v5_geometria_continuam_intocadas():
    v4 = REPO_ROOT / "backend" / "data" / "basins" / "taquari" / "v4"
    geo = REPO_ROOT / "backend" / "data" / "basins" / "taquari" / "v5-geometria"
    if not v4.is_dir():
        pytest.skip("artefatos reais não publicados neste checkout")
    v4_manifest = _load(v4, "manifest.json")
    geo_manifest = _load(geo, "manifest.json")
    assert v4_manifest.get("preview") is None
    assert v4_manifest["methods_version"] == "f2-2026-11"
    assert geo_manifest["version"] == "v5-geometria"
    assert geo_manifest["preview"] is True
