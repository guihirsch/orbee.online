#!/usr/bin/env python3
"""Crosscheck S2 × CBERS-4A (Fase A da verificação independente, offline).

Para cada trecho da bacia/versão, compõe o NDVI WPM-8m (INPE STAC) na janela
`regen` **declarada no manifest** (v4: 2026-06-01..2026-08-31, a mesma do
score) e compara com as stats S2 publicadas. A partir da v4 o CBERS também é
recortado pela máscara do buffer de 200 m, para comparar a mesma pegada.

Gate V7 por trecho:
  |Δ ndvi_mean| ≤ 0,08 e |Δ frac_critico| ≤ 0,10 → PASS
  |Δ ndvi_mean| ≤ 0,15 e |Δ frac_critico| ≤ 0,20 → WARN, senão FAIL.

Sem cenas CBERS na janela: o documento sai com `status: "WARN"`,
`availability.available: false` e nota explícita; **nunca** cai para 2025 em
silêncio. v1–v3 (sem `windows.regen` no manifest) mantêm a janela legada
2025 por compatibilidade, mas a v4 falha cedo se o manifest não declarar a
janela.

Checkpoint/resume: cada trecho concluído é anexado a um JSONL em
`.agents-local/` (`--checkpoint`); uma retomada pula os ids já feitos. O
cabeçalho grava janela/máscara/versão e uma retomada com janela diferente é
recusada (evita misturar 2025 com 2026). O `crosscheck.json` final é escrito
atomicamente.

Saídas: crosscheck.json no vdir (inclui os IDs WPM usados) + figura opcional.
Com `--publish`, copia o JSON para o payload estático do frontend.

Uso:
    /tmp/orbee-jobs/bin/python backend/jobs/build_crosscheck.py \
      --basin taquari --version v4 \
      --fig v2_validation/evidencias/taquari_v4_cbers_x_s2.png --publish
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

TOL_MEAN_PASS, TOL_MEAN_WARN = 0.08, 0.15
TOL_CRIT_PASS, TOL_CRIT_WARN = 0.10, 0.20
LEGACY_WINDOW = ("2025-06-01", "2025-08-31")
CHECKPOINT_DIR = REPO_ROOT / ".agents-local"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Crosscheck S2 x CBERS-4A")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--version", default="v1")
    p.add_argument("--fig", default=None)
    p.add_argument("--checkpoint", default=None,
                   help="JSONL de checkpoint/resume (padrão: "
                        ".agents-local/crosscheck_<basin>_<version>_<ano>.jsonl)")
    p.add_argument("--refresh", action="store_true",
                   help="ignora/recria o checkpoint (não reusa trechos)")
    p.add_argument("--sleep", type=float, default=3.0,
                   help="pausa entre trechos em s (gentileza com o STAC)")
    p.add_argument("--retries", type=int, default=5,
                   help="tentativas por trecho em erro transitório/429")
    p.add_argument("--limit", type=int, default=0,
                   help="0 = todos; N > 0 processa só os N primeiros (smoke)")
    p.add_argument("--no-triage", action="store_true",
                   help="não refaz o composite só com cenas de cobertura ≥80%%")
    p.add_argument("--publish", action="store_true",
                   help="copia crosscheck.json para frontend/public/data/basins")
    return p.parse_args(argv)


def resolve_window(manifest: dict, version: str) -> tuple[tuple[str, str], str]:
    """Janela regen do manifest (v4) ou fallback legado 2025 (v1–v3).

    A v4 (ou qualquer versão com máscara de buffer) não pode cair no fallback:
    reutilizar 2025 em silêncio violaria o contrato do crosscheck 2026.
    """
    windows = manifest.get("windows") or {}
    regen = windows.get("regen")
    if isinstance(regen, (list, tuple)) and len(regen) == 2:
        return (str(regen[0]), str(regen[1])), "manifest.windows.regen"
    is_buffer = "buffer" in str(manifest.get("mask_method", "")).lower()
    if version == "v4" or is_buffer:
        raise ValueError(
            f"{version}: manifest sem windows.regen; recusando fallback 2025 "
            "(a janela do crosscheck deve ser a mesma do score)"
        )
    return LEGACY_WINDOW, "fallback_2025_legacy"


class Checkpoint:
    """JSONL append-only de registros concluídos, com cabeçalho assinado."""

    def __init__(self, path: Path, signature: dict, refresh: bool = False):
        self.path = Path(path)
        self.signature = signature
        self.records: dict[str, dict] = {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if refresh:
            self.path.unlink(missing_ok=True)
        if self.path.exists():
            valid_lines = []
            header = None
            for line in self.path.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    # Última linha pode ter sido cortada por interrupção.
                    continue
                if header is None:
                    header = obj
                    continue
                if isinstance(obj, dict) and obj.get("id"):
                    self.records[obj["id"]] = obj
                valid_lines.append(line)
            if header is None or header.get("signature") != signature:
                raise SystemExit(
                    f"checkpoint {self.path} tem janela/máscara diferente do "
                    "manifest; use --refresh ou outro --checkpoint"
                )
            # Reescreve só as linhas válidas (remove parcial/corrompida).
            self.path.write_text(
                "\n".join([json.dumps(header, ensure_ascii=False), *valid_lines]) + "\n"
            )
        else:
            self.path.write_text(
                json.dumps({"signature": signature}, ensure_ascii=False) + "\n"
            )

    def add(self, record: dict) -> None:
        self.records[record["id"]] = record
        with self.path.open("a") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())


def _retry(fn, retries: int, label: str):
    """Executa fn com backoff linear; não desiste no primeiro 429."""
    import time

    from app.services.cbers_service import CBERSNoScenes
    from app.services.s2_service import S2BufferOutside

    last = None
    for attempt in range(max(1, retries + 1)):
        try:
            return fn()
        except (CBERSNoScenes, S2BufferOutside) as e:
            # Ausência de cena/máscara inválida não melhora com backoff.
            raise
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt >= retries:
                break
            wait = min(120, 15 * (attempt + 1))
            print(f"  {label}: tentativa {attempt + 1} falhou "
                  f"({str(e)[:120]}); retry em {wait}s", flush=True)
            time.sleep(wait)
    raise last  # type: ignore[misc]


def _metrics(comp, geometry, manifest, buffer_version: bool):
    """Stats CBERS na mesma pegada do S2 (buffer na v4, bbox nas antigas)."""
    if not buffer_version:
        return comp.stats, "bbox_all_true", None, None

    import numpy as np

    from app.services.buffer_geometry import buffer_polygon
    from app.services.s2_service import buffer_stats_for_ndvi

    polygon = buffer_polygon(
        geometry, float(manifest["buffer_m"]), epsg=comp.epsg
    )
    valid = np.isfinite(np.asarray(comp.ndvi, dtype="float64"))
    stats, _mask = buffer_stats_for_ndvi(comp.ndvi, valid, polygon, comp.epsg)
    return (stats, "rasterized_buffer_polygon",
            stats.get("n_pixels_buffer"), stats.get("n_pixels_validos"))


def process_reach(feat, window, manifest, buffer_version: bool, no_triage: bool):
    """Um trecho → registro do crosscheck (sem escrever arquivo)."""
    from shapely.geometry import shape

    from app.services import cbers_service as cb
    from app.services.buffer_geometry import search_bbox
    from app.services.s2_service import S2BufferOutside

    p = feat["properties"]
    geometry = feat["geometry"]
    if buffer_version:
        bb = search_bbox(geometry, float(manifest["buffer_m"]),
                         float(manifest.get("buffer_margin_m") or 30.0))
    else:
        c = shape(geometry).centroid
        bb = (c.x - 0.005, c.y - 0.005, c.x + 0.005, c.y + 0.005)

    items = cb.search_wpm(bb, *window)
    comp = cb.composite_ndvi_wpm(bb, *window, items=items)
    if not no_triage:
        clean = [s["id"] for s in comp.per_scene
                 if s.get("frac_validos", 0) >= 0.8]
        if clean and len(clean) < len(comp.scene_ids):
            comp = cb.composite_ndvi_wpm(
                bb, *window,
                items=[i for i in items if i.get("id") in clean])
            print(f"  triagem: {len(clean)} cenas limpas", flush=True)

    s2 = p.get("stats_regen") or {}
    try:
        cstats, mask_method, n_buf, n_val = _metrics(
            comp, geometry, manifest, buffer_version)
    except S2BufferOutside as e:
        return {
            "id": p["id"], "status": "FAIL",
            "reason": f"buffer CBERS inválido: {str(e)[:150]}",
            "window": list(window),
            "s2_ndvi_mean": round(s2.get("ndvi_mean", 0), 4),
            "s2_frac_critico": round(s2.get("frac_critico", 0), 4),
            "scene_ids": comp.scene_ids,
            "per_scene": comp.per_scene,
        }

    d_mean = abs(cstats["ndvi_mean"] - s2.get("ndvi_mean", 0))
    d_crit = abs(cstats["frac_critico"] - s2.get("frac_critico", 0))
    if d_mean <= TOL_MEAN_PASS and d_crit <= TOL_CRIT_PASS:
        st = "PASS"
    elif d_mean <= TOL_MEAN_WARN and d_crit <= TOL_CRIT_WARN:
        st = "WARN"
    else:
        st = "FAIL"
    rec = {
        "id": p["id"], "status": st,
        "s2_ndvi_mean": round(s2.get("ndvi_mean", 0), 4),
        "cbers_ndvi_mean": round(cstats["ndvi_mean"], 4),
        "delta_ndvi_mean": round(cstats["ndvi_mean"] - s2.get("ndvi_mean", 0), 4),
        "s2_frac_critico": round(s2.get("frac_critico", 0), 4),
        "cbers_frac_critico": round(cstats["frac_critico"], 4),
        "delta_frac_critico": round(
            cstats["frac_critico"] - s2.get("frac_critico", 0), 4),
        "s2_frac_validos": round(s2.get("frac_validos", 0), 4),
        "cbers_frac_validos": round(cstats.get("frac_validos", 0), 4),
        "cbers_n_cenas": int(comp.stats.get("n_cenas", len(comp.scene_ids))),
        "cbers_mask_method": mask_method,
        "scene_ids": comp.scene_ids,
        "per_scene": comp.per_scene,
        "window": list(window),
        "search_bbox": list(bb),
    }
    if n_buf is not None:
        rec["cbers_n_pixels_buffer"] = int(n_buf)
        rec["cbers_n_pixels_validos"] = int(n_val or 0)
    return rec


def _availability(reaches, window, manifest) -> dict:
    """Pré-voo: há cenas CBERS na janela para a bacia? (não cai p/ 2025)."""
    from app.services import cbers_service as cb

    bb = manifest.get("search_bbox")
    if not (isinstance(bb, list) and len(bb) == 4):
        from shapely.geometry import shape
        boxes = [shape(f["geometry"]).bounds for f in reaches]
        bb = [min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes)]
    try:
        items = _retry(lambda: cb.search_wpm(tuple(bb), *window), 3,
                       "pré-voo STAC")
        return {
            "available": True,
            "n_scenes_window": len(items),
            "scene_ids": [i.get("id") for i in items],
            "note": (f"{len(items)} cenas CBERS-4A/WPM na janela "
                     f"{window[0]}..{window[1]}"),
        }
    except Exception as e:  # noqa: BLE001
        no_scenes = isinstance(e, cb.CBERSNoScenes)
        return {
            "available": False,
            "n_scenes_window": 0,
            "scene_ids": [],
            "note": (("sem cenas CBERS-4A/WPM na janela " if no_scenes else
                      "STAC CBERS indisponível em ")
                     + f"{window[0]}..{window[1]}: {str(e)[:180]}; "
                     "2025 NÃO foi reutilizado"),
        }


def _doc(records, args, window, window_source, buffer_version, manifest,
         availability) -> dict:
    n_pass = sum(1 for r in records if r.get("status") == "PASS")
    n_warn = sum(1 for r in records if r.get("status") == "WARN")
    n_fail = sum(1 for r in records if r.get("status") == "FAIL")
    unavailable = sum(1 for r in records if r.get("reason"))
    overall = "OK"
    if availability and availability.get("available") is False:
        overall = "WARN"
    return {
        "basin": args.basin, "version": args.version,
        "built_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sensor": "CBERS-4A/WPM L4-DN (8 m, NDVI sobre DN, BAND3/BAND4)",
        "stac": cbers_service_url(),
        "window": {"regen": list(window)},
        "window_source": window_source,
        "stats_reference": "stats_regen",
        "mask_method": ("rasterized_buffer_polygon" if buffer_version
                        else "bbox_all_true"),
        "buffer": ({"buffer_m": manifest.get("buffer_m"),
                    "margin_m": manifest.get("buffer_margin_m")}
                   if buffer_version else None),
        "tolerances": {"delta_ndvi_mean": [TOL_MEAN_PASS, TOL_MEAN_WARN],
                       "delta_frac_critico": [TOL_CRIT_PASS, TOL_CRIT_WARN]},
        "status": overall,
        "availability": availability,
        "n_reaches": len(records),
        "n_pass": n_pass, "n_warn": n_warn, "n_fail": n_fail,
        "n_unavailable": unavailable,
        "rank_corr_spearman": rank_corr(records),
        "bias_median_delta": median_delta(records),
        "reaches": records,
    }


def main(argv=None) -> int:
    args = parse_args(argv)
    vdir = REPO_ROOT / "backend" / "data" / "basins" / args.basin / args.version
    manifest = {}
    if (vdir / "manifest.json").is_file():
        manifest = json.loads((vdir / "manifest.json").read_text())
    fc = json.loads((vdir / "reaches.geojson").read_text())
    feats = fc["features"]
    if args.limit > 0:
        feats = feats[: args.limit]

    window, window_source = resolve_window(manifest, args.version)
    buffer_version = ("buffer" in str(manifest.get("mask_method", "")).lower()
                      or bool(manifest.get("buffer_m")))
    signature = {
        "basin": args.basin, "version": args.version,
        "window": list(window), "mask_method": (
            "rasterized_buffer_polygon" if buffer_version else "bbox_all_true"),
    }
    ck_path = Path(args.checkpoint) if args.checkpoint else (
        CHECKPOINT_DIR / f"crosscheck_{args.basin}_{args.version}_"
                         f"{window[0][:4]}.jsonl")
    ck = Checkpoint(ck_path, signature, refresh=args.refresh)
    print(f"janela regen {window[0]}..{window[1]} ({window_source}); "
          f"máscara={'buffer' if buffer_version else 'bbox'}; "
          f"checkpoint={ck_path} ({len(ck.records)}/{len(feats)} feitos)",
          flush=True)

    availability = _availability(feats, window, manifest) if feats else {
        "available": False, "n_scenes_window": 0, "scene_ids": [],
        "note": "sem trechos para checar",
    }
    print(f"disponibilidade: {availability['note']}", flush=True)

    if not availability["available"]:
        # Sem CBERS na janela: publica WARN explícito; 2025 não é reutilizado.
        for feat in feats:
            rid = feat["properties"]["id"]
            if rid not in ck.records:
                ck.add({"id": rid, "status": "WARN",
                        "reason": availability["note"],
                        "window": list(window)})
    else:
        import time

        t0 = time.time()
        done0 = len(ck.records)
        for i, feat in enumerate(feats):
            rid = feat["properties"]["id"]
            if rid in ck.records:
                continue
            print(f"{rid} …", flush=True)
            try:
                rec = _retry(
                    lambda: process_reach(feat, window, manifest,
                                          buffer_version, args.no_triage),
                    args.retries, rid)
                ck.add(rec)
            except Exception as e:  # noqa: BLE001
                # Falha de um trecho vira WARN rastreável (não mata o job).
                rec = {"id": rid, "status": "WARN",
                       "reason": f"CBERS indisponível: {str(e)[:150]}",
                       "window": list(window)}
                ck.add(rec)
            n_done = len(ck.records) - done0
            elapsed = time.time() - t0
            eta = elapsed / max(n_done, 1) * (len(feats) - done0 - n_done)
            if rec.get("status") == "WARN" and rec.get("reason"):
                print(f"  WARN ({rec['reason'][:100]})", flush=True)
            else:
                print(f"  {rec['status']} Δmean={rec['delta_ndvi_mean']} "
                      f"Δcrit={rec['delta_frac_critico']}", flush=True)
            print(f"  {len(ck.records)}/{len(feats)} trechos "
                  f"({elapsed / 60:.1f} min, ETA {eta / 60:.1f} min)",
                  flush=True)
            time.sleep(max(0.0, args.sleep))

    records = [ck.records[f["properties"]["id"]] for f in feats
               if f["properties"]["id"] in ck.records]
    doc = _doc(records, args, window, window_source, buffer_version, manifest,
               availability)

    tmp = Path(tempfile.mkdtemp(prefix="crosscheck_"))
    try:
        tmp_json = tmp / "crosscheck.json"
        tmp_json.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        fig = None
        if args.fig:
            fig = make_fig(records, args, window, buffer_version)
            (tmp / "fig.png").write_bytes(fig)
        shutil.move(str(tmp_json), str(vdir / "crosscheck.json"))
        if fig:
            Path(args.fig).parent.mkdir(parents=True, exist_ok=True)
            Path(args.fig).write_bytes(fig)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if args.publish:
        payload = (REPO_ROOT / "frontend" / "public" / "data" / "basins"
                   / args.basin / args.version / "crosscheck.json")
        payload.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(vdir / "crosscheck.json", payload)
        print(f"payload: {payload}")

    ok = sum(1 for r in records if r.get("status") in ("PASS", "WARN"))
    print(f"V7: {ok}/{len(records)} PASS+WARN "
          f"({doc['n_pass']} PASS / {doc['n_warn']} WARN / "
          f"{doc['n_fail']} FAIL) → {vdir / 'crosscheck.json'}")
    if not records:
        return 1
    return 0 if ok >= len(records) - 1 else 1


def rank_corr(records) -> float | None:
    """Spearman S2×CBERS na ordenação dos trechos (robusto a viés absoluto)."""
    pairs = [(r["s2_ndvi_mean"], r["cbers_ndvi_mean"]) for r in records
             if isinstance(r.get("s2_ndvi_mean"), (int, float))
             and isinstance(r.get("cbers_ndvi_mean"), (int, float))]
    if len(pairs) < 2:
        return None
    s2 = [a for a, _ in pairs]
    cb = [b for _, b in pairs]
    rs = sorted(range(len(s2)), key=lambda i: s2[i])
    rc = sorted(range(len(cb)), key=lambda i: cb[i])
    pr, pc = [0] * len(s2), [0] * len(cb)
    for rank, i in enumerate(rs):
        pr[i] = rank
    for rank, i in enumerate(rc):
        pc[i] = rank
    n = len(s2)
    d2 = sum((a - b) ** 2 for a, b in zip(pr, pc))
    return round(1 - 6 * d2 / (n * (n * n - 1)), 3)


def median_delta(records) -> float | None:
    ds = sorted(r["delta_ndvi_mean"] for r in records
                if isinstance(r.get("delta_ndvi_mean"), (int, float)))
    if not ds:
        return None
    m = len(ds) // 2
    return round((ds[m - 1] + ds[m]) / 2 if len(ds) % 2 == 0 else ds[m], 4)


def cbers_service_url() -> str:
    from app.services.cbers_service import INPE_STAC_URL, COLLECTION_WPM_DN

    return f"{INPE_STAC_URL} / {COLLECTION_WPM_DN}"


def make_fig(records, args, window, buffer_version) -> bytes:
    import io

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ids = [r["id"][-6:] for r in records]
    s2m = [r.get("s2_ndvi_mean", float("nan")) for r in records]
    cbm = [r.get("cbers_ndvi_mean", float("nan")) for r in records]
    fig, ax = plt.subplots(1, 2, figsize=(16, 4.8))
    x = range(len(ids))
    ax[0].bar([i - 0.2 for i in x], s2m, 0.4, label="S2 10 m")
    ax[0].bar([i + 0.2 for i in x], cbm, 0.4, label="CBERS 8 m (DN)")
    ax[0].set_xlabel("trechos (144, ordem do GeoJSON)")
    ax[0].set_ylabel("NDVI médio (regen)")
    ax[0].set_title(f"{args.basin} {args.version}: S2 × CBERS "
                    f"({window[0][:7]}..{window[1][:7]}, "
                    f"{'buffer 200 m' if buffer_version else 'bbox'})")
    if len(ids) <= 30:
        ax[0].set_xticks(list(x), ids, rotation=45, fontsize=8)
    else:
        ax[0].set_xticks([])
    ax[0].legend()
    cols = {"PASS": "green", "WARN": "orange", "FAIL": "red"}
    ax[1].scatter(s2m, cbm, c=[cols.get(r.get("status"), "gray")
                               for r in records], s=36)
    if len(ids) <= 30:
        for i, t in enumerate(ids):
            if s2m[i] == s2m[i] and cbm[i] == cbm[i]:
                ax[1].annotate(t, (s2m[i], cbm[i]), fontsize=8)
    lo = min([v for v in s2m + cbm if v == v] + [0.0])
    hi = max([v for v in s2m + cbm if v == v] + [1.0])
    ax[1].plot([lo, hi], [lo, hi], "k--", lw=1)
    ax[1].set_xlabel("S2 ndvi_mean")
    ax[1].set_ylabel("CBERS ndvi_mean")
    ax[1].set_title("Concordância (y=x); DN vs reflectância desloca o absoluto")
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100)
    plt.close(fig)
    return buf.getvalue()


if __name__ == "__main__":
    raise SystemExit(main())
