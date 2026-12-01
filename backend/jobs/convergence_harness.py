#!/usr/bin/env python3
"""Harness de convergência (ticket #16) — roda uma fixture e grava o relatório.

Uso:
    python backend/jobs/convergence_harness.py \
        --fixture backend/tests/fixtures/convergence/synthetic_v4.json \
        --out /tmp/convergencia.json

A fixture é JSON com ``reaches`` (id, band, score, centroid/geometry) e
``references`` (binary labels ou continuous values), no mesmo schema aceito
por ``app.services.convergence.evaluate_convergence``. O comando não lê
raster nem rede; a análise real da v4 (ticket seguinte) usa o mesmo formato.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.convergence import (  # noqa: E402
    DEFAULT_BLOCK_SIZE_M,
    DEFAULT_DRAWS,
    DEFAULT_SEED,
    DEFAULT_TOP_K,
    evaluate_convergence,
)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Relatório de convergência por blocos espaciais"
    )
    parser.add_argument("--fixture", required=True,
                        help="JSON com reaches + references")
    parser.add_argument("--out", required=True,
                        help="Caminho do relatório JSON de saída")
    parser.add_argument("--draws", type=int, default=None,
                        help=f"Draws do bootstrap (default: fixture ou "
                             f"{DEFAULT_DRAWS})")
    parser.add_argument("--seed", type=int, default=None,
                        help=f"Seed (default: fixture ou {DEFAULT_SEED})")
    parser.add_argument("--block-size-m", type=float, default=None,
                        help=f"Tamanho do bloco em metros (default: fixture "
                             f"ou {DEFAULT_BLOCK_SIZE_M})")
    parser.add_argument("--top-k", type=int, default=None,
                        help=f"Top-k do rank (default: fixture ou "
                             f"{DEFAULT_TOP_K})")
    parser.add_argument("--reference-lat", type=float, default=None,
                        help="Latitude de referência da projeção dos blocos")
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    fixture = json.loads(Path(args.fixture).read_text())
    for key in ("reaches", "references"):
        if key not in fixture:
            raise SystemExit(f"fixture sem {key!r}")

    report = evaluate_convergence(
        fixture["reaches"],
        fixture["references"],
        block_size_m=(
            args.block_size_m
            if args.block_size_m is not None
            else float(fixture.get("block_size_m", DEFAULT_BLOCK_SIZE_M))
        ),
        draws=(
            args.draws
            if args.draws is not None
            else int(fixture.get("draws", DEFAULT_DRAWS))
        ),
        seed=(
            args.seed
            if args.seed is not None
            else int(fixture.get("seed", DEFAULT_SEED))
        ),
        top_k=(
            args.top_k
            if args.top_k is not None
            else int(fixture.get("top_k", DEFAULT_TOP_K))
        ),
        reference_lat=args.reference_lat,
    )
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"convergencia: {report['n_reaches']} trechos, "
        f"{len(report['blocks'])} blocos, "
        f"{len(report['references'])} referências -> {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
