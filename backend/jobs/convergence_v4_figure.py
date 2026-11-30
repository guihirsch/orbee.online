"""Figura da convergência da v4 (ticket #17)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from PIL import Image  # noqa: E402
from shapely import wkt  # noqa: E402

BAND_COLORS = {
    "Urgente": "#B42318",
    "Alta": "#D97706",
    "Média": "#CA8A04",
    "Baixa": "#2F6B4F",
}
GROUP_COLORS = {
    "floresta": (76, 145, 94),
    "campo": (214, 188, 116),
    "agro": (237, 222, 142),
    "silvicultura": (122, 89, 0),
    "nao_vegetado": (180, 180, 180),
    "agua": (180, 210, 235),
    "nodata": (255, 255, 255),
}
GROUP_HEX = {
    key: "#%02X%02X%02X" % value for key, value in GROUP_COLORS.items()
}
SHORT = {
    "mapbiomas_agro_intenso": "MapBiomas\nagro intenso",
    "mapbiomas_transicao": "MapBiomas\ntransição",
    "alertas_mapbiomas": "Alertas\n200 m",
    "hansen_perda_bin": "Hansen\nperda bin.",
    "car_cobertura_alta": "CAR\ncobertura alta",
    "hansen_perda": "Hansen\nperda",
    "mapbiomas_perda": "MapBiomas\ntransição",
    "mapbiomas_floresta": "MapBiomas\nfloresta (−)",
    "car_cobertura_bloco": "CAR\ncobertura",
}


def _cover(mapbiomas_image: Image.Image) -> np.ndarray:
    array = np.asarray(mapbiomas_image.convert("RGBA"))
    height, width = array.shape[:2]
    hexes = np.array(
        ["#%02X%02X%02X" % tuple(pixel[:3])
         for pixel in array.reshape(-1, 4)]
    ).reshape(height, width)
    out = np.full((height, width, 3), 255, dtype=np.uint8)
    for color, group in {
        "#1F8D49": "floresta",
        "#007785": "floresta",
        "#7DC975": "floresta",
        "#228C70": "floresta",
        "#04381D": "floresta",
        "#02D659": "floresta",
        "#D6BC74": "campo",
        "#86B074": "campo",
        "#519799": "campo",
        "#81DBBF": "campo",
        "#FFAA5F": "campo",
        "#FC8114": "campo",
        "#AD5100": "campo",
        "#FFEFC3": "agro",
        "#EDDE8E": "agro",
        "#E974ED": "agro",
        "#C27BA0": "agro",
        "#F5B3C8": "agro",
        "#DB7093": "agro",
        "#C71585": "agro",
        "#FF69B4": "agro",
        "#F54CA9": "agro",
        "#D082DE": "agro",
        "#D68FE2": "agro",
        "#9932CC": "agro",
        "#9065D0": "agro",
        "#E6CCFF": "agro",
        "#7A5900": "silvicultura",
        "#D4271E": "nao_vegetado",
        "#FFA07A": "nao_vegetado",
        "#9C0027": "nao_vegetado",
        "#757272": "nao_vegetado",
        "#403D3E": "nao_vegetado",
        "#DB4D4F": "nao_vegetado",
        "#2532E4": "agua",
        "#091077": "agua",
    }.items():
        out[(hexes == color) & (array[:, :, 3] > 0)] = GROUP_COLORS[group]
    return out


def _bar_with_ci(ax, labels, estimates, lows, highs, colors, title):
    positions = np.arange(len(labels))
    values = [0.0 if value is None else float(value) for value in estimates]
    errors = np.array(
        [
            [
                max(0.0, value - (low if low is not None else value)),
                max(0.0, (high if high is not None else value) - value),
            ]
            for value, low, high in zip(values, lows, highs)
        ]
    ).T
    ax.bar(
        positions,
        values,
        color=colors,
        edgecolor="#2f4538",
        linewidth=0.6,
        yerr=errors if len(values) else None,
        capsize=3,
        error_kw={"elinewidth": 0.8, "ecolor": "#2f4538"},
    )
    ax.set_xticks(positions)
    ax.set_xticklabels(labels, fontsize=8)
    ax.set_ylim(0, 1.02)
    ax.set_ylabel("valor")
    ax.set_title(title, fontsize=10, loc="left")
    ax.grid(axis="y", alpha=0.25)
    for index, value in enumerate(values):
        ax.text(index, min(1.0, value + 0.04), f"{value:.2f}",
                ha="center", va="bottom", fontsize=7)


def make_figure(
    artifact: Mapping[str, Any],
    *,
    reaches: Sequence[Mapping[str, Any]],
    alerts: Mapping[str, Any],
    osm: Mapping[str, Any],
    mapbiomas: Mapping[str, Any],
    car: Sequence[Mapping[str, Any]],
    cache_dir: Path,
    out_path: Path,
    mapbiomas_bbox: Sequence[float],
) -> None:
    fig = plt.figure(figsize=(16, 10), constrained_layout=True)
    grid = fig.add_gridspec(2, 3, height_ratios=[1.15, 1.0])

    # --- mapa -------------------------------------------------------------
    ax_map = fig.add_subplot(grid[0, 0])
    image_path = Path(cache_dir) / "mapbiomas_11_2025.png"
    if image_path.exists():
        cover = _cover(Image.open(image_path))
        minx, miny, maxx, maxy = mapbiomas_bbox
        ax_map.imshow(
            cover,
            extent=[minx, maxx, miny, maxy],
            origin="upper",
            alpha=0.85,
            zorder=0,
        )
    for band, color in BAND_COLORS.items():
        points = [
            reach["centroid"] for reach in reaches if reach["band"] == band
        ]
        if points:
            ax_map.scatter(
                [point[0] for point in points],
                [point[1] for point in points],
                s=18,
                c=color,
                edgecolor="white",
                linewidth=0.4,
                label=band,
                zorder=3,
            )
    raw_alerts_path = Path(cache_dir) / "mapbiomas_alerts_raw.json"
    if raw_alerts_path.exists():
        for alert in json.loads(raw_alerts_path.read_text())[:23]:
            try:
                geometry = wkt.loads(alert["geometryWkt"])
                if geometry.geom_type == "MultiPolygon":
                    for polygon in geometry.geoms:
                        x, y = polygon.exterior.xy
                        ax_map.plot(x, y, color="#B42318", linewidth=0.7,
                                    alpha=0.9, zorder=2)
                else:
                    x, y = geometry.exterior.xy
                    ax_map.plot(x, y, color="#B42318", linewidth=0.7,
                                alpha=0.9, zorder=2)
            except Exception:
                continue
    if osm.get("status") == "used":
        raw_osm_path = Path(cache_dir) / "osm_landuse_raw.json"
        if raw_osm_path.exists():
            elements = json.loads(raw_osm_path.read_text()).get("elements", [])
            # Elementos de `out geom` não têm center; usa o primeiro ponto.
            points = []
            for element in elements:
                center = element.get("center")
                if center:
                    points.append((center["lon"], center["lat"]))
                elif element.get("geometry"):
                    first = element["geometry"][0]
                    points.append((first["lon"], first["lat"]))
            if points:
                ax_map.scatter(
                    [point[0] for point in points],
                    [point[1] for point in points],
                    s=2,
                    c="#555555",
                    alpha=0.35,
                    zorder=1,
                    label="OSM landuse",
                )
    # Blocos CAR: quadrado no centroide, cor = cobertura, tamanho = n imóveis.
    for block in artifact["per_block"]:
        car_block = block.get("car", {})
        coverage = car_block.get("coverage_frac")
        if coverage is None:
            continue
        ax_map.scatter(
            [block["centroid"][0]],
            [block["centroid"][1]],
            s=20 + 0.35 * (car_block.get("n_properties") or 0),
            marker="s",
            facecolor=plt.cm.YlGnBu(min(1.0, 0.25 + coverage * 0.75)),
            edgecolor="#2f4538",
            linewidth=0.4,
            alpha=0.75,
            zorder=2,
        )
    ax_map.set_xlim(mapbiomas_bbox[0], mapbiomas_bbox[2])
    ax_map.set_ylim(mapbiomas_bbox[1], mapbiomas_bbox[3])
    ax_map.set_title(
        "a) v4 no território: bandas, alertas e contexto", fontsize=10, loc="left"
    )
    ax_map.set_xlabel("lon")
    ax_map.set_ylabel("lat")
    handles = [
        Line2D([0], [0], marker="o", color="w", markerfacecolor=color,
               markersize=5, label=band)
        for band, color in BAND_COLORS.items()
    ] + [
        Patch(facecolor=GROUP_HEX["floresta"], label="MapBiomas floresta"),
        Patch(facecolor=GROUP_HEX["agro"], label="MapBiomas agro"),
        Patch(facecolor=GROUP_HEX["agua"], label="água"),
        Line2D([0], [0], color="#B42318", lw=1, label="alerta"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor="#7fb3d5",
               markersize=5, label="bloco CAR"),
        Line2D([0], [0], marker="o", color="w", markerfacecolor="#555555",
               markersize=3, label="OSM landuse"),
    ]
    ax_map.legend(
        handles=handles, loc="lower left", fontsize=6, framealpha=0.9, ncol=2
    )

    # --- IoU --------------------------------------------------------------
    ax_iou = fig.add_subplot(grid[0, 1])
    iou_names = [
        "mapbiomas_agro_intenso",
        "mapbiomas_transicao",
        "alertas_mapbiomas",
        "hansen_perda_bin",
        "car_cobertura_alta",
    ]
    iou_refs = [
        artifact["references"][name] for name in iou_names
        if name in artifact["references"]
    ]
    _bar_with_ci(
        ax_iou,
        [SHORT.get(name, name) for name in iou_names if name in artifact["references"]],
        [ref["iou"]["estimate"] for ref in iou_refs],
        [ref["iou"]["ci"][0] for ref in iou_refs],
        [ref["iou"]["ci"][1] for ref in iou_refs],
        ["#1F8D49", "#7A5900", "#B42318", "#D97706", "#2F6B4F"][
            : len(iou_refs)
        ],
        "b) IoU do conjunto (Urgente+Alta)",
    )

    # --- precisão de alerta ----------------------------------------------
    ax_prec = fig.add_subplot(grid[0, 2])
    alert = artifact["alert_precision_by_band"]
    labels = list(alert.keys())
    _bar_with_ci(
        ax_prec,
        labels,
        [alert[key]["precision"] for key in labels],
        [None for _ in labels],
        [None for _ in labels],
        ["#B42318", "#D97706", "#7A5900"][: len(labels)],
        "c) precisão contra alerta (200 m)",
    )
    for index, key in enumerate(labels):
        stats = alert[key]
        ax_prec.text(
            index,
            0.05,
            f"tp {stats['tp']}/{stats['n_predicted']}",
            ha="center",
            fontsize=7,
            color="white",
        )

    # --- rank -------------------------------------------------------------
    ax_rank = fig.add_subplot(grid[1, 0])
    rank_names = [
        "hansen_perda",
        "mapbiomas_perda",
        "mapbiomas_floresta",
        "car_cobertura_bloco",
    ]
    rank_refs = [
        artifact["references"][name] for name in rank_names
        if name in artifact["references"]
    ]
    _bar_with_ci(
        ax_rank,
        [SHORT.get(name, name) for name in rank_names if name in artifact["references"]],
        [ref["rank"]["spearman"] for ref in rank_refs],
        [ref["bootstrap"]["spearman"]["ci"][0] for ref in rank_refs],
        [ref["bootstrap"]["spearman"]["ci"][1] for ref in rank_refs],
        ["#D97706", "#7A5900", "#1F8D49", "#2F6B4F"][: len(rank_refs)],
        "d) Spearman (IC por bloco)",
    )

    # --- CAR --------------------------------------------------------------
    ax_car = fig.add_subplot(grid[1, 1])
    blocks = sorted(artifact["per_block"], key=lambda row: row["block_id"])
    labels = [row["block_id"].replace("b", "") for row in blocks]
    values = [
        row["car"].get("coverage_frac") or 0.0 for row in blocks
    ]
    colors = [
        "#2F6B4F" if row["car"].get("status") == "ok" else "#B42318"
        for row in blocks
    ]
    ax_car.barh(np.arange(len(blocks)), values, color=colors, alpha=0.85)
    ax_car.set_yticks(np.arange(len(blocks)))
    ax_car.set_yticklabels(labels, fontsize=6)
    ax_car.set_xlim(0, 1)
    ax_car.set_xlabel("cobertura CAR no bloco")
    ax_car.set_title(
        "e) CAR agregado por bloco (k≥5; sem imóvel)",
        fontsize=10,
        loc="left",
    )
    for index, row in enumerate(blocks):
        ax_car.text(
            min(0.98, values[index] + 0.02),
            index,
            f"{row['car'].get('n_properties')}",
            va="center",
            fontsize=6,
        )

    # --- sensibilidade ----------------------------------------------------
    ax_sens = fig.add_subplot(grid[1, 2])
    for name, color in [
        ("mapbiomas_agro_intenso", "#1F8D49"),
        ("mapbiomas_transicao", "#7A5900"),
        ("alertas_mapbiomas", "#B42318"),
        ("hansen_perda", "#D97706"),
    ]:
        values = artifact["block_sensitivity"].get(name)
        if not values:
            continue
        x = [item["block_size_m"] / 1000 for item in values]
        y = [item["estimate"] for item in values]
        low = [item["ci"][0] for item in values]
        high = [item["ci"][1] for item in values]
        ax_sens.plot(x, y, marker="o", color=color, label=SHORT.get(name, name))
        ax_sens.fill_between(x, low, high, color=color, alpha=0.12)
    ax_sens.set_xlabel("bloco (km)")
    ax_sens.set_ylabel("estimativa")
    ax_sens.set_ylim(0, 1)
    ax_sens.set_title("f) sensibilidade ao bloco", fontsize=10, loc="left")
    ax_sens.grid(alpha=0.25)
    ax_sens.legend(fontsize=6, loc="best")

    statuses = {source["name"]: source["status"] for source in artifact["sources"]}
    fig.text(
        0.01,
        -0.02,
        "Convergência ≠ acurácia · score v4 inalterado · "
        f"MapBiomas: {statuses.get('mapbiomas')} · "
        f"Alertas: {statuses.get('mapbiomas_alerta')} · "
        f"Hansen/GFW: {statuses.get('hansen_gfw')} · "
        f"SOS: {statuses.get('sos_mata_atlantica')} · "
        f"GLAD/RADD: {statuses.get('glad_radd')} · "
        f"CAR: {statuses.get('car_sicar')} · "
        f"OSM: {statuses.get('osm_landuse')}",
        fontsize=7,
        color="#333333",
        va="top",
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=160, bbox_inches="tight")
    plt.close(fig)
