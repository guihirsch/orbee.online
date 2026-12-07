#!/usr/bin/env python3
"""Verificação read-only dos artefatos do PoC (evidência Atesto).

Não refaz a aquisição S2/PAN; valida o que foi commitado:
  - 10 trechos, 5 principais e 5 pequenos;
  - 10 polígonos de canal, 10 buffers e 10 buffer_left/right;
  - classes {100: 5, 50: 5}, nenhum 30 m;
  - 3 pontos primários de validação + 1 extra, com os números medidos;
  - figura e JSON/CSV presentes.

Uso: python verify_poc.py
"""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
GPKG = HERE / "poc_geometria_bcrs25.gpkg"
CSV = HERE / "poc_geometria_bcrs25.csv"
JSON = HERE / "poc_geometria_bcrs25.json"
FIG = HERE / "figura_poc_geometria_bcrs25.png"


def main() -> None:
    assert GPKG.exists(), f"GPKG ausente: {GPKG}"
    assert CSV.exists(), f"CSV ausente: {CSV}"
    assert JSON.exists(), f"JSON ausente: {JSON}"
    assert FIG.exists() and FIG.stat().st_size > 500_000, "figura ausente/pequena"

    layers = {
        "reaches": 10,
        "channel": 10,
        "buffer": 10,
        "buffer_left": 10,
        "buffer_right": 10,
        "validation_points": 4,
        "validation_profiles": 38,
    }
    for layer, n in layers.items():
        g = gpd.read_file(GPKG, layer=layer)
        assert len(g) == n, f"{layer}: {len(g)} != {n}"
        assert g.crs is not None and g.crs.to_epsg() == 31982, f"{layer}: CRS {g.crs}"
        print(f"ok {layer:20s} {len(g):2d} EPSG:{g.crs.to_epsg()}")

    reaches = gpd.read_file(GPKG, layer="reaches")
    channel = gpd.read_file(GPKG, layer="channel")
    left = gpd.read_file(GPKG, layer="buffer_left")
    right = gpd.read_file(GPKG, layer="buffer_right")
    assert len(reaches[reaches.tipo == "principal"]) == 5
    assert len(reaches[reaches.tipo == "pequeno"]) == 5
    assert channel.area.min() > 500.0, "polígono de canal muito pequeno"
    assert left.area.min() > 0 and right.area.min() > 0

    df = pd.read_csv(CSV)
    assert len(df) == 10
    assert set(df.tipo) == {"principal", "pequeno"}
    assert df.classe_app_m.value_counts().to_dict() == {100: 5, 50: 5}
    assert 30 not in set(df.classe_app_m), "30 m não pode aparecer"
    assert df.largura_mediana_m.between(20.0, 200.0).all()
    assert df[df.tipo == "principal"].largura_mediana_m.min() >= 50.0
    assert df[df.tipo == "pequeno"].largura_mediana_m.max() < 50.0

    d = json.loads(JSON.read_text(encoding="utf-8"))
    assert len(d["reaches"]) == 10
    assert d["method"]["s2_date"] == "2026-08-01/2026-08-02"
    assert d["source"]["cbers"]["date"] == "2026-07-19"
    vals = {v["id"]: v for v in d["validation"]}
    assert set(vals) == {"R01", "R04", "R06", "R09"}
    expected = {
        "R01": (6.0, 15.1),
        "R04": (9.1, 17.0),
        "R06": (15.1, 41.4),
        "R09": (42.9, 47.8),
    }
    for rid, (med, mx) in expected.items():
        assert abs(vals[rid]["erro_mediana_m"] - med) < 0.2, (rid, vals[rid])
        assert abs(vals[rid]["erro_max_m"] - mx) < 0.2, (rid, vals[rid])
    assert sum(1 for v in vals.values() if v["primary"]) == 3
    assert all(v["aceite_15m"] is False for v in vals.values())
    print("ok validação: R01/R04/R06 primários + R09 extra; máximos > 15 m")
    print("ok classes: 5x100 m, 5x50 m, nenhum 30 m")
    print("OK")


if __name__ == "__main__":
    main()
