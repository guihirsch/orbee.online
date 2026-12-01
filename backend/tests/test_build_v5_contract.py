"""Ticket #20 — contrato do build v5-geometria e gate V14.

Roda o job em modo sintético (sem rede/geo) e valida o que o portal lê:
reaches, manifest/methods com bloco de geometria, coverage.json, ablation.json
e o gate V14 rejeitando máscara/cobertura impossível. Também confere que a v4
publicada continua no contrato antigo (V1–V12, sem V14).
"""

from __future__ import annotations

import json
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
        [sys.executable, str(BACKEND / "jobs" / "build_v5_geometry.py"),
         "--synthetic", str(n), "--seed", "7", "--out", str(out)],
        capture_output=True, text=True,
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


@pytest.fixture(scope="module")
def v5_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v5") / "taquari" / "v5-geometria"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def _validate(v5_dir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v5-geometria",
         "--data-root", str(v5_dir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def test_v5_publica_os_seis_artefatos(v5_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json"):
        assert (v5_dir / name).is_file(), name
    fc = _load(v5_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v5_dir, "summary.json")
    assert summary["version"] == "v5-geometria"
    assert summary["n_reaches"] == N_REACHES
    assert sum(summary["bands"].values()) == N_REACHES
    assert set(summary["bands"]) == {"Urgente", "Alta", "Média", "Baixa"}


def test_manifest_declara_geometria_e_preview(v5_dir):
    manifest = _load(v5_dir, "manifest.json")
    assert manifest["version"] == "v5-geometria"
    assert manifest["preview"] is True
    assert manifest["synthetic"] is True
    assert manifest["methods_version"] == "v5-geometria-2026-11"
    assert manifest["mask_method"] == "variable_riparian_buffer_hand_masked"
    geo = manifest["geometry"]
    from app.services.v5_geometry import BUFFER_METHOD_MIXED
    assert geo["buffer_method"] == BUFFER_METHOD_MIXED
    assert set(geo["buffer_methods"]) == {"variable_width", "fixed_fallback"}
    assert geo["fallback_m"] == 200.0
    assert geo["hand"]["method"] == "euclidean_nearest_drainage"
    assert geo["hand"]["threshold_m"] == 5.0
    assert geo["hand"]["resolution_m"] == 30.0
    assert set(geo["masks"]["sources"]) >= {
        "water", "urban", "road", "infrastructure"}
    assert "coverage" in manifest


def test_methods_documentam_buffer_hand_mascaras_e_ablacao(v5_dir):
    methods = _load(v5_dir, "methods.json")
    from app.services.v5_geometry import BUFFER_METHOD_MIXED
    assert methods["methods_version"] == "v5-geometria-2026-11"
    assert methods["buffer"]["buffer_method"] == BUFFER_METHOD_MIXED
    assert methods["buffer"]["fallback_m"] == 200.0
    assert methods["geometry"]["hand"]["threshold_m"] == 5.0
    assert "geometria v5" in methods["text"].lower()
    assert "hand" in methods["text"].lower()
    assert "app legal" in methods["text"].lower() or "art. 4" in methods["text"].lower()
    assert "ablação" in methods["text"].lower()
    assert methods["ablation"]["n_pairs"] == N_REACHES


def test_reaches_publicam_mascara_e_app(v5_dir):
    fc = _load(v5_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        gv = p["geometry_v5"]
        assert gv["buffer_method"] in ("variable_width", "fixed_fallback")
        assert gv["buffer_area_m2"] > 0
        assert gv["n_pixels_buffer"] > 0
        assert 0 <= gv["n_pixels_restorable"] <= gv["n_pixels_buffer"]
        assert 0 <= gv["n_pixels_validos"] <= gv["n_pixels_restorable"]
        assert 0 <= gv["frac_restorable"] <= 1
        assert gv["hand"]["applied"] is True
        assert gv["legal_app"]["frac"] is None or 0 <= gv["legal_app"]["frac"] <= 1
        assert p["mask_method"] == "variable_riparian_buffer_hand_masked"
        for w in WINDOWS:
            s = p[f"stats_{w}"]
            assert s["n_cenas"] == 3
            assert s["n_pixels_buffer"] > 0
            assert s["mask_method"] == "variable_riparian_buffer_hand_masked"
            assert s["bbox"] == p["search_bbox"]
        assert p["band"] in ("Urgente", "Alta", "Média", "Baixa")
        assert 0 <= p["score"] <= 1
        assert len(p["score_ci"]) == 2


def test_coverage_e_ablacao_publicados(v5_dir):
    coverage = _load(v5_dir, "coverage.json")
    assert coverage["synthetic"] is True
    summary = coverage["summary"]
    assert summary["n_reaches"] == N_REACHES
    assert summary["n_reaches_scored"] == N_REACHES
    assert summary["basin_area_km2"] > 0
    assert summary["ana_network_length_km"] > 0
    assert 0 <= summary["pilot_fraction_of_basin"] <= 1
    assert coverage["masks"]["frac_by_source"]["water"] >= 0
    assert coverage["buffer"]["legal_app"]["n_measured"] > 0
    ablation = _load(v5_dir, "ablation.json")
    assert ablation["n_pairs"] == N_REACHES
    assert -1 <= ablation["rank"]["spearman"] <= 1
    assert ablation["top_k_overlap"] <= ablation["top_k"]


def test_gate_v14_passa_e_rejeita_mascara_vazia(v5_dir, tmp_path):
    report = _validate(v5_dir, tmp_path / "validation.json")
    assert "V14" in report["gates"]
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert v14
    assert not [c for c in v14 if c["status"] == "FAIL"], v14
    assert any("geometry_v5 coerente" in c["detail"] for c in v14)

    bad = tmp_path / "bad" / "taquari" / "v5-geometria"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json"):
        (bad / name).write_text((v5_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    p = fc["features"][0]["properties"]
    p["geometry_v5"]["n_pixels_buffer"] = 0
    p["geometry_v5"]["n_pixels_restorable"] = 0
    p["geometry_v5"]["n_pixels_validos"] = 0
    p["geometry_v5"]["frac_restorable"] = 0.0
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    report = _validate(bad, tmp_path / "bad_validation.json")
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert [c for c in v14 if c["status"] == "FAIL"], v14
    assert report["verdict"] == "FAIL"


def test_gate_v14_rejeita_coverage_e_ablacao_inconsistentes(v5_dir, tmp_path):
    bad = tmp_path / "badcov" / "taquari" / "v5-geometria"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json"):
        (bad / name).write_text((v5_dir / name).read_text())
    cov = json.loads((bad / "coverage.json").read_text())
    cov["summary"]["n_reaches_scored"] = cov["summary"]["n_reaches"] + 99
    (bad / "coverage.json").write_text(json.dumps(cov))
    abl = json.loads((bad / "ablation.json").read_text())
    abl["n_pairs"] = 0
    (bad / "ablation.json").write_text(json.dumps(abl))

    report = _validate(bad, tmp_path / "badcov_validation.json")
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert [c for c in v14 if c["status"] == "FAIL"], v14
    assert report["verdict"] == "FAIL"


def test_manifest_e_coverage_publicam_metodo_por_trecho(v5_dir):
    from collections import Counter

    from app.services.v5_geometry import BUFFER_METHOD_MIXED, BUFFER_METHODS

    fc = _load(v5_dir, "reaches.geojson")
    counts = Counter(
        f["properties"]["geometry_v5"]["buffer_method"]
        for f in fc["features"])
    assert set(counts) <= set(BUFFER_METHODS)
    assert len(counts) > 1, "sintético precisa exercitar mistura real"
    manifest = _load(v5_dir, "manifest.json")
    geo = manifest["geometry"]
    assert geo["buffer_method"] == BUFFER_METHOD_MIXED
    assert geo["buffer_methods"] == dict(sorted(counts.items()))
    assert geo["n_reaches"] == len(fc["features"])
    coverage = _load(v5_dir, "coverage.json")
    buf = coverage["buffer"]
    assert buf["method"] == BUFFER_METHOD_MIXED
    assert buf["buffer_method"] == BUFFER_METHOD_MIXED
    assert buf["buffer_methods"] == dict(sorted(counts.items()))
    assert buf["n_reaches"] == len(fc["features"])
    methods = _load(v5_dir, "methods.json")
    assert methods["buffer"]["buffer_method"] == BUFFER_METHOD_MIXED
    assert methods["buffer"]["buffer_methods"] == dict(sorted(counts.items()))


def test_gate_v14_rejeita_buffer_method_invalido_e_mistura(v5_dir, tmp_path):
    import shutil

    def copy(name):
        bad = tmp_path / name / "taquari" / "v5-geometria"
        bad.parent.mkdir(parents=True)
        shutil.copytree(v5_dir, bad)
        return bad

    bad = copy("invalid")
    fc = json.loads((bad / "reaches.geojson").read_text())
    fc["features"][0]["properties"]["geometry_v5"]["buffer_method"] = "bogus"
    (bad / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(bad, tmp_path / "invalid_validation.json")
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert any(c["status"] == "FAIL" and "buffer_method" in c["detail"]
               for c in v14), v14

    bad = copy("mixed")
    manifest = json.loads((bad / "manifest.json").read_text())
    manifest["geometry"]["buffer_method"] = "variable_width"
    (bad / "manifest.json").write_text(json.dumps(manifest))
    report = _validate(bad, tmp_path / "mixed_validation.json")
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert any(c["status"] == "FAIL" and "buffer_method" in c["detail"]
               for c in v14), v14

    bad = copy("coverage")
    coverage = json.loads((bad / "coverage.json").read_text())
    coverage["buffer"]["buffer_methods"]["fixed_fallback"] += 1
    (bad / "coverage.json").write_text(json.dumps(coverage))
    report = _validate(bad, tmp_path / "coverage_validation.json")
    v14 = [c for c in report["checks"] if c["gate"] == "V14"]
    assert any(c["status"] == "FAIL" and "buffer_method" in c["detail"]
               for c in v14), v14


def test_gate_v2_aceita_janela_sem_pixel_valido_declarada(v5_dir, tmp_path):
    declared = tmp_path / "novalid" / "taquari" / "v5-geometria"
    declared.parent.mkdir(parents=True)
    declared.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json", "coverage.json", "ablation.json"):
        (declared / name).write_text((v5_dir / name).read_text())
    fc = json.loads((declared / "reaches.geojson").read_text())
    s = fc["features"][0]["properties"]["stats_regen_2025"]
    s.update({
        "n_pixels_validos": 0, "ndvi_mean": None, "ndvi_min": None,
        "ndvi_max": None, "frac_validos": 0.0, "frac_critico": 0.0,
        "frac_moderado": 0.0, "valid_status": "no_valid_pixels",
    })
    (declared / "reaches.geojson").write_text(
        json.dumps(fc, allow_nan=False))
    report = _validate(declared, tmp_path / "novalid_validation.json")
    assert not [c for c in report["checks"]
                if c["gate"] == "V2" and c["status"] == "FAIL"]

    # Sem o status declarado, null/NaN continua FAIL: não é zero silencioso.
    s.pop("valid_status")
    (declared / "reaches.geojson").write_text(json.dumps(fc))
    report = _validate(declared, tmp_path / "novalid2_validation.json")
    assert [c for c in report["checks"]
            if c["gate"] == "V2" and c["status"] == "FAIL"]


def test_osm_fallback_nearest_usa_indice_nao_geometria():
    """Regressão: Shapely 2 devolve índice em STRtree.nearest, não geometria."""
    import importlib.util

    import geopandas as gpd
    from shapely.geometry import LineString, mapping

    spec = importlib.util.spec_from_file_location(
        "build_v5_geometry_regression",
        BACKEND / "jobs" / "build_v5_geometry.py",
    )
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)

    ana = gpd.GeoDataFrame(
        {"cotrecho": [1], "noriocomp": ["Rio Taquari"], "nustrahler": [5]},
        geometry=[LineString([(-52.00, -29.50), (-51.99, -29.50)])],
        crs="EPSG:4674",
    )

    def fc(line):
        return {"features": [{
            "type": "Feature",
            "properties": {"id": "reach_x", "river": "rio_x", "order": 0},
            "geometry": mapping(line),
        }]}

    near = LineString([(-52.00, -29.5001), (-51.99, -29.5001)])
    far = LineString([(-52.00, -29.40), (-51.99, -29.40)])
    # Perto da ANA: o centroide casa e o trecho v4 é descartado (fallback).
    assert build._osm_fallback_reaches(ana, fc(near), 32722) == []
    # Longe: não casa; o fallback é publicado com a geometria do v4.
    out = build._osm_fallback_reaches(ana, fc(far), 32722)
    assert len(out) == 1
    assert out[0]["geometry_source"] == "osm_v4_fallback"


def test_v4_publicada_continua_no_contrato_antigo():
    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    manifest = _load(vdir, "manifest.json")
    assert manifest["mask_method"] == "rasterized_buffer_polygon"
    assert "geometry" not in manifest
    fc = _load(vdir, "reaches.geojson")
    assert len(fc["features"]) == 144
    for f in fc["features"]:
        assert "geometry_v5" not in f["properties"]
    validation = _load(vdir, "validation.json")
    assert validation["gates"] == [
        "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10",
        "V11", "V12",
    ]
    assert validation["verdicts"]["consistency"]["n_fail"] == 0


def test_basins_json_abre_v4_e_marca_v5_como_preview():
    doc = json.loads(
        (REPO_ROOT / "frontend" / "public" / "data" / "basins" / "basins.json")
        .read_text()
    )
    taquari = next(b for b in doc if b["basin"] == "taquari")
    assert taquari["latest"] == "v4"
    assert taquari["preview"] == "v5-portfolio"
    assert taquari["previews"] == [
        "v5-geometria", "v5-sinal", "v5-conectividade", "v5-portfolio"]
    assert "v5-geometria" in taquari["versions"]
    assert "v5-sinal" in taquari["versions"]
    assert "v5-conectividade" in taquari["versions"]
    assert "v5-portfolio" in taquari["versions"]
    assert "v4" in taquari["versions"]


def test_artefato_v5_publicado_tem_contrato_real():
    vdir = BACKEND / "data" / "basins" / "taquari" / "v5-geometria"
    assert vdir.is_dir(), "build real da v5-geometria não publicado"
    manifest = _load(vdir, "manifest.json")
    assert manifest["preview"] is True
    assert manifest["synthetic"] is False
    assert manifest["geometry"]["buffer_method"] == "variable_width_with_fixed_fallback"
    assert manifest["geometry"]["buffer_methods"] == {
        "fixed_fallback": 33, "variable_width": 45}
    coverage = _load(vdir, "coverage.json")
    assert coverage["synthetic"] is False
    assert coverage["summary"]["n_reaches"] > 0
    assert coverage["summary"]["basin_area_km2"] > 10_000
    assert coverage["summary"]["ana_network_length_km"] > 1_000
    ablation = _load(vdir, "ablation.json")
    assert ablation["n_pairs"] > 0
    validation = _load(vdir, "validation.json")
    assert "V13" in validation["gates"]
    assert "V14" in validation["gates"]
    v14 = [c for c in validation["checks"] if c["gate"] == "V14"]
    assert v14 and not [c for c in v14 if c["status"] == "FAIL"]
    # v4 segue intocada e como latest.
    v4 = _load(BACKEND / "data" / "basins" / "taquari" / "v4", "manifest.json")
    assert "geometry" not in v4


def test_api_latest_ignora_preview(tmp_path):
    from app.api.v2 import api as api_v2

    bdir = tmp_path / "taquari"
    for version, preview in (("v4", False), ("v5-geometria", True)):
        vdir = bdir / version
        vdir.mkdir(parents=True)
        (vdir / "manifest.json").write_text(json.dumps({
            "basin": "taquari", "version": version, "preview": preview,
        }))
    assert api_v2._preview_version(bdir) == "v5-geometria"
    assert api_v2._latest_version(bdir) == "v4"
    # Sem preview, o latest é a última versão (comportamento antigo).
    (bdir / "v5-geometria" / "manifest.json").write_text(json.dumps({
        "basin": "taquari", "version": "v5-geometria",
    }))
    assert api_v2._latest_version(bdir) == "v5-geometria"
