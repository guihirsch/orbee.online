#!/usr/bin/env python3
"""Recalcula só a sensibilidade dos pesos de uma versão já publicada.

A sensibilidade usa os componentes que já estão no `reaches.geojson`, então
não precisa re-rodar o build de satélite. O relatório completo é publicado
pelo `validate_basin.py` no `validation.json`; este script atualiza apenas o
bloco `sensitivity` do `methods.json` (ticket #9).

Uso:
    python backend/jobs/refresh_sensitivity.py --basin taquari --version v4
    python backend/jobs/validate_basin.py --basin taquari --version v4 \\
      --out backend/data/basins/taquari/v4/validation.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Recalcula a sensibilidade dos pesos de uma versão")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--version", default="v4")
    p.add_argument("--data-root", default=None,
                   help="padrão: backend/data/basins")
    p.add_argument("--seed", type=int, default=None,
                   help="padrão: seed já publicada no methods.json (ou 42)")
    return p.parse_args(argv)


def _write_json_atomic(path: Path, obj: dict, indent: int | None = 2) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, indent=indent, ensure_ascii=False) + "\n")
        os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv=None) -> int:
    from app.core.priority_weights import METHODS_TEXT
    from app.services.sensitivity import (
        DIRICHLET_SEED,
        annotate_rank_stability,
        sensitivity_metadata,
        sensitivity_report,
        sensitivity_summary,
    )

    args = parse_args(argv)
    root = (Path(args.data_root) if args.data_root
            else REPO_ROOT / "backend" / "data" / "basins")
    vdir = root / args.basin / args.version
    reaches_path = vdir / "reaches.geojson"
    methods_path = vdir / "methods.json"
    if not reaches_path.is_file() or not methods_path.is_file():
        raise SystemExit(f"artefatos ausentes em {vdir}")

    methods = json.loads(methods_path.read_text())
    existing = methods.get("sensitivity") or {}
    seed = args.seed
    if seed is None:
        seed = int(existing.get("seed", DIRICHLET_SEED))

    fc = json.loads(reaches_path.read_text())
    reaches = [
        {"id": f["properties"].get("id"),
         "components": f["properties"].get("components")}
        for f in fc.get("features", [])
    ]
    report = sensitivity_report(reaches, seed=seed)
    methods["sensitivity"] = sensitivity_metadata(report)
    # Mantém o texto metodológico em sincronia com o build (o bloco de
    # sensibilidade é documentado no METHODS_TEXT do ticket #9).
    methods["text"] = METHODS_TEXT
    _write_json_atomic(methods_path, methods)

    # O V12 reconcilia o rank_stability por trecho com o relatório completo;
    # manter o GeoJSON sincronizado evita que o refresh deixe o gate stale.
    annotate_rank_stability(
        [f["properties"] for f in fc.get("features", [])], report)
    _write_json_atomic(reaches_path, fc, indent=None)

    summary = sensitivity_summary(report)
    print(f"OK: {len(reaches)} trechos · overlap {summary['top20_overlap_mean']} "
          f"· tau {summary['kendall_tau_mean']} · "
          f"{summary['n_rank_unstable']} instáveis · "
          f"{summary['top20_robust']} → {methods_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
