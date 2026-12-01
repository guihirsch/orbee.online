"""Registro basins.json e varredura de manifest da API v2 (sem rede)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.basins_registry import register_version  # noqa: E402


def _doc(path: Path):
    return json.loads(path.read_text())


def test_registro_ordena_versoes_e_nao_deixa_congelada_em_preview(tmp_path):
    path = tmp_path / "basins.json"
    for version in ("v5-geometria", "v5-sinal", "v5-portfolio"):
        register_version(path, "taquari", version, kind="preview")
    entry = _doc(path)[0]
    assert entry["versions"] == [
        "v1", "v2", "v3", "v4", "v5-geometria", "v5-sinal", "v5-portfolio"]
    assert entry["previews"] == [
        "v5-geometria", "v5-sinal", "v5-portfolio"]
    assert entry["preview"] == "v5-portfolio"
    assert entry["latest"] == "v4"

    register_version(path, "taquari", "v5", kind="frozen")
    entry = _doc(path)[0]
    assert entry["versions"] == [
        "v1", "v2", "v3", "v4", "v5", "v5-geometria", "v5-sinal",
        "v5-portfolio"]
    assert entry["frozen"] == ["v5"]
    assert entry["candidate"] == "v5"
    assert "v5" not in entry["previews"]
    assert entry["preview"] == "v5-portfolio"
    assert entry["latest"] == "v4"


def test_registro_sem_arquivo_cria_entrada_com_preview(tmp_path):
    path = tmp_path / "basins.json"
    register_version(path, "taquari", "v5-sinal", kind="preview")
    entry = _doc(path)[0]
    assert entry["basin"] == "taquari"
    assert entry["previews"] == ["v5-sinal"]
    assert entry["preview"] == "v5-sinal"
    assert entry["candidate"] is None
    assert entry["frozen"] == []


def test_api_version_state_usa_uma_varredura_por_bacia(tmp_path, monkeypatch):
    from app.api.v2 import api as api_v2

    bdir = tmp_path / "taquari"
    for version, payload in (
            ("v4", {"preview": False}),
            ("v5", {"frozen": True, "candidate": True, "latest": "v4"}),
            ("v5-portfolio", {"preview": True, "built_at": "2026-11-30"})):
        vdir = bdir / version
        vdir.mkdir(parents=True)
        (vdir / "manifest.json").write_text(json.dumps({
            "basin": "taquari", "version": version, **payload}))

    calls = []
    original = Path.read_text

    def counting(self, *args, **kwargs):
        if self.name == "manifest.json":
            calls.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting)
    state = api_v2._version_state(bdir)
    assert state["latest"] == "v4"
    assert state["preview"] == "v5-portfolio"
    assert state["candidate"] == "v5"
    assert len(calls) == 3
    assert api_v2._latest_version(bdir) == "v4"
    assert api_v2._preview_version(bdir) == "v5-portfolio"
    assert api_v2._frozen_version(bdir) == "v5"
