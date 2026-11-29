"""Ticket #18 — modo campo: acesso, lugar, áreas protegidas, declive e export.

Seam de artefato: o `field.json` publicado é aditivo e indexado pelo `id` do
trecho; o `reaches.geojson` da v4 continua byte a byte com o hash congelado.
Seam de função pura: distância/acesso, localidade, área protegida, declive e
export GPX/GeoJSON sem rede nem raster.
"""

import hashlib
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from app.services import field_mode as fm  # noqa: E402

V4_BACKEND = BACKEND / "data" / "basins" / "taquari" / "v4"
V4_FRONTEND = (
    REPO_ROOT / "frontend" / "public" / "data" / "basins" / "taquari" / "v4"
)
GPX_NS = "{http://www.topografix.com/GPX/1/1}"

# Congelamento da v4 (docs/v5/03-congelamento-v4.md). O modo campo não pode
# alterar nenhum destes arquivos.
FROZEN_V4 = {
    "manifest.json": (
        "8be075fe5becca048511970ccad63b333b244db9120b0cd5647d8d5438f8d155"
    ),
    "methods.json": (
        "f8e5fd383765c42ade22d9ac8f717b15b4b84b7e7e602576a605ff5c4e807e03"
    ),
    "reaches.geojson": (
        "bca8c7c181b119b5f2994c8a80f09bc30e5a488e220887c677b08c8197160e1b"
    ),
    "summary.json": (
        "c7563ba688cc8e179e3a12529565dd2522f4592474a5376ed809d75fe738945e"
    ),
    "crosscheck.json": (
        "e935c72a3b64a8d3c45fbbf75e7e2a0d7cd32283bd9e247bdf07e049c7092160"
    ),
    "validation.json": (
        "fcfd0909f8b7d8a1c957669bd5ddc2b73cecbb2ffd26dbeea9475fb2424d9a69"
    ),
    "sr_summary.json": (
        "5431abbca278ea11c72244793bf1612e903fd7dc3d42b9c3f6478c2f2d5e2879"
    ),
}


def _reach(coordinates):
    return {"type": "LineString", "coordinates": coordinates}


def _feature(rid="reach_test", coordinates=None, **props):
    return {
        "type": "Feature",
        "properties": {
            "id": rid,
            "river": "rio_taquari",
            "length_m": 500.0,
            "score": 0.77,
            "band": "Urgente",
            **props,
        },
        "geometry": _reach(coordinates or [[-52.0, -29.5], [-52.0, -29.495]]),
    }


def _flat_sampler(_lon, _lat):
    return 100.0


def _grade_sampler(pct: float):
    def sampler(_lon, lat):
        return (lat + 29.5) * 111_000 * (pct / 100.0)

    return sampler


# ---------------------------------------------------------------------------
# Acesso


def test_access_filters_classes_and_reports_distance():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    ways = [
        {
            "osm_id": 1,
            "highway": "footway",
            "geometry": [[-52.0, -29.499], [-52.0, -29.4995]],
        },
        {
            "osm_id": 2,
            "highway": "track",
            "name": "Trilha",
            "geometry": [[-52.001, -29.499], [-52.001, -29.497]],
        },
    ]
    out = fm.nearest_access(reach, ways)
    assert out is not None
    assert out["highway"] == "track"
    assert out["name"] == "Trilha"
    assert out["highway_label"] == "trilha/estrada vicinal"
    assert out["distance_m"] == pytest.approx(96.5, abs=2.0)
    assert out["centroid_distance_m"] >= out["distance_m"]
    assert len(out["point"]) == 2 and len(out["snap"]) == 2
    assert out["walk_geometry"] == [out["snap"], out["point"]]
    assert out["osm_id"] == 2


def test_access_uses_shortest_approach_not_only_centroid():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    ways = [
        {   # ~96 m do início e ~550 m do centroide
            "osm_id": 10,
            "highway": "unclassified",
            "geometry": [[-51.999, -29.5001], [-51.999, -29.4999]],
        },
        {   # ~19 m do fim do trecho
            "osm_id": 11,
            "highway": "track",
            "geometry": [[-51.9998, -29.4951], [-51.9998, -29.4949]],
        },
    ]
    out = fm.nearest_access(reach, ways)
    assert out is not None
    assert out["highway"] == "track"
    assert out["distance_m"] < 30
    assert out["centroid_distance_m"] > 200


def test_access_crossing_road_has_zero_distance():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    ways = [{
        "osm_id": 12,
        "highway": "residential",
        "geometry": [[-52.001, -29.4975], [-51.999, -29.4975]],
    }]
    out = fm.nearest_access(reach, ways)
    assert out is not None
    assert out["distance_m"] == 0.0
    assert out["point"] == out["snap"]


def test_access_collinear_disjoint_is_not_zero():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    ways = [{
        "osm_id": 14,
        "highway": "track",
        "geometry": [[-52.0, -29.49], [-52.0, -29.488]],
    }]
    out = fm.nearest_access(reach, ways)
    assert out is not None
    assert out["distance_m"] > 500


def test_access_returns_none_when_no_class_road():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    ways = [{
        "osm_id": 13,
        "highway": "footway",
        "geometry": [[-52.0, -29.497], [-52.0, -29.498]],
    }]
    assert fm.nearest_access(reach, ways) is None


# ---------------------------------------------------------------------------
# Localidade e áreas protegidas


def test_nearest_place_ignores_suburb_and_keeps_distance():
    places = [
        {"osm_id": 1, "name": "Centro", "place": "suburb",
         "point": [-52.0, -29.4975]},
        {"osm_id": 2, "name": "Lajeado", "place": "town",
         "point": [-51.96, -29.46]},
        {"osm_id": 3, "name": "Povoado", "place": "hamlet",
         "point": [-52.002, -29.498]},
    ]
    out = fm.nearest_place([-52.0, -29.4975], places)
    assert out["name"] == "Povoado"
    assert out["type"] == "hamlet"
    assert out["distance_m"] == pytest.approx(201.4, abs=2.0)
    muni = fm.nearest_place(
        [-52.0, -29.4975],
        places,
        place_types=fm.MUNICIPALITY_TYPES,
        max_distance_m=80_000,
    )
    assert muni["name"] == "Lajeado"
    assert muni["type"] == "town"


def test_protected_areas_inside_near_and_far():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    inside_ring = [
        [-52.001, -29.501],
        [-51.999, -29.501],
        [-51.999, -29.494],
        [-52.001, -29.494],
        [-52.001, -29.501],
    ]
    # ~300 m a leste do trecho
    near_ring = [
        [-51.9965, -29.499],
        [-51.9955, -29.499],
        [-51.9955, -29.498],
        [-51.9965, -29.498],
        [-51.9965, -29.499],
    ]
    far_ring = [
        [-51.9, -29.5],
        [-51.899, -29.5],
        [-51.899, -29.499],
        [-51.9, -29.499],
        [-51.9, -29.5],
    ]
    areas = [
        {"osm_type": "way", "osm_id": 1, "name": "Dentro",
         "category": "protected_area", "rings": [inside_ring]},
        {"osm_type": "way", "osm_id": 2, "name": None,
         "category": "nature_reserve", "rings": [near_ring]},
        {"osm_type": "way", "osm_id": 3, "name": "Longe",
         "category": "nature_reserve", "rings": [far_ring]},
    ]
    out = fm.protected_areas_near(reach, areas, max_distance_m=2_000)
    assert [a["name"] for a in out] == ["Dentro", None]
    assert out[0]["inside"] is True and out[0]["distance_m"] == 0
    assert out[1]["inside"] is False
    assert 100 < out[1]["distance_m"] < 500
    assert out[1]["label"] == "Reserva natural"


# ---------------------------------------------------------------------------
# Declive (DEM injetado)


def test_slope_profile_classes_and_median_resilience():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])  # ~555 m

    flat = fm.slope_profile(reach, _flat_sampler)
    assert flat["status"] == "ok"
    assert flat["class"] == "plano"
    assert flat["median_pct"] == 0.0

    suave = fm.slope_profile(reach, _grade_sampler(5.0))
    assert suave["class"] == "suave"
    assert suave["median_pct"] == pytest.approx(5.0, abs=0.2)

    ingreme = fm.slope_profile(reach, _grade_sampler(12.0))
    assert ingreme["class"] == "ingreme"
    assert ingreme["median_pct"] == pytest.approx(12.0, abs=0.2)

    # Um único spike de DEM não pode transformar um trecho plano em íngreme.
    def spiky(_lon, lat):
        base = (lat + 29.5) * 111_000 * 0.01
        return base + (30.0 if -29.4985 < lat < -29.498 else 0.0)

    robust = fm.slope_profile(reach, spiky)
    assert robust["class"] == "plano"
    assert robust["median_pct"] < 3
    assert robust["max_pct"] > 50


def test_slope_unavailable_registers_ticket_24():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    out = fm.slope_profile(reach, None)
    assert out["status"] == "unavailable"
    assert out["pending_ticket"] == 24
    assert "median_pct" not in out
    partial = fm.slope_profile(reach, lambda _lon, _lat: None)
    assert partial["status"] == "unavailable"
    assert partial["pending_ticket"] == 24


def test_access_slope_uses_connector():
    access = {
        "snap": [-52.0, -29.5],
        "point": [-52.0, -29.495],
    }
    out = fm.access_slope(access, _grade_sampler(4.0))
    assert out["status"] == "ok"
    assert out["class"] == "suave"
    assert out["length_m"] == pytest.approx(555, abs=5)


# ---------------------------------------------------------------------------
# Coordenadas e export


def test_reach_coords_start_middle_end():
    coords = fm.reach_coords(_reach([[-52.0, -29.5], [-52.0, -29.495]]))
    assert coords["start"] == [-52.0, -29.5]
    assert coords["end"] == [-52.0, -29.495]
    assert coords["middle"][1] == pytest.approx(-29.4975, abs=1e-5)
    assert coords["centroid"][1] == pytest.approx(-29.4975, abs=1e-5)


def _field_reach():
    reach = _reach([[-52.0, -29.5], [-52.0, -29.495]])
    access = fm.nearest_access(reach, [{
        "osm_id": 2,
        "highway": "track",
        "name": "Trilha",
        "geometry": [[-52.001, -29.499], [-52.001, -29.497]],
    }])
    access["slope"] = fm.access_slope(access, _grade_sampler(4.0))
    return {
        "coords": fm.reach_coords(reach),
        "access": access,
        "place": {"name": "Povoado", "type": "hamlet", "distance_m": 201.0},
        "municipality": {"name": "Lajeado", "type": "town", "distance_m": 5000.0},
        "protected_areas": [],
        "slope": fm.slope_profile(reach, _grade_sampler(2.0)),
    }


def test_gpx_export_is_valid_and_blind():
    feature = _feature()
    field_reach = _field_reach()
    gpx = fm.field_gpx(feature, field_reach)
    root = ET.fromstring(gpx)
    assert root.tag == f"{GPX_NS}gpx"
    assert root.attrib["version"] == "1.1"
    waypoints = root.findall(f".//{GPX_NS}wpt")
    names = [w.find(f"{GPX_NS}name").text for w in waypoints]
    assert names == ["Início", "Meio", "Fim", "Centroide", "Acesso"]
    points = root.findall(f".//{GPX_NS}trkpt")
    assert len(points) == 2
    assert points[0].attrib["lat"] == "-29.5"
    assert points[0].attrib["lon"] == "-52.0"
    text = gpx.lower()
    assert "score" not in text
    assert "urgente" not in text
    assert "band" not in text
    assert "trilha" in text


def test_geojson_export_is_valid_and_blind():
    feature = _feature()
    field_reach = _field_reach()
    doc = fm.field_geojson(feature, field_reach)
    parsed = json.loads(json.dumps(doc))
    assert parsed["type"] == "FeatureCollection"
    assert len(parsed["features"]) == 1
    props = parsed["features"][0]["properties"]
    assert props["id"] == "reach_test"
    assert props["kind"] == "orbee-field-reach"
    for key in ("score", "band", "components", "stats_regen"):
        assert key not in props
    assert props["access"]["highway"] == "track"
    assert props["slope"]["status"] == "ok"
    assert parsed["features"][0]["geometry"]["type"] == "LineString"


# ---------------------------------------------------------------------------
# Montagem do artefato


def _osm_elements():
    return [
        {
            "type": "way",
            "id": 100,
            "tags": {"highway": "track", "name": "Trilha do vale"},
            "geometry": [
                {"lat": -29.499, "lon": -52.001},
                {"lat": -29.497, "lon": -52.001},
            ],
        },
        {
            "type": "way",
            "id": 101,
            "tags": {"highway": "footway"},
            "geometry": [
                {"lat": -29.499, "lon": -52.0},
                {"lat": -29.498, "lon": -52.0},
            ],
        },
        {
            "type": "node",
            "id": 200,
            "lat": -29.498,
            "lon": -52.002,
            "tags": {"place": "hamlet", "name": "Povoado"},
        },
        {
            "type": "node",
            "id": 201,
            "lat": -29.46,
            "lon": -51.96,
            "tags": {"place": "town", "name": "Lajeado"},
        },
        {
            "type": "way",
            "id": 300,
            "tags": {"leisure": "nature_reserve"},
            "geometry": [
                {"lat": -29.501, "lon": -52.001},
                {"lat": -29.501, "lon": -51.999},
                {"lat": -29.494, "lon": -51.999},
                {"lat": -29.494, "lon": -52.001},
                {"lat": -29.501, "lon": -52.001},
            ],
        },
    ]


def test_parse_overpass_separates_layers():
    parsed = fm.parse_overpass(_osm_elements())
    assert [w["highway"] for w in parsed["ways"]] == ["track"]
    assert {p["name"] for p in parsed["places"]} == {"Povoado", "Lajeado"}
    assert len(parsed["protected"]) == 1
    assert parsed["protected"][0]["category"] == "nature_reserve"


def test_build_field_payload_contract_and_fallback():
    reaches = {
        "type": "FeatureCollection",
        "features": [_feature("reach_a"), _feature("reach_b")],
    }
    doc = fm.build_field_payload(
        reaches,
        _osm_elements(),
        basin="taquari",
        version="v4",
        dem_sampler=_grade_sampler(3.0),
        generated_at="2026-11-29T00:00:00+00:00",
        osm_meta={"timestamp_osm_base": "2026-11-29T00:00:00Z"},
    )
    assert doc["schema_version"] == 1
    assert doc["kind"] == "orbee-field-mode"
    assert doc["counts"] == {
        "reaches": 2,
        "with_access": 2,
        "with_place": 2,
        "with_protected_area": 2,
        "with_slope": 2,
    }
    assert doc["sources"]["osm"]["license"] == "ODbL 1.0"
    assert doc["sources"]["dem"]["status"] == "ok"
    assert doc["sources"]["dem"]["pending_ticket"] is None
    assert doc["methods"]["access"]["highway_classes"] == list(fm.ACCESS_HIGHWAYS)
    for rid, r in doc["reaches"].items():
        assert set(r) == {
            "coords", "access", "place", "municipality",
            "protected_areas", "slope",
        }
        assert r["access"]["highway"] == "track"
        assert r["access"]["slope"]["status"] == "ok"
        assert r["slope"]["class"] == "suave"
        assert r["place"]["name"] == "Povoado"
        assert r["municipality"]["name"] == "Lajeado"
        assert r["protected_areas"][0]["inside"] is True
        assert "score" not in r and "band" not in r

    sem_dem = fm.build_field_payload(
        reaches,
        _osm_elements(),
        basin="taquari",
        version="v4",
        dem_sampler=None,
    )
    assert sem_dem["counts"]["with_slope"] == 0
    assert sem_dem["sources"]["dem"]["status"] == "unavailable"
    assert sem_dem["sources"]["dem"]["pending_ticket"] == 24
    for r in sem_dem["reaches"].values():
        assert r["slope"]["status"] == "unavailable"
        assert r["slope"]["pending_ticket"] == 24
        assert r["access"]["slope"]["status"] == "unavailable"
        assert r["access"]["slope"]["pending_ticket"] == 24


def test_build_field_cli_with_osm_fixture(tmp_path):
    reaches = {
        "type": "FeatureCollection",
        "features": [_feature("reach_cli")],
    }
    reaches_path = tmp_path / "reaches.geojson"
    reaches_path.write_text(json.dumps(reaches))
    osm_path = tmp_path / "osm.json"
    osm_path.write_text(json.dumps({"elements": _osm_elements()}))
    out = tmp_path / "field.json"
    r = subprocess.run(
        [
            sys.executable,
            str(BACKEND / "jobs" / "build_field.py"),
            "--basin", "taquari",
            "--version", "v4",
            "--reaches", str(reaches_path),
            "--osm-fixture", str(osm_path),
            "--out", str(out),
            "--no-dem",
            "--quiet",
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stderr
    doc = json.loads(out.read_text())
    assert doc["counts"]["reaches"] == 1
    assert doc["counts"]["with_access"] == 1
    assert doc["counts"]["with_slope"] == 0
    assert doc["sources"]["dem"]["pending_ticket"] == 24
    assert doc["reaches"]["reach_cli"]["access"]["highway"] == "track"
    assert doc["reaches"]["reach_cli"]["slope"]["status"] == "unavailable"


# ---------------------------------------------------------------------------
# Artefato publicado e congelamento da v4


def test_published_field_artifact_matches_v4_and_frontend():
    field = json.loads((V4_BACKEND / "field.json").read_text())
    reaches = json.loads((V4_BACKEND / "reaches.geojson").read_text())
    ids = [f["properties"]["id"] for f in reaches["features"]]
    assert field["schema_version"] == 1
    assert field["kind"] == "orbee-field-mode"
    assert field["basin"] == "taquari" and field["version"] == "v4"
    assert field["methods_version"] == "f2-2026-11"
    assert set(field["reaches"]) == set(ids)
    assert field["counts"]["reaches"] == 144 == len(ids)
    assert field["counts"]["with_access"] == 144
    assert field["counts"]["with_place"] == 144
    assert field["counts"]["with_slope"] == 144
    assert field["counts"]["with_protected_area"] >= 1
    assert "ODbL" in field["sources"]["osm"]["license"]
    assert "OpenStreetMap" in field["attribution"]
    assert "DEM" in field["attribution"]

    for rid, r in field["reaches"].items():
        assert set(r) == {
            "coords", "access", "place", "municipality",
            "protected_areas", "slope",
        }
        assert set(r["coords"]) == {"start", "middle", "end", "centroid"}
        access = r["access"]
        assert access["highway"] in fm.ACCESS_HIGHWAYS
        assert 0 <= access["distance_m"] <= 20_000
        assert len(access["point"]) == 2 and len(access["snap"]) == 2
        assert access["walk_geometry"] == [access["snap"], access["point"]]
        assert 0 <= access["centroid_distance_m"] <= 20_000
        assert access["slope"] is None or access["slope"]["status"] in (
            "ok", "unavailable")
        assert r["place"]["name"]
        assert r["place"]["type"] in fm.PLACE_TYPES
        assert isinstance(r["protected_areas"], list)
        for area in r["protected_areas"]:
            assert area["category"] in fm.PROTECTED_CATEGORIES
            assert area["distance_m"] >= 0
        slope = r["slope"]
        assert slope["status"] == "ok"
        assert slope["class"] in ("plano", "suave", "ingreme")
        assert 0 <= slope["median_pct"] <= 100
        assert slope["median_pct"] <= slope["max_pct"] + 1e-9
        assert slope["source"] == "dem_30m"

    mirror = V4_FRONTEND / "field.json"
    assert mirror.read_bytes() == (V4_BACKEND / "field.json").read_bytes()


def test_v4_frozen_data_hashes_unchanged():
    for name, expected in FROZEN_V4.items():
        for directory in (V4_BACKEND, V4_FRONTEND):
            data = (directory / name).read_bytes()
            assert hashlib.sha256(data).hexdigest() == expected, (
                f"{directory / name} foi alterado pelo modo campo"
            )


def test_api_serves_field_artifact(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.v2.api import router
    from app.core import config as config_mod

    monkeypatch.setattr(
        config_mod.settings,
        "JOBS_DATA_DIR",
        str(BACKEND / "data" / "basins"),
    )
    app = FastAPI()
    app.include_router(router, prefix="/api/v2")
    client = TestClient(app)

    r = client.get("/api/v2/field", params={"basin": "taquari", "version": "v4"})
    assert r.status_code == 200
    doc = r.json()
    assert doc["kind"] == "orbee-field-mode"
    assert len(doc["reaches"]) == 144

    sem = client.get("/api/v2/field", params={"basin": "taquari", "version": "v1"})
    assert sem.status_code == 404
