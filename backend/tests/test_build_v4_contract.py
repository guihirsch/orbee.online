"""Ticket #5 — contrato dos artefatos v4 (build sintético, sem rede).

Seam de artefato (spec #3): roda o build real do job em modo sintético e lê o
que o portal lê. Confirma buffer/máscara/bbox no manifest, stats recortadas e
o gate V8 rejeitando máscara vazia.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

STATS_WINDOWS = (
    "stats_baseline", "stats_pre", "stats_pos",
    "stats_regen_2025", "stats_regen",
)
N_REACHES = 8


def _window_keys(manifest: dict) -> dict:
    return manifest["windows"]


def test_manifest_registra_janelas_baseline_e_2026(v4_dir):
    manifest = _load(v4_dir, "manifest.json")
    windows = _window_keys(manifest)
    assert windows["baseline"] == ["2023-06-01", "2023-08-31"]
    assert windows["regen"] == ["2026-06-01", "2026-08-31"]
    assert windows["regen_2025"] == ["2025-06-01", "2025-08-31"]
    assert manifest["baseline_window"] == ["2023-06-01", "2023-08-31"]
    # A janela de evento (pré/pós 2024) continua publicada para o diff v3.
    assert windows["pre"] == ["2024-01-01", "2024-03-31"]
    assert windows["pos"] == ["2024-06-01", "2024-08-31"]


def _run_build(out: Path, n: int = N_REACHES) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "build_basin.py"),
         "--basin", "taquari", "--synthetic", str(n), "--seed", "7",
         "--out", str(out)],
        capture_output=True, text=True,
    )


def _load(out: Path, name: str):
    return json.loads((out / name).read_text())


@pytest.fixture(scope="module")
def v4_dir(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("v4") / "taquari" / "v4"
    r = _run_build(out)
    assert r.returncode == 0, r.stderr
    return out


def _validate(v4_dir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v4",
         "--data-root", str(v4_dir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def test_v4_publica_os_quatro_artefatos(v4_dir):
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        assert (v4_dir / name).is_file(), name

    fc = _load(v4_dir, "reaches.geojson")
    assert len(fc["features"]) == N_REACHES
    summary = _load(v4_dir, "summary.json")
    assert summary["n_reaches"] == N_REACHES
    assert sum(summary["bands"].values()) == N_REACHES


def test_manifest_registra_buffer_mascara_e_bbox_derivado(v4_dir):
    manifest = _load(v4_dir, "manifest.json")
    assert manifest["buffer_m"] == 200.0
    assert manifest["buffer_margin_m"] == 30.0
    assert "buffer" in manifest["mask_method"]
    assert manifest["bbox_method"] == "buffer_bounds_plus_margin"

    bbox = manifest["search_bbox"]
    assert len(bbox) == 4
    assert -180 <= bbox[0] < bbox[2] <= 180
    assert -90 <= bbox[1] < bbox[3] <= 90

    fc = _load(v4_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        rb = p["search_bbox"]
        assert len(rb) == 4
        assert bbox[0] <= rb[0] < rb[2] <= bbox[2]
        assert bbox[1] <= rb[1] < rb[3] <= bbox[3]
        # O bbox de cada trecho contém a geometria publicada.
        lons = [c[0] for c in f["geometry"]["coordinates"]]
        lats = [c[1] for c in f["geometry"]["coordinates"]]
        assert rb[0] <= min(lons) and rb[2] >= max(lons)
        assert rb[1] <= min(lats) and rb[3] >= max(lats)


def test_stats_v4_tem_contrato_de_buffer(v4_dir):
    fc = _load(v4_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        for w in STATS_WINDOWS:
            s = p[w]
            for k in ("ndvi_mean", "ndvi_min", "ndvi_max", "frac_validos",
                      "frac_critico", "frac_moderado", "n_cenas",
                      "n_pixels_buffer", "n_pixels_validos", "bbox",
                      "mask_method"):
                assert k in s, f"{p['id']}/{w}: {k}"
            assert s["n_pixels_buffer"] > 0
            assert 0 <= s["n_pixels_validos"] <= s["n_pixels_buffer"]
            assert s["frac_validos"] == pytest.approx(
                s["n_pixels_validos"] / s["n_pixels_buffer"], abs=1e-6)
            assert 0.0 <= s["frac_critico"] <= 1.0
            assert 0.0 <= s["frac_moderado"] <= 1.0
            assert s["frac_critico"] + s["frac_moderado"] <= 1.0 + 1e-9
            assert s["bbox"] == p["search_bbox"]


def test_methods_documentam_o_buffer_e_as_janelas(v4_dir):
    methods = _load(v4_dir, "methods.json")
    assert methods["methods_version"] == "f2-2026-11"
    assert methods["buffer"]["buffer_m"] == 200.0
    assert "buffer" in methods["buffer"]["mask_method"]
    assert "buffer" in methods["text"].lower()
    assert methods["windows"]["baseline"] == ["2023-06-01", "2023-08-31"]
    assert methods["windows"]["regen"] == ["2026-06-01", "2026-08-31"]
    assert methods["baseline_window"] == ["2023-06-01", "2023-08-31"]
    texto = methods["text"].lower()
    assert "baseline" in texto and "2023" in texto and "2026" in texto
    assert "regen_2025" in texto
    assert "sensibilidade dos pesos" in texto
    assert "top-20" in texto and "kendall" in texto


def test_gate_v8_passa_no_v4_sintetico_e_rejeita_mascara_vazia(v4_dir, tmp_path):
    report = _validate(v4_dir, tmp_path / "validation.json")
    v8 = [c for c in report["checks"] if c["gate"] == "V8"]
    assert v8, "gate V8 ausente"
    assert not [c for c in v8 if c["status"] == "FAIL"], v8
    assert any("buffer" in c["detail"].lower() for c in v8)

    # Corrompe um trecho: máscara vazia publicada não pode passar.
    bad = tmp_path / "bad" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    fc["features"][0]["properties"]["stats_regen"]["n_pixels_buffer"] = 0
    fc["features"][0]["properties"]["stats_regen"]["n_pixels_validos"] = 0
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    bad_report = _validate(bad, tmp_path / "bad_validation.json")
    v8_bad = [c for c in bad_report["checks"] if c["gate"] == "V8"]
    assert [c for c in v8_bad if c["status"] == "FAIL"], v8_bad
    assert bad_report["verdict"] == "FAIL"


def test_gate_v9_passa_com_baseline_e_rejeita_ausente_ou_fora_da_estacao(
    v4_dir, tmp_path
):
    report = _validate(v4_dir, tmp_path / "validation.json")
    v9 = [c for c in report["checks"] if c["gate"] == "V9"]
    assert v9, "gate V9 ausente"
    assert not [c for c in v9 if c["status"] == "FAIL"], v9
    assert any("mesma esta" in c["detail"].lower() for c in v9)

    # Baseline ausente no manifest e nos trechos → FAIL.
    bad = tmp_path / "bad" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    manifest = json.loads((bad / "manifest.json").read_text())
    manifest.pop("baseline_window")
    manifest["windows"].pop("baseline")
    (bad / "manifest.json").write_text(json.dumps(manifest))
    fc = json.loads((bad / "reaches.geojson").read_text())
    for f in fc["features"]:
        f["properties"].pop("stats_baseline", None)
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    bad_report = _validate(bad, tmp_path / "bad9_validation.json")
    v9_bad = [c for c in bad_report["checks"] if c["gate"] == "V9"]
    assert [c for c in v9_bad if c["status"] == "FAIL"], v9_bad

    # Baseline em estação errada (verão) → FAIL mesmo presente.
    (bad / "manifest.json").write_text((v4_dir / "manifest.json").read_text())
    manifest = json.loads((bad / "manifest.json").read_text())
    manifest["windows"]["baseline"] = ["2023-01-01", "2023-03-31"]
    manifest["baseline_window"] = ["2023-01-01", "2023-03-31"]
    (bad / "manifest.json").write_text(json.dumps(manifest))
    (bad / "reaches.geojson").write_text((v4_dir / "reaches.geojson").read_text())

    bad_report2 = _validate(bad, tmp_path / "bad9b_validation.json")
    v9_bad2 = [c for c in bad_report2["checks"] if c["gate"] == "V9"]
    assert [c for c in v9_bad2 if c["status"] == "FAIL"], v9_bad2


def test_score_publicado_usa_a_baseline_nao_o_pre(v4_dir):
    from app.services.reaches_service import score_all

    fc = _load(v4_dir, "reaches.geojson")
    raw = [{
        "id": f["properties"]["id"],
        "river_key": f["properties"]["river"],
        "order": f["properties"]["order"],
        "stats_baseline": f["properties"]["stats_baseline"],
        "stats_pre": f["properties"]["stats_pre"],
        "stats_pos": f["properties"]["stats_pos"],
        "stats_regen": f["properties"]["stats_regen"],
        "area_ha": f["properties"]["area_ha"],
    } for f in fc["features"]]
    com = {r["id"]: r for r in score_all(raw)}
    sem = {r["id"]: r for r in score_all(
        [{k: v for k, v in r.items() if k != "stats_baseline"} for r in raw]
    )}

    diferencia = None
    for f in fc["features"]:
        p = f["properties"]
        assert com[p["id"]]["score"] == pytest.approx(p["score"]), p["id"]
        if com[p["id"]]["score"] != sem[p["id"]]["score"]:
            diferencia = p["id"]
    assert diferencia, (
        "o build sintético precisa de baseline diferente do pré para o teste "
        "provar que o score publicado usa a baseline"
    )


def test_artefato_v4_publicado_tem_baseline_2023_e_regen_2026():
    """O payload real versionado precisa carregar a v4 do ticket #6."""
    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    manifest = _load(vdir, "manifest.json")
    assert manifest["windows"]["baseline"] == ["2023-06-01", "2023-08-31"]
    assert manifest["windows"]["regen"] == ["2026-06-01", "2026-08-31"]
    assert manifest["windows"]["regen_2025"] == ["2025-06-01", "2025-08-31"]

    fc = _load(vdir, "reaches.geojson")
    assert len(fc["features"]) == 144
    for f in fc["features"]:
        p = f["properties"]
        baseline = p["stats_baseline"]
        assert baseline["n_pixels_buffer"] > 0
        assert "stats_regen_2025" in p
        exp_risk = max(0.0, min(1.0,
            (p["stats_pos"]["frac_critico"] - baseline["frac_critico"]) * 3.0))
        assert p["components"]["risk"] == pytest.approx(exp_risk, abs=1e-3)

    validation = _load(vdir, "validation.json")
    assert validation["verdicts"]["consistency"]["n_fail"] == 0
    v9 = [c for c in validation["checks"] if c["gate"] == "V9"]
    assert v9 and all(c["status"] != "FAIL" for c in v9)


def test_basins_json_abre_v4_por_padrao():
    doc = json.loads(
        (REPO_ROOT / "frontend" / "public" / "data" / "basins" / "basins.json")
        .read_text()
    )
    taquari = next(b for b in doc if b["basin"] == "taquari")
    assert "v4" in taquari["versions"]
    assert taquari["latest"] == "v4"
    # As quatro versões v5 são previews; a v4 continua abrindo como latest.
    assert taquari.get("preview") == "v5-portfolio"
    assert set(taquari.get("previews") or []) >= {
        "v5-geometria", "v5-sinal", "v5-conectividade", "v5-portfolio"}


def test_validacao_v4_publicada_separa_consistencia_do_crosscheck():
    from collections import Counter

    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    validation = _load(vdir, "validation.json")
    assert validation["gates"] == [
        "V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10", "V11",
        "V12",
    ]
    # O veredito global é FAIL porque o V7 (CBERS) falha no absoluto. A
    # consistência do artefato é publicada separada e não tem FAIL.
    assert validation["verdict"] == "FAIL"
    consistency = validation["verdicts"]["consistency"]
    assert consistency["n_fail"] == 0
    assert consistency["verdict"] == "PASS_WITH_WARNS"
    v7 = validation["verdicts"]["crosscheck_v7"]
    assert v7["n_fail"] == 143
    assert v7["n_warn"] == 2
    assert v7["verdict"] == "FAIL"

    v7_checks = [c for c in validation["checks"] if c["gate"] == "V7"]
    assert any("2026-06-01..2026-08-31" in c["detail"] for c in v7_checks)
    assert any("Spearman 0.226" in c["detail"] for c in v7_checks)

    crosscheck = _load(vdir, "crosscheck.json")
    counts = Counter(r["status"] for r in crosscheck["reaches"])
    assert counts.get("PASS", 0) == 0
    assert counts["WARN"] == 1
    assert counts["FAIL"] == 143
    assert crosscheck["rank_corr_spearman"] == 0.226
    assert crosscheck["window"]["regen"] == ["2026-06-01", "2026-08-31"]
    assert crosscheck["mask_method"] == "rasterized_buffer_polygon"


def test_relatorio_v3_v4_e_evidencia_publicados():
    report = REPO_ROOT / "v2_validation" / "relatorio_v3_v4.md"
    text = report.read_text()
    assert "140 low / 1 medium / 3 high" in text
    assert "0 PASS / 1 WARN / 143 FAIL" in text
    assert "Spearman 0.226" in text
    assert "top-20" in text.lower()
    assert "v3 → v4" in text

    impact = json.loads(
        (REPO_ROOT / "v2_validation" / "evidencias"
         / "taquari_v3_v4_impacto.json").read_text()
    )
    assert impact["summary"]["n_reaches"] == 144
    assert impact["summary"]["rank"]["spearman_v3_v4"] == 0.2676
    assert impact["summary"]["rank"]["top20_overlap"] == 6
    assert impact["summary"]["confidence"]["counts"] == {
        "low": 140, "medium": 1, "high": 3}
    assert len(impact["top20"]) == 20
    assert len(impact["reaches"]) == 144


def test_v4_publica_confianca_e_intervalo_do_escore(v4_dir):
    from collections import Counter

    from app.services.confidence import confidence_label

    fc = _load(v4_dir, "reaches.geojson")
    counts = Counter()
    for f in fc["features"]:
        p = f["properties"]
        for k in ("confidence", "score_ci", "n_cenas_min", "valid_fraction"):
            assert k in p, f"{p['id']}: {k}"
        n_min = min(p["stats_baseline"]["n_cenas"],
                    p["stats_pos"]["n_cenas"],
                    p["stats_regen"]["n_cenas"])
        assert p["n_cenas_min"] == n_min
        assert p["valid_fraction"] == pytest.approx(
            p["stats_regen"]["frac_validos"], abs=1e-4)
        ci = p["score_ci"]
        assert len(ci) == 2
        assert 0.0 <= ci[0] <= ci[1] <= 1.0
        assert p["confidence"] in ("low", "medium", "high")
        assert p["confidence"] == confidence_label(
            p["n_cenas_min"], p["valid_fraction"], ci)
        counts[p["confidence"]] += 1

    summary = _load(v4_dir, "summary.json")
    assert summary["confidence_counts"] == {
        "low": counts["low"], "medium": counts["medium"], "high": counts["high"]}

    methods = _load(v4_dir, "methods.json")
    rule = methods["confidence"]
    assert rule["method"] == "seeded_bootstrap"
    assert rule["valid_fraction_window"] == "regen"
    assert rule["draws"] == 1000
    assert rule["quantiles"] == [5.0, 95.0]
    assert rule["low"]["valid_fraction_lt"] == 0.60
    assert "confidence" in methods["text"].lower()
    manifest = _load(v4_dir, "manifest.json")
    assert manifest["confidence"]["seed"] == 7


def test_bootstrap_do_build_e_reprodutivel_com_a_mesma_seed(tmp_path):
    out_a = tmp_path / "a" / "taquari" / "v4"
    out_b = tmp_path / "b" / "taquari" / "v4"
    for out in (out_a, out_b):
        r = _run_build(out)
        assert r.returncode == 0, r.stderr

    def fingerprint(out):
        fc = _load(out, "reaches.geojson")
        return [(f["properties"]["id"], f["properties"]["score_ci"],
                 f["properties"]["confidence"],
                 f["properties"]["n_cenas_min"]) for f in fc["features"]]

    assert fingerprint(out_a) == fingerprint(out_b)


def test_gate_v10_passa_e_rejeita_confianca_incoerente(v4_dir, tmp_path):
    report = _validate(v4_dir, tmp_path / "validation.json")
    v10 = [c for c in report["checks"] if c["gate"] == "V10"]
    assert v10, "gate V10 ausente"
    assert not [c for c in v10 if c["status"] == "FAIL"], v10
    assert any("coerentes" in c["detail"] for c in v10)

    bad = tmp_path / "bad10" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    p = fc["features"][0]["properties"]
    p["confidence"] = "low" if p["confidence"] != "low" else "high"
    p["n_cenas_min"] = 99
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    bad_report = _validate(bad, tmp_path / "bad10_validation.json")
    v10_bad = [c for c in bad_report["checks"] if c["gate"] == "V10"]
    assert [c for c in v10_bad if c["status"] == "FAIL"], v10_bad
    assert bad_report["verdict"] == "FAIL"


def test_artefato_v4_publicado_tem_confianca_e_ci():
    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    fc = _load(vdir, "reaches.geojson")
    assert len(fc["features"]) == 144
    for f in fc["features"]:
        p = f["properties"]
        assert p["confidence"] in ("low", "medium", "high")
        assert len(p["score_ci"]) == 2
        assert p["n_cenas_min"] == min(
            p["stats_baseline"]["n_cenas"], p["stats_pos"]["n_cenas"],
            p["stats_regen"]["n_cenas"])
    validation = _load(vdir, "validation.json")
    assert validation["verdicts"]["consistency"]["n_fail"] == 0
    v10 = [c for c in validation["checks"] if c["gate"] == "V10"]
    assert v10 and all(c["status"] != "FAIL" for c in v10)
    assert "V10" in validation["gates"]


def _expected_band(score, score_ci, cutoffs):
    from app.services.bands import apply_ci_downgrade, band_for_score

    return apply_ci_downgrade(band_for_score(score, cutoffs), score_ci, cutoffs)


def test_v4_publica_bandas_relativas_e_metodo(v4_dir):
    from collections import Counter

    methods = _load(v4_dir, "methods.json")
    summary = _load(v4_dir, "summary.json")
    fc = _load(v4_dir, "reaches.geojson")

    assert methods["band_method"] == "percentile"
    assert methods["band_shares"] == {
        "Urgente": 0.10, "Alta": 0.25, "Média": 0.40, "Baixa": 0.25}
    meta = methods["bands"]
    assert meta["method"] == "percentile" and meta["relative"] is True
    cutoffs = methods["band_cutoffs"]
    assert cutoffs == meta["cutoffs"]
    assert cutoffs["Baixa"] == 0.0
    assert cutoffs["Média"] < cutoffs["Alta"] < cutoffs["Urgente"]
    # Cortes absolutos da v1–v3 preservados para comparação/reversão.
    assert methods["band_method_absolute"] == "absolute"
    assert methods["band_cutoffs_absolute"] == {
        "Urgente": 0.66, "Alta": 0.40, "Média": 0.20, "Baixa": 0.0}
    assert meta["absolute"]["cutoffs"] == methods["band_cutoffs_absolute"]

    assert summary["band_method"] == "percentile"
    assert summary["band_counts"] == summary["bands"]
    counts = Counter(f["properties"]["band"] for f in fc["features"])
    assert summary["band_counts"] == {
        b: counts.get(b, 0) for b in ("Urgente", "Alta", "Média", "Baixa")}

    downgraded = 0
    for f in fc["features"]:
        p = f["properties"]
        assert p["band_method"] == "percentile"
        band, reason = _expected_band(p["score"], p["score_ci"], cutoffs)
        assert p["band"] == band, p["id"]
        assert p.get("band_reason") == reason, p["id"]
        if reason:
            downgraded += 1
    # O build sintético não tem pixels de buffer: o CI é pontual e não há
    # rebaixamento. O caso de rebaixamento por CI é coberto em test_bands.py.
    assert downgraded == sum(
        1 for f in fc["features"] if f["properties"].get("band_reason"))


def test_gate_v11_valida_distribuicao_e_metodo(v4_dir, tmp_path):
    report = _validate(v4_dir, tmp_path / "validation.json")
    v11 = [c for c in report["checks"] if c["gate"] == "V11"]
    assert v11, "gate V11 ausente"
    assert not [c for c in v11 if c["status"] == "FAIL"], v11
    assert any("percentil" in c["detail"].lower() for c in v11)
    assert "V11" in report["gates"]

    # Método ausente/errado → FAIL.
    bad = tmp_path / "bad11" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    methods = json.loads((bad / "methods.json").read_text())
    methods["band_method"] = "absolute"
    (bad / "methods.json").write_text(json.dumps(methods))

    bad_report = _validate(bad, tmp_path / "bad11_validation.json")
    v11_bad = [c for c in bad_report["checks"] if c["gate"] == "V11"]
    assert [c for c in v11_bad if c["status"] == "FAIL"], v11_bad
    assert bad_report["verdict"] == "FAIL"


def test_gate_v11_rejeita_cortes_que_nao_seguem_a_distribuicao(
    v4_dir, tmp_path
):
    bad = tmp_path / "bad11b" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    methods = json.loads((bad / "methods.json").read_text())
    methods["band_cutoffs"]["Alta"] = 0.01
    methods["bands"]["cutoffs"]["Alta"] = 0.01
    (bad / "methods.json").write_text(json.dumps(methods))

    report = _validate(bad, tmp_path / "bad11b_validation.json")
    v11 = [c for c in report["checks"] if c["gate"] == "V11"]
    assert [c for c in v11 if c["status"] == "FAIL"], v11


def test_gate_v11_rejeita_band_reason_divergente(v4_dir, tmp_path):
    bad = tmp_path / "bad11c" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    p = fc["features"][0]["properties"]
    p["band_reason"] = "ci_crosses_alta_cutoff"
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    report = _validate(bad, tmp_path / "bad11c_validation.json")
    v11 = [c for c in report["checks"] if c["gate"] == "V11"]
    assert [c for c in v11 if c["status"] == "FAIL"], v11


def test_artefato_v4_publicado_tem_bandas_relativas():
    from collections import Counter

    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    methods = _load(vdir, "methods.json")
    summary = _load(vdir, "summary.json")
    fc = _load(vdir, "reaches.geojson")
    assert len(fc["features"]) == 144
    assert methods["band_method"] == "percentile"
    cutoffs = methods["band_cutoffs"]
    counts = Counter()
    for f in fc["features"]:
        p = f["properties"]
        band, reason = _expected_band(p["score"], p["score_ci"], cutoffs)
        assert p["band"] == band
        assert p.get("band_reason") == reason
        counts[p["band"]] += 1
    # As quatro bandas ficam populadas no payload real.
    assert all(counts[b] > 0 for b in ("Urgente", "Alta", "Média", "Baixa"))
    assert summary["band_counts"] == {
        b: counts[b] for b in ("Urgente", "Alta", "Média", "Baixa")}

    validation = _load(vdir, "validation.json")
    assert validation["verdicts"]["consistency"]["n_fail"] == 0
    v11 = [c for c in validation["checks"] if c["gate"] == "V11"]
    assert v11 and all(c["status"] != "FAIL" for c in v11)
    assert "V11" in validation["gates"]


def test_reaches_from_reusa_geometrias_da_v3_sem_osm():
    from jobs.build_basin import load_reaches_geojson

    reaches = load_reaches_geojson(
        BACKEND / "data" / "basins" / "taquari" / "v3" / "reaches.geojson"
    )
    assert len(reaches) == 144
    assert len({r["id"] for r in reaches}) == 144
    for r in reaches:
        assert r["geometry"]["type"] in ("LineString", "MultiLineString")
        assert r["river_key"] == "rio_taquari"
        assert r["centroid"] and len(r["centroid"]) == 2
        assert r["area_ha"] > 0 and r["length_m"] > 0


def _sensitivity_reaches(v4_dir: Path):
    fc = _load(v4_dir, "reaches.geojson")
    return [
        {"id": f["properties"]["id"], "components": f["properties"]["components"]}
        for f in fc["features"]
    ]


def test_v4_publica_sensibilidade_dos_pesos_no_artefato(v4_dir, tmp_path):
    from app.services.sensitivity import sensitivity_report, sensitivity_summary

    methods = _load(v4_dir, "methods.json")
    meta = methods["sensitivity"]
    assert meta["method"] == "dirichlet_weights"
    assert meta["draws"] == 1000
    assert meta["concentration"] == 50.0
    assert meta["seed"] == 7
    assert meta["top_n"] == 20
    assert meta["rank_stability_threshold"] == 0.90
    assert "top-20" in meta["rank_stability_definition"]

    # Com 8 trechos sintéticos o top-20 é a lista inteira: nenhum sai do
    # top-20 (overlap 1), mas a ordem interna ainda pode trocar (tau < 1).
    summary = meta["summary"]
    assert summary["top20_overlap_mean"] == 1.0
    assert 0.0 < summary["kendall_tau_mean"] <= 1.0
    assert summary["top20_robust"] == "robust"
    assert summary["n_rank_unstable"] == 0
    assert summary["rank_unstable_ids"] == []

    report = _validate(v4_dir, tmp_path / "validation.json")
    assert "V12" in report["gates"]
    v12 = [c for c in report["checks"] if c["gate"] == "V12"]
    assert v12 and all(c["status"] != "FAIL" for c in v12)
    sensitivity = report["sensitivity"]
    assert len(sensitivity["reaches"]) == N_REACHES
    assert sensitivity["top20_overlap_mean"] == 1.0
    assert sensitivity["effective_top_n"] == N_REACHES
    assert 0.0 < sensitivity["kendall_tau_mean"] <= 1.0
    assert sensitivity["n_rank_unstable"] == 0
    recomputed = sensitivity_report(_sensitivity_reaches(v4_dir), seed=7)
    assert sensitivity_summary(recomputed) == summary
    assert sensitivity["reaches"] == recomputed["reaches"]


def test_gate_v12_rejeita_resumo_de_sensibilidade_incoerente(v4_dir, tmp_path):
    bad = tmp_path / "bad12" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    methods = json.loads((bad / "methods.json").read_text())
    methods["sensitivity"]["summary"]["top20_overlap_mean"] = 0.10
    (bad / "methods.json").write_text(json.dumps(methods))

    report = _validate(bad, tmp_path / "bad12_validation.json")
    v12 = [c for c in report["checks"] if c["gate"] == "V12"]
    assert [c for c in v12 if c["status"] == "FAIL"], v12
    assert report["verdict"] == "FAIL"


def test_sensibilidade_reproduz_com_a_mesma_seed(tmp_path):
    out_a = tmp_path / "a" / "taquari" / "v4"
    out_b = tmp_path / "b" / "taquari" / "v4"
    for out in (out_a, out_b):
        r = _run_build(out)
        assert r.returncode == 0, r.stderr

    a = _load(out_a, "methods.json")["sensitivity"]
    b = _load(out_b, "methods.json")["sensitivity"]
    assert a == b


def test_artefato_v4_publicado_tem_sensibilidade():
    from app.services.sensitivity import sensitivity_report, sensitivity_summary

    vdir = BACKEND / "data" / "basins" / "taquari" / "v4"
    methods = _load(vdir, "methods.json")
    validation = _load(vdir, "validation.json")
    fc = _load(vdir, "reaches.geojson")

    meta = methods["sensitivity"]
    assert meta["method"] == "dirichlet_weights"
    assert meta["draws"] == 1000
    assert meta["seed"] == 42
    assert meta["top_n"] == 20
    assert "sensibilidade dos pesos" in methods["text"].lower()

    reaches = [
        {"id": f["properties"]["id"], "components": f["properties"]["components"]}
        for f in fc["features"]
    ]
    report = sensitivity_report(reaches, seed=meta["seed"])
    assert meta["summary"] == sensitivity_summary(report)
    assert 0.0 <= meta["summary"]["top20_overlap_mean"] <= 1.0
    assert -1.0 <= meta["summary"]["kendall_tau_mean"] <= 1.0
    assert meta["summary"]["top20_robust"] == "robust"
    assert meta["summary"]["n_rank_unstable"] > 0

    assert validation["verdicts"]["consistency"]["n_fail"] == 0
    assert "V12" in validation["gates"]
    v12 = [c for c in validation["checks"] if c["gate"] == "V12"]
    assert v12 and all(c["status"] != "FAIL" for c in v12)
    sensitivity = validation["sensitivity"]
    assert len(sensitivity["reaches"]) == 144
    assert sensitivity["top20_overlap_mean"] == meta["summary"]["top20_overlap_mean"]
    assert sensitivity["kendall_tau_mean"] == meta["summary"]["kendall_tau_mean"]
    assert {r["id"] for r in sensitivity["rank_unstable"]} == set(
        meta["summary"]["rank_unstable_ids"])
    assert sensitivity["reaches"] == report["reaches"]


def test_no_scenes_nao_publica_zeros_silenciosos(v4_dir, tmp_path):
    from jobs.build_basin import no_scenes_stats

    stats = no_scenes_stats([-52.0, -29.5, -51.9, -29.4])
    assert stats["no_scenes"] is True
    assert stats["status"] == "no_scenes"
    assert stats["n_cenas"] == 0
    for key in ("ndvi_mean", "frac_critico", "frac_moderado", "frac_validos"):
        assert key not in stats, key

    bad = tmp_path / "bad_noscenes" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    fc["features"][0]["properties"]["stats_regen"] = stats
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    report = _validate(bad, tmp_path / "bad_noscenes_validation.json")
    v2 = [c for c in report["checks"] if c["gate"] == "V2"]
    assert [c for c in v2 if c["status"] == "FAIL"
            and "no_scenes" in c["detail"]], v2
    assert report["verdict"] == "FAIL"


def test_artefato_v4_publica_rank_stability_por_trecho(v4_dir, tmp_path):
    fc = _load(v4_dir, "reaches.geojson")
    for f in fc["features"]:
        p = f["properties"]
        for key in ("rank_stability", "rank_unstable", "baseline_rank"):
            assert key in p, f"{p['id']}: {key}"
        assert 0.0 <= p["rank_stability"] <= 1.0

    report = _validate(v4_dir, tmp_path / "validation.json")
    v12 = [c for c in report["checks"] if c["gate"] == "V12"]
    assert v12 and all(c["status"] != "FAIL" for c in v12), v12
    assert any("reconciliado por trecho" in c["detail"] for c in v12)


def test_gate_v12_rejeita_rank_stability_divergente(v4_dir, tmp_path):
    bad = tmp_path / "bad12_rank" / "taquari" / "v4"
    bad.parent.mkdir(parents=True)
    bad.mkdir()
    for name in ("reaches.geojson", "summary.json", "methods.json",
                 "manifest.json"):
        (bad / name).write_text((v4_dir / name).read_text())
    fc = json.loads((bad / "reaches.geojson").read_text())
    p = fc["features"][0]["properties"]
    p["rank_stability"] = round(1.0 - float(p["rank_stability"]), 4)
    (bad / "reaches.geojson").write_text(json.dumps(fc))

    report = _validate(bad, tmp_path / "bad12_rank_validation.json")
    v12 = [c for c in report["checks"] if c["gate"] == "V12"]
    assert [c for c in v12 if c["status"] == "FAIL"
            and "rank_stability" in c["detail"]], v12
    assert report["verdict"] == "FAIL"


def test_build_sr_usa_a_janela_regen_do_manifest(tmp_path):
    from jobs.build_sr import LEGACY_WINDOW, resolve_window

    v4 = tmp_path / "v4"
    v4.mkdir()
    (v4 / "manifest.json").write_text(json.dumps({
        "mask_method": "rasterized_buffer_polygon",
        "windows": {"regen": ["2026-06-01", "2026-08-31"]},
    }))
    assert resolve_window(v4, None, None, "v4") == (
        "2026-06-01", "2026-08-31", "manifest.windows.regen")
    assert resolve_window(v4, "2025-01-01", "2025-02-01", "v4")[2] == "cli"

    v3 = tmp_path / "v3"
    v3.mkdir()
    assert resolve_window(v3, None, None, "v3") == (
        LEGACY_WINDOW[0], LEGACY_WINDOW[1], "fallback_2025_legacy")

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(SystemExit, match="fallback 2025"):
        resolve_window(empty, None, None, "v4")
