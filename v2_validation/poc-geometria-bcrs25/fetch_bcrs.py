#!/usr/bin/env python3
"""Gera reaches_input.gpkg a partir da BCRS25 (Trecho_Drenagem v1.0, 2018).

A BCRS25 é pública no portal da SEMA/FEPAM e tem CC BY-NC 4.0 BR
(IEDE/RS) para as camadas de hidrografia, além do Termo de Compromisso de
Uso (uso em projetos, vedada comercialização sem autorização, crédito
obrigatório; base bruta não redistribuída). Fonte:
http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip

O zip tem ~1,7 GB; a camada Trecho_Drenagem é a maior. Para reproduzir:
  1. baixe o zip e extraia Secao_1_Hidrografia/Trecho_Drenagem.{shp,shx,dbf,prj}
     para <raw-dir>/raw/Secao_1_Hidrografia/;
  2. rode:
     python fetch_bcrs.py --raw-dir <raw-dir> --out reaches_input.gpkg

O script lê só o bbox do Taquari/Antas (43 mil segmentos de 1,58 milhão) e
recorta 10 trechos de 2–4 km. Não baixa nem redistribui a base.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import geopandas as gpd
import pyogrio
from shapely.geometry import Point
from shapely.ops import linemerge, substring, unary_union

# id, nome, cx, cy (EPSG:31982), comprimento alvo (km), tipo, label
REACHES = [
    ("R01", "Rio Taquari", 407400, 6745100, 4.0, "principal", "Taquari — Lajeado (âncora)"),
    ("R02", "Rio Taquari", 416656, 6773890, 4.0, "principal", "Taquari — médio (âncora)"),
    ("R03", "Rio das Antas", 431500, 6781500, 4.0, "principal", "Antas (âncora)"),
    ("R04", "Rio Forqueta", 402075, 6746355, 4.0, "principal", "Forqueta (âncora)"),
    ("R05", "Rio Taquari", 403259, 6726189, 4.0, "principal", "Taquari — Bom Retiro do Sul"),
    ("R06", "Arroio Boa Vista", 425670, 6740443, 2.0, "pequeno", "Arroio Boa Vista"),
    ("R07", "Arroio Coqueiro", 403997, 6774386, 2.0, "pequeno", "Arroio Coqueiro"),
    ("R08", "Arroio Castelhano", 390922, 6725505, 2.5, "pequeno", "Arroio Castelhano"),
    ("R09", "Arroio da Seca", 423385, 6752672, 2.0, "pequeno", "Arroio da Seca"),
    ("R10", "Arroio Estrela", 418412, 6735602, 2.0, "pequeno", "Arroio Estrela"),
]
BBOX = (-52.4, -30.0, -51.4, -29.0)


def reach_line(g: gpd.GeoDataFrame, name: str, cx: float, cy: float, target_km: float) -> gpd.GeoSeries:
    p = Point(cx, cy)
    s = g[g["nome"] == name]
    s = s[s.distance(p) <= 10_000]
    if s.empty:
        raise ValueError(f"sem {name} perto de {cx},{cy}")
    merged = linemerge(unary_union(list(s.geometry)))
    comps = list(merged.geoms) if merged.geom_type == "MultiLineString" else [merged]
    line = min(comps, key=lambda l: l.distance(p))
    L = line.length
    target = min(target_km * 1000.0, L)
    if L <= target:
        return line
    d = line.project(p)
    start = max(0.0, d - target / 2.0)
    end = min(L, start + target)
    start = max(0.0, end - target)
    return substring(line, start, end)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-dir", default="/home/ghirsch/.cache/orbee-poc-bcrs25")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "reaches_input.gpkg"))
    args = ap.parse_args()
    shp = Path(args.raw_dir) / "raw/Secao_1_Hidrografia/Trecho_Drenagem.shp"
    if not shp.exists():
        raise SystemExit(
            f"shapefile não encontrado: {shp}\n"
            "Baixe http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip "
            "e extraia Trecho_Drenagem.* para raw/Secao_1_Hidrografia/."
        )
    info = pyogrio.read_info(str(shp))
    print("BCRS25:", info["fields"], "features:", info["features"], "CRS:", info["crs"])
    g = pyogrio.read_dataframe(
        str(shp), bbox=BBOX, columns=["nome"], read_geometry=True
    ).to_crs(31982)
    rows = []
    for rid, name, cx, cy, tkm, tipo, label in REACHES:
        line = reach_line(g, name, cx, cy, tkm)
        rows.append(
            dict(id=rid, nome=name, tipo=tipo, label=label, target_km=tkm,
                 cx=cx, cy=cy, length_m=round(line.length, 1), geometry=line)
        )
        print(f"{rid} {name} {line.length:.0f} m")
    out = gpd.GeoDataFrame(rows, crs=31982)
    out.to_file(args.out, driver="GPKG", layer="reaches_input")
    print("escrito", args.out, len(out))


if __name__ == "__main__":
    main()
