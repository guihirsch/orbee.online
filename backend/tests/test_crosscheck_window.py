"""Ticket #10 — crosscheck na janela do score e checkpoint/resume.

Sem rede: valida a escolha de janela (manifest vs fallback legado), o
checkpoint JSONL e o gate V7 lendo a janela `regen` publicada.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from jobs.build_crosscheck import (  # noqa: E402
    LEGACY_WINDOW,
    Checkpoint,
    resolve_window,
)

REGEN_2026 = ("2026-06-01", "2026-08-31")


def test_resolve_window_le_manifest_e_exige_regen_na_v4():
    manifest = {"mask_method": "rasterized_buffer_polygon",
                "windows": {"regen": list(REGEN_2026)}}
    assert resolve_window(manifest, "v4") == (REGEN_2026, "manifest.windows.regen")

    # v1–v3 não declaram `regen`: mantém a janela legada 2025 (artefatos v3).
    assert resolve_window({}, "v3") == (LEGACY_WINDOW, "fallback_2025_legacy")

    # v4 sem a janela não pode cair em 2025 em silêncio.
    with pytest.raises(ValueError, match="fallback 2025"):
        resolve_window({"mask_method": "rasterized_buffer_polygon"}, "v4")


def test_checkpoint_resume_e_recusa_janela_diferente(tmp_path):
    path = tmp_path / "ck.jsonl"
    sig = {"version": "v4", "window": list(REGEN_2026)}
    ck = Checkpoint(path, sig)
    ck.add({"id": "a", "status": "PASS"})
    ck.add({"id": "b", "status": "FAIL"})

    resumed = Checkpoint(path, sig)
    assert set(resumed.records) == {"a", "b"}

    # Linha final truncada (interrupção) não invalida o checkpoint.
    with path.open("a") as fh:
        fh.write('{"id": "c", "sta')
    again = Checkpoint(path, sig)
    assert set(again.records) == {"a", "b"}

    with pytest.raises(SystemExit, match="janela/máscara diferente"):
        Checkpoint(path, {"version": "v4", "window": list(LEGACY_WINDOW)})


def _build_v4(tmp: Path) -> Path:
    out = tmp / "taquari" / "v4"
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "build_basin.py"),
         "--basin", "taquari", "--synthetic", "8", "--seed", "7",
         "--out", str(out)],
        capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    return out


def _write_crosscheck(vdir: Path, window, available=True) -> None:
    fc = json.loads((vdir / "reaches.geojson").read_text())
    reaches = [{
        "id": f["properties"]["id"], "status": "PASS",
        "s2_ndvi_mean": 0.4, "cbers_ndvi_mean": 0.38,
        "delta_ndvi_mean": -0.02, "s2_frac_critico": 0.3,
        "cbers_frac_critico": 0.32, "delta_frac_critico": 0.02,
        "scene_ids": ["CBERS_TEST"], "window": list(window),
    } for f in fc["features"]]
    doc = {
        "window": {"regen": list(window)},
        "status": "OK" if available else "WARN",
        "availability": {
            "available": available,
            "note": ("CBERS_TEST na janela" if available
                     else "sem cenas na janela; 2025 NÃO foi reutilizado"),
        },
        "rank_corr_spearman": 0.9,
        "reaches": reaches,
    }
    (vdir / "crosscheck.json").write_text(json.dumps(doc))


def _validate(vdir: Path, report: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(BACKEND / "jobs" / "validate_basin.py"),
         "--basin", "taquari", "--version", "v4",
         "--data-root", str(vdir.parents[1]),
         "--out", str(report)],
        capture_output=True, text=True,
    )
    assert report.is_file(), r.stderr
    return json.loads(report.read_text())


def test_v7_le_a_janela_regen_e_nao_aceita_2025_em_silencio(tmp_path):
    vdir = _build_v4(tmp_path)
    report = _validate(vdir, tmp_path / "validation.json")
    v7 = [c for c in report["checks"] if c["gate"] == "V7"]
    assert any(c["status"] == "WARN" and "sem crosscheck.json" in c["detail"]
               for c in v7)

    _write_crosscheck(vdir, REGEN_2026)
    report = _validate(vdir, tmp_path / "validation2.json")
    v7 = [c for c in report["checks"] if c["gate"] == "V7"]
    assert any(c["status"] == "PASS" and "janela regen" in c["detail"]
               for c in v7), v7

    _write_crosscheck(vdir, LEGACY_WINDOW)
    report = _validate(vdir, tmp_path / "validation3.json")
    v7 = [c for c in report["checks"] if c["gate"] == "V7"]
    assert any(c["status"] == "WARN" and "não cobre a janela" in c["detail"]
               for c in v7), v7

    _write_crosscheck(vdir, REGEN_2026, available=False)
    report = _validate(vdir, tmp_path / "validation4.json")
    v7 = [c for c in report["checks"] if c["gate"] == "V7"]
    assert any(c["status"] == "WARN" and "CBERS indisponível" in c["detail"]
               for c in v7), v7
    assert any("2025 NÃO foi reutilizado" in c["detail"] for c in v7)
