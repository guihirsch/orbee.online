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
GEOMETRIA = ROOT / "docs/v6/geometria.md"


def main() -> None:
    for path in (GPKG, CSV, CSV_OWNER, JSON, FIG, GEOMETRIA):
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

    print("ok classes: 5x100 m legais + 5 pequenos sem classe; nenhum 30/50 m")
    print("ok buffers: 5x100 m legais + 4x25 m exploratórios + 1 sem água")
    print("ok teste do dono: Taquari 2,0/20; Antas 2,0/35; Castelhano 107/123")
    print("OK")


if __name__ == "__main__":
    main()
