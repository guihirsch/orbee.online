#!/usr/bin/env python3
"""Figura de conferencia da Fase 1: mapa dos 500 trechos por tier/ordem.

Le o CSV de resultados versionado e as linhas congeladas
(``reaches_input.gpkg``); contorno da bacia a partir do shapefile
BCRS25 local (cache fora do repo), se presente.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
RAW_BASIN = "/home/ghirsch/.cache/orbee-poc-bcrs25/raw/Secao_1_Hidrografia/Bacia_Hidrografica.shp"
ORDER_COLORS = {9: "#084594", 8: "#2171b5", 7: "#4292c6", 6: "#9ecae1"}
ORDER_LW = {9: 2.0, 8: 1.6, 7: 1.2, 6: 0.9}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", default=str(HERE / "fase1_500.csv"))
    ap.add_argument("--reaches", default=str(HERE / "reaches_input.gpkg"))
    ap.add_argument("--basin-shp", default=RAW_BASIN)
    ap.add_argument("--out", default=str(HERE / "figura_mapa_500.png"))
    args = ap.parse_args()

    import pandas as pd

    res = pd.read_csv(args.results).set_index("reach_id")
    reaches = gpd.read_file(args.reaches, layer="reaches")
    reaches["ordem"] = reaches["reach_id"].map(res["ordem"])
    reaches["tier"] = reaches["reach_id"].map(res["tier"])

    fig, ax = plt.subplots(figsize=(16, 10), constrained_layout=True)
    basin_path = Path(args.basin_shp)
    if basin_path.exists():
        basin = gpd.read_file(basin_path)
        basin = basin[basin["nome"] == "Taquari-Antas"].to_crs(31982)
        basin.plot(ax=ax, facecolor="#f2f2f2", edgecolor="#888888", lw=0.8, zorder=1)
    else:
        print(f"aviso: bacia nao encontrada em {basin_path}; mapa sem contorno")

    handles = []
    for ordem in (6, 7, 8, 9):
        sub = reaches[(reaches["tier"] == "Tier1") & (reaches["ordem"] == ordem)]
        sub.plot(ax=ax, color=ORDER_COLORS[ordem], lw=ORDER_LW[ordem], zorder=3)
        handles.append(Line2D([], [], color=ORDER_COLORS[ordem], lw=2.2,
                              label=f"Tier 1 — ordem {ordem} (n={len(sub)})"))
    t0 = reaches[reaches["tier"] == "Tier0"]
    t0.plot(ax=ax, color="#c51b8a", lw=2.4, zorder=4)
    handles.append(Line2D([], [], color="#c51b8a", lw=2.4, label=f"Tier 0 — Rio Taquari, janela dos 144 (n={len(t0)})"))

    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title(
        "Fase 1 conservadora — 500 trechos congelados (BCRS25 Trecho_Drenagem_Ordem, EPSG:31982)\n"
        "515,814 km · Tier 0 = 80 · Tier 1 = 420 (ordem 9: 103, 8: 33, 7: 240, 6: 44)",
        fontsize=13,
    )
    ax.legend(handles=handles, loc="lower left", fontsize=10, framealpha=0.95)
    ax.set_xlabel("")
    ax.set_ylabel("")
    # barra de escala 50 km (coordenadas projetadas) + norte
    minx, miny, maxx, maxy = reaches.total_bounds
    x0 = minx + 0.52 * (maxx - minx)
    y0 = miny + 0.03 * (maxy - miny)
    ax.plot([x0, x0 + 50000], [y0, y0], color="black", lw=2.5, solid_capstyle="butt", zorder=5)
    ax.text(x0 + 25000, y0 + 2500, "50 km", ha="center", va="bottom", fontsize=10)
    ax.annotate("N ↑", xy=(maxx - 0.03 * (maxx - minx), maxy - 0.04 * (maxy - miny)),
                ha="center", va="center", fontsize=12, fontweight="bold")
    fig.savefig(args.out, dpi=170, bbox_inches="tight")
    plt.close(fig)
    print(f"figura salva: {args.out} ({Path(args.out).stat().st_size/1024:.0f} KB)")


if __name__ == "__main__":
    main()
