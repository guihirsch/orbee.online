#!/usr/bin/env python3
"""Build da v5 final congelada (ticket #25, Fase 4).

Lê a v5-portfolio publicada, roda o Monte Carlo semeado de pesos/insumos/
geometria e publica a pasta ``v5``:

- ``reaches.geojson`` copiado da v5-portfolio com ``uncertainty_v5`` por
  trecho (intervalo de escore/rank, rank stability, cenários);
- ``uncertainty.json`` com o relatório completo (seed, draws, cenários,
  intervalos e limitações);
- ``freeze.json`` com SHA-256 dos artefatos, pesos/cortes congelados e regras
  de mudança (v6 ou nada);
- validação V1–V18 e publicação como candidata congelada, mantendo a v4
  ``latest``.

Sem rede. O build real lê a v5-portfolio em
``backend/data/basins/<bacia>/v5-portfolio``; o sintético gera a v5-portfolio
com ``build_v5_portfolio.py --synthetic`` e congela.

Uso real:

    /tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_freeze.py \
      --basin taquari --publish

Uso sintético (contrato, sem rede/geo):

    python backend/jobs/build_v5_freeze.py --synthetic 24 --seed 7 \
      --out /tmp/v5final/taquari/v5
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=RuntimeWarning)

REPO_ROOT = Path(__file__).resolve().parents[2]
JOBS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(JOBS_DIR))

import build_v5_portfolio as portfolio_build  # noqa: E402
from app.services.v5_freeze import (  # noqa: E402
    DRAWS,
    FREEZE_REPORT,
    FREEZE_RULES,
    METHODS_VERSION,
    SEED,
    SOURCE_VERSION,
    TOP_N,
    VERSION,
    annotate_uncertainty,
    assert_uncertainty_consistent,
    build_uncertainty,
    freeze_artifact_names,
    freeze_metadata,
    json_safe,
    sha256_file,
    uncertainty_metadata,
)

SYNTHETIC_BUILT_AT = "2026-11-30T00:00:00+00:00"
PUBLISH_NAMES = (
    "reaches.geojson", "summary.json", "methods.json", "manifest.json",
    "coverage.json", "ablation.json", "portfolio_ablation.json",
    "portfolio.json", "field.json", "uncertainty.json", "freeze.json",
    "validation.json",
)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Build v5 final congelada (#25)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--out", default=None)
    p.add_argument("--source-version", default=SOURCE_VERSION)
    p.add_argument("--synthetic", type=int, default=0, metavar="N")
    p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--draws", type=int, default=DRAWS)
    p.add_argument("--top-n", type=int, default=TOP_N)
    p.add_argument("--frozen-at", default=None,
                   help="timestamp ISO do congelamento (default: agora)")
    p.add_argument("--publish", action="store_true")
    p.add_argument("--publish-dir", default=None)
    p.add_argument("--skip-validate", action="store_true")
    p.add_argument("--quiet", action="store_true")
    return p.parse_args(argv)


def log(msg: str, quiet: bool = False) -> None:
    if not quiet:
        print(msg, flush=True)


def _write_json(path: Path, obj) -> None:
    path.write_text(
        json.dumps(json_safe(obj), indent=2, ensure_ascii=False,
                   allow_nan=False) + "\n"
    )


def _load(path: Path, name: str):
    return json.loads((path / name).read_text())


def _source_names() -> tuple:
    return (
        "reaches.geojson", "summary.json", "methods.json", "manifest.json",
        "coverage.json", "ablation.json", "portfolio_ablation.json",
        "portfolio.json", "field.json",
    )


def _hash_artifacts(directory: Path, names) -> dict:
    return {
        name: sha256_file(directory / name)
        for name in names if (directory / name).is_file()
    }


def _git_commit() -> str | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False)
    except OSError:
        return None
    out = (r.stdout or "").strip()
    return out if r.returncode == 0 and len(out) == 40 else None


def _point_estimates_hash(features) -> str:
    rows = []
    for f in features:
        p = f.get("properties") or {}
        rows.append({
            "id": p.get("id"),
            "score": p.get("score"),
            "band": p.get("band"),
            "components": p.get("components"),
            "score_ci": p.get("score_ci"),
            "confidence": p.get("confidence"),
        })
    blob = json.dumps(rows, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def _freeze_text() -> str:
    return (
        "Congelamento da v5 (ticket #25).\n"
        "- A v5 é a v5-portfolio + Monte Carlo de pesos, insumos e geometria; "
        "o escore pontual, as bandas, os componentes e o portfólio não são "
        "recalculados.\n"
        "- Pesos: Dirichlet (concentração 50) em torno dos pesos v4; "
        "insumos: sigma derivado do score_ci bootstrap de 90%; geometria: "
        "buffer 200 m e HAND 2/5/10 m declarados.\n"
        "- Top-20: rank stability = fração dos sorteios em que o trecho "
        "permanece no top-20; abaixo do limiar publicado, o trecho é "
        "sinalizado como instável.\n"
        "- v4 continua latest; a v5 é candidata congelada. Nenhum peso, "
        "corte, componente, geometria ou dado é ajustado sem v6."
    )


def _build_documents(source_dir: Path, args) -> dict:
    source = {
        name: _load(source_dir, name)
        for name in _source_names() if (source_dir / name).is_file()
    }
    for required in ("reaches.geojson", "summary.json", "methods.json",
                     "manifest.json", "coverage.json", "portfolio.json"):
        if required not in source:
            raise SystemExit(f"fonte v5-portfolio incompleta: {required}")
    source_fc = source["reaches.geojson"]
    features = source_fc.get("features") or []
    if not features:
        raise SystemExit("v5-portfolio sem trechos")
    props = [f["properties"] for f in features]
    report = build_uncertainty(
        props,
        source["manifest.json"],
        draws=args.draws,
        seed=args.seed,
        top_n=args.top_n,
    )
    assert_uncertainty_consistent(report, props)
    annotate_uncertainty(props, report)

    source_manifest = source["manifest.json"]
    band_cutoffs = (
        source["methods.json"].get("band_cutoffs")
        or source["manifest.json"].get("band_cutoffs") or {})
    weights = dict(source["methods.json"].get("weights") or {})

    frozen_at = args.frozen_at or (
        SYNTHETIC_BUILT_AT if args.synthetic
        else dt.datetime.now(dt.timezone.utc).isoformat())
    meta_unc = uncertainty_metadata(report)
    report["freeze"] = {
        "version": VERSION, "frozen": True, "candidate": True,
        "latest": "v4", "frozen_at": frozen_at,
        "change_policy": "v6 ou nada; a v5 não é editada",
    }
    report["point_estimates_sha256"] = _point_estimates_hash(features)
    report["source_artifacts"] = _hash_artifacts(
        source_dir, _source_names())

    summary = copy.deepcopy(source["summary.json"])
    summary.update({
        "version": VERSION,
        "source_version": SOURCE_VERSION,
        "frozen": True,
        "candidate": True,
        "latest": "v4",
        "freeze": {
            "frozen": True, "candidate": True, "latest": "v4",
            "frozen_at": frozen_at, "methods_version": METHODS_VERSION,
            "change_policy": "v6 ou nada",
        },
        "uncertainty": meta_unc["combined"],
        "uncertainty_method": meta_unc["method"],
        "uncertainty_seed": meta_unc["seed"],
        "uncertainty_draws": meta_unc["draws"],
    })

    methods = copy.deepcopy(source["methods.json"])
    methods.update({
        "version": VERSION,
        "methods_version": METHODS_VERSION,
        "source_version": SOURCE_VERSION,
        "weights": weights,
        "band_cutoffs": band_cutoffs,
        "uncertainty": meta_unc,
        "freeze": {
            "frozen": True, "candidate": True, "latest": "v4",
            "rules": list(FREEZE_RULES), "report": FREEZE_REPORT,
            "change_policy": "v6 ou nada; a v5 não é editada",
        },
        "text": ((source["methods.json"].get("text") or "") + "\n\n"
                 + _freeze_text()),
    })

    manifest = copy.deepcopy(source["manifest.json"])
    manifest.update({
        "version": VERSION,
        "preview": False,
        "frozen": True,
        "candidate": True,
        "status": "frozen_candidate",
        "latest": "v4",
        "source_version": SOURCE_VERSION,
        "methods_version": METHODS_VERSION,
        "built_at": frozen_at,
        "frozen_at": frozen_at,
        "uncertainty": meta_unc,
        "freeze": {
            "frozen": True, "candidate": True, "latest": "v4",
            "version": VERSION,
            "frozen_at": frozen_at,
            "rules": list(FREEZE_RULES),
            "change_policy": "v6 ou nada; a v5 não é editada",
            "hashes_file": "freeze.json",
            "report": FREEZE_REPORT,
        },
        "files": [name for name in PUBLISH_NAMES
                  if name not in ("validation.json",)],
    })

    coverage = copy.deepcopy(source["coverage.json"])
    coverage["uncertainty"] = {
        "method": meta_unc["method"],
        "seed": meta_unc["seed"],
        "draws": meta_unc["draws"],
        "n_reaches": report["combined"]["n_reaches"],
        "n_with_score_interval": len(report["combined"]["reaches"]),
        "combined_top20_overlap_mean": report["combined"][
            "top20_overlap_mean"],
        "combined_kendall_tau_mean": report["combined"]["kendall_tau_mean"],
        "combined_top20_robust": report["combined"]["top20_robust"],
        "n_rank_unstable": report["combined"]["n_rank_unstable"],
        "limitations": report["limitations"],
    }

    return {
        "fc": source_fc,
        "summary": summary,
        "methods": methods,
        "manifest": manifest,
        "coverage": coverage,
        "ablation": copy.deepcopy(source.get("ablation.json") or {}),
        "portfolio_ablation": copy.deepcopy(
            source.get("portfolio_ablation.json") or {}),
        "portfolio": copy.deepcopy(source.get("portfolio.json") or {}),
        "field": copy.deepcopy(source.get("field.json") or {}),
        "uncertainty": report,
        "weights": weights,
        "band_cutoffs": band_cutoffs,
        "frozen_at": frozen_at,
        "source_hashes": _hash_artifacts(source_dir, _source_names()),
    }


def _write_payload(out: Path, docs: dict) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "reaches.geojson").write_text(
        json.dumps(json_safe(docs["fc"]), ensure_ascii=False) + "\n")
    for name, key in (
            ("summary.json", "summary"),
            ("methods.json", "methods"),
            ("manifest.json", "manifest"),
            ("coverage.json", "coverage"),
            ("ablation.json", "ablation"),
            ("portfolio_ablation.json", "portfolio_ablation"),
            ("portfolio.json", "portfolio"),
            ("field.json", "field"),
            ("uncertainty.json", "uncertainty")):
        _write_json(out / name, docs[key])
    hashes = _hash_artifacts(out, freeze_artifact_names())
    freeze = freeze_metadata(
        basin=docs["manifest"].get("basin") or "taquari",
        version=VERSION,
        source_version=SOURCE_VERSION,
        methods_version=METHODS_VERSION,
        seed=docs["uncertainty"]["seed"],
        draws=docs["uncertainty"]["draws"],
        weights=docs["weights"],
        band_cutoffs=docs["band_cutoffs"],
        artifact_hashes=hashes,
        frozen_at=docs["frozen_at"],
        synthetic=bool(docs["manifest"].get("synthetic")),
        source_hashes=docs["source_hashes"],
        git_commit=None if docs["manifest"].get("synthetic")
        else _git_commit(),
    )
    _write_json(out / "freeze.json", freeze)


def _run_validation(out: Path, basin: str, quiet: bool = False) -> int:
    import validate_basin

    report = out / "validation.json"
    rc = validate_basin.main([
        "--basin", basin, "--version", VERSION,
        "--data-root", str(out.parents[1]),
        "--out", str(report),
    ])
    if not report.is_file():
        raise SystemExit("validação não gerou validation.json")
    if rc != 0:
        raise SystemExit(f"validação V1–V18 falhou: {report}")
    if not quiet:
        doc = json.loads(report.read_text())
        log(f"validação: {doc.get('verdict')} "
            f"({doc.get('n_checks')} checagens, {doc.get('n_fail')} FAIL, "
            f"{doc.get('n_warn')} WARN)")
    return rc


def _publish(args, out: Path) -> None:
    pub_dir = Path(args.publish_dir) if args.publish_dir else (
        REPO_ROOT / "frontend" / "public" / "data" / "basins" / args.basin
        / VERSION
    )
    pub_dir.mkdir(parents=True, exist_ok=True)
    for name in PUBLISH_NAMES:
        src = out / name
        if src.is_file():
            (pub_dir / name).write_text(src.read_text())
    basins_json = (REPO_ROOT / "frontend" / "public" / "data" / "basins"
                   / "basins.json")
    doc = json.loads(basins_json.read_text()) if basins_json.is_file() else []
    found = False
    for b in doc:
        if b.get("basin") != args.basin:
            continue
        versions = [v for v in (b.get("versions") or []) if v != VERSION]
        if "v4" in versions:
            versions.insert(versions.index("v4") + 1, VERSION)
        else:
            versions.append(VERSION)
        previews = [p for p in (b.get("previews") or []) if p != VERSION]
        frozen = [p for p in (b.get("frozen") or []) if p != VERSION]
        frozen.append(VERSION)
        b.update({
            "versions": versions,
            "previews": previews,
            "frozen": frozen,
            "candidate": VERSION,
            "latest": "v4",
        })
        if b.get("preview") == VERSION:
            b["preview"] = previews[-1] if previews else None
        found = True
    if not found:
        doc.append({
            "basin": args.basin,
            "versions": ["v1", "v2", "v3", "v4", VERSION],
            "latest": "v4",
            "preview": None,
            "previews": [],
            "frozen": [VERSION],
            "candidate": VERSION,
        })
    basins_json.parent.mkdir(parents=True, exist_ok=True)
    basins_json.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    log(f"publicado: {pub_dir}", args.quiet)


def run_synthetic(args, out: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="build_v5_freeze_src_"))
    source_dir = tmp / args.basin / args.source_version
    portfolio_args = [
        "--basin", args.basin, "--synthetic", str(args.synthetic),
        "--seed", str(args.seed), "--out", str(source_dir), "--quiet",
    ]
    rc = portfolio_build.main(portfolio_args)
    if rc != 0:
        raise SystemExit(f"build sintético da v5-portfolio falhou: {rc}")
    # Mantém a fonte ao lado da v5 no data-root, para o V18 recomputar a
    # invariância e para o fixture sintético refletir o layout publicado.
    dest = out.parent / args.source_version
    if dest.exists():
        try:
            existing = json.loads((dest / "manifest.json").read_text())
        except (OSError, json.JSONDecodeError):
            existing = {}
        if existing.get("synthetic") is not True:
            raise SystemExit(
                f"recusando sobrescrever fonte real com build sintético: "
                f"{dest}")
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source_dir, dest)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest


def main(argv=None) -> int:
    args = parse_args(argv)
    out = Path(args.out) if args.out else (
        REPO_ROOT / "backend" / "data" / "basins" / args.basin / VERSION)
    real_out = (REPO_ROOT / "backend" / "data" / "basins" / args.basin
                / VERSION).resolve()
    if args.synthetic and out.resolve() == real_out:
        raise SystemExit(
            "build sintético exige --out temporário; recusando gravar no "
            f"diretório publicado: {out}")
    if args.synthetic:
        source_dir = run_synthetic(args, out)
    else:
        source_dir = (REPO_ROOT / "backend" / "data" / "basins" / args.basin
                      / args.source_version)
    if not source_dir.is_dir():
        raise SystemExit(f"fonte ausente: {source_dir}")
    docs = _build_documents(source_dir, args)
    tmp = Path(tempfile.mkdtemp(prefix="build_v5_freeze_"))
    try:
        _write_payload(tmp, docs)
        if out.exists():
            shutil.rmtree(out)
        shutil.move(str(tmp), str(out))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    # Publica o payload e a seleção antes da validação para o V18 conferir o
    # basins.json do portal; depois publica de novo para copiar o
    # validation.json recém-gerado.
    if args.publish:
        _publish(args, out)
    if not args.skip_validate:
        _run_validation(out, args.basin, args.quiet)
    if args.publish:
        _publish(args, out)
    log(f"OK: v5 congelada com {docs['uncertainty']['combined']['n_reaches']} "
        f"trechos, top-20 {docs['uncertainty']['combined']['top20_robust']} "
        f"→ {out}", args.quiet)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
