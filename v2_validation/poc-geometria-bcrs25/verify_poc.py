#!/usr/bin/env python3
"""Verificação read-only dos artefatos do PoC (evidência Atesto).

Decisão aplicada: 5 rios principais com classe 100 m; 5 pequenos sem classe
APP e com buffer 25 m apenas exploratório; nenhum 30/50 m legal.
Confere também o teste 2 m independente do dono (Taquari/Antas/Castelhano).
"""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GPKG = HERE / "poc_geometria_bcrs25.gpkg"
CSV = HERE / "poc_geometria_bcrs25.csv"
CSV_OWNER = HERE / "poc_geometria_bcrs25_validacao_dono.csv"
JSON = HERE / "poc_geometria_bcrs25.json"
FIG = HERE / "figura_poc_geometria_bcrs25.png"
REGIME_CSV = HERE / "poc_regime_144.csv"
REGIME_JSON = HERE / "poc_regime_144.json"
GEOMETRIA = ROOT / "docs/v6/geometria.md"
SPEC = ROOT / "docs/v6/00-spec.md"
REPORT = ROOT / "docs/v6/poc-geometria-bcrs25.md"


def main() -> None:
    for path in (
        GPKG, CSV, CSV_OWNER, JSON, FIG, REGIME_CSV, REGIME_JSON,
        GEOMETRIA, SPEC, REPORT,
    ):
        assert path.exists(), f"ausente: {path}"
    assert FIG.stat().st_size > 500_000, "figura ausente/pequena"

    layers = {
        "reaches": 10,
        "channel": 10,
        "buffer": 10,
        "buffer_left": 10,
        "buffer_right": 10,
        "validation_points": 2,
        "validation_profiles": 24,
    }
    nonnull = {"channel": 9, "buffer": 9, "buffer_left": 7, "buffer_right": 7}
    for layer, n in layers.items():
        g = gpd.read_file(GPKG, layer=layer)
        assert len(g) == n, f"{layer}: {len(g)} != {n}"
        assert g.crs is not None and g.crs.to_epsg() == 31982, f"{layer}: CRS {g.crs}"
        if layer in nonnull:
            assert g.geometry.notna().sum() == nonnull[layer], (
                f"{layer}: {g.geometry.notna().sum()} geometrias != {nonnull[layer]}"
            )
        print(f"ok {layer:20s} {len(g):2d} nonnull={g.geometry.notna().sum():2d} EPSG:{g.crs.to_epsg()}")

    channels = gpd.read_file(GPKG, layer="channel")
    assert (channels.status_geom == "sem_agua").sum() == 1, "R10 deve ser sem_agua"
    assert channels[channels.id == "R10"].geometry.isna().all(), "R10 deve ter geometria nula"

    df = pd.read_csv(CSV)
    assert len(df) == 10
    main = df[df.tipo == "principal"]
    small = df[df.tipo == "pequeno"]
    assert len(main) == 5 and len(small) == 5
    assert set(main.classe_app_m.dropna().unique()) == {100.0}, "principal != 100 m"
    assert main.buffer_m.eq(100.0).all(), "buffer principal != 100 m"
    assert main.buffer_tipo.eq("classe_100m_legal").all()
    assert small.classe_app_m.isna().all(), "pequeno não pode ter classe APP"
    assert small.buffer_m.eq(25.0).all(), "buffer pequeno != 25 m"
    assert small[small.status_geom != "sem_agua"].buffer_tipo.eq(
        "exploratorio_25m_nao_legal").all()
    assert small[small.status_geom == "sem_agua"].buffer_tipo.eq("sem_agua").all()
    assert 30 not in set(df.classe_app_m.dropna()), "30 m não pode aparecer"
    assert 50 not in set(df.classe_app_m.dropna()), "50 m não pode aparecer como classe"
    assert df[df.id == "R10"].status_geom.iloc[0] == "sem_agua"
    assert df[df.id == "R08"].validacao_2m_dono_resultado.iloc[0] == "falhou"
    assert df[df.id == "R01"].validacao_2m_dono_mediana_m.iloc[0] == 2.0
    assert df[df.id == "R03"].validacao_2m_dono_mediana_m.iloc[0] == 2.0

    owner = pd.read_csv(CSV_OWNER)
    assert len(owner) == 3
    got = {r["id"]: (r["mediana_m"], r["p90_m"], r["resultado"]) for _, r in owner.iterrows()}
    assert got == {"R01": (2.0, 20.0, "aprovado"),
                   "R03": (2.0, 35.0, "aprovado"),
                   "R08": (107.0, 123.0, "falhou")}, got

    d = json.loads(JSON.read_text(encoding="utf-8"))
    assert len(d["reaches"]) == 10
    assert len(d["validation"]) == 2
    assert len(d["validation_owner"]) == 3
    assert d["method"]["s2_date"] == "2026-08-01/2026-08-02"
    assert d["source"]["cbers"]["date"] == "2026-07-19"
    assert "sem classe APP" in d["fallback"]["small_class"]
    vals = {v["id"]: v for v in d["validation"]}
    assert set(vals) == {"R01", "R04"}
    expected = {"R01": (6.0, 15.1), "R04": (9.1, 17.0)}
    for rid, (med, mx) in expected.items():
        assert abs(vals[rid]["erro_mediana_m"] - med) < 0.2, (rid, vals[rid])
        assert abs(vals[rid]["erro_max_m"] - mx) < 0.2, (rid, vals[rid])

    # Filtro de regime (IN SEMA 06/2026): 144 trechos da v4.
    reg = pd.read_csv(REGIME_CSV)
    assert len(reg) == 144, f"regime: {len(reg)} != 144"
    assert reg.id.nunique() == 144, "regime: ids duplicados"
    assert set(reg.regime_status) <= {
        "perene", "intermitente", "efemero", "desconhecido",
        "permanente_ou_temporario",
    }, set(reg.regime_status)
    assert set(reg.regime_source) == {"base_hidrica_sema"}, set(reg.regime_source)
    assert set(reg.app_devida) <= {"sim", "nao", "pendente"}, set(reg.app_devida)
    assert set(reg.regime_confidence) <= {"alta", "media", "baixa"}
    assert reg.regime_date.eq("2026-12-08").all(), "regime_date != 2026-12-08"
    assert reg[reg.app_devida == "sim"].regime_status.eq(
        "permanente_ou_temporario").all()
    assert reg[reg.app_devida == "pendente"].regime_status.eq(
        "desconhecido").all()
    assert reg[reg.app_devida == "nao"].regime_status.eq("efemero").all()
    assert (reg.app_devida_ha + reg.app_potencial_ha + reg.app_efemero_ha
            - reg.app_base_ha).abs().max() < 0.011, "regime: área não fecha"
    unknown_ids = set(reg[reg.regime_status == "desconhecido"].id)
    assert unknown_ids == {
        "reach_6a888cfc28", "reach_42e089c6ad",
        "reach_8925310867", "reach_344a2809b6",
    }, unknown_ids

    rd = json.loads(REGIME_JSON.read_text(encoding="utf-8"))
    assert rd["schema"] == "poc_regime_144/v1"
    assert rd["n_reaches"] == 144 and len(rd["reaches"]) == 144
    s = rd["summary"]
    assert s["n_permanente_ou_temporario"] == 140, s
    assert s["n_desconhecido"] == 4, s
    assert s["n_efemero"] == 0, s
    assert s["n_mixed"] == 4, s
    assert s["app_base_ha"] == 2614.95, s
    assert s["app_devida_ha"] == 2534.95, s
    assert s["app_potencial_ha"] == 80.0, s
    assert s["app_efemero_ha"] == 0.0, s
    assert s["area_check_ha"] == 2614.95, s
    assert rd["source"]["field"] == "regime"
    assert rd["source"]["layer"] == "Trecho_drenagem_IN_SEMA_06_2026"
    assert rd["source"]["service"].startswith(
        "https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/")
    assert rd["source"]["query"]["http_status"] == 200
    assert rd["source"]["query"]["accessed_at"].startswith("2026-12-08")
    assert rd["coverage_gap"]["uncovered_features"] == 25, rd["coverage_gap"]
    assert rd["poc_10"]["n_100m"] == 5 and rd["poc_10"]["n_sem_classe"] == 5

    spec = SPEC.read_text(encoding="utf-8")
    for term in (
        "R1", "R2", "R3", "R4", "R5", "IN SEMA 06/2026",
        "regime_status", "regime_source", "regime_date",
        "regime_confidence", "app_devida", "app_potencial_ha",
    ):
        assert term in spec, f"spec sem {term!r}"
    report = REPORT.read_text(encoding="utf-8")
    assert "Filtro de regime" in report or "filtro de regime" in report
    assert "2534,95" in report or "2534.95" in report
    assert "80,00" in report or "80.00" in report

    print("ok regime: 144 trechos; 140 permanente/temporário, 4 desconhecido, 0 efêmero")
    print("ok APP devida 2534,95 ha vs potencial 80,00 ha (base v4 2614,95 ha)")
    print("ok filtro anterior à classe: 5x100 m + 5 sem classe inalterados")
    print("ok classes: 5x100 m legais + 5 pequenos sem classe; nenhum 30/50 m")
    print("ok buffers: 5x100 m legais + 4x25 m exploratórios + 1 sem água")
    print("ok teste do dono: Taquari 2,0/20; Antas 2,0/35; Castelhano 107/123")
    print("OK")


if __name__ == "__main__":
    main()
