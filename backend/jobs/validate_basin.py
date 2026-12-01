#!/usr/bin/env python3
"""Validação da qualidade dos dados de uma bacia/versão v2 (só LEITURA).

Bateria V1..V12 sobre os artefatos publicados por build_basin.py/build_sr.py:
  V1 consistência interna (score/banda/summary/manifest/methods);
  V2 cobertura das janelas S2 (n_cenas, fração válida, intervalos);
  V3 plausibilidade física (direção pre→pos→regen, componentes);
  V4 SR além dos gates (COGs locais: NaN, intervalo, n_tiles, figura 10m×SR);
  V5 aderência ao terreno conhecido (nomes, bbox, ordem);
  V6 proveniência (gaps + SHA dos pesos recomputado);
  V7 crosscheck inter-sensores (S2 × CBERS-4A) na janela `regen` do score
     (v4: 2026); WARN explícito se o crosscheck não cobrir essa janela ou se
     o CBERS estiver indisponível (nunca aceita 2025 em silêncio);
  V8 máscara do buffer (v4): buffer_m, método, bbox derivado, cobertura e
     rejeição de máscara vazia;
  V9 baseline same-season (v4): janela jun–ago/2023 presente no
     manifest/methods e stats_baseline em todos os trechos;
  V10 confiança e intervalo do escore (v4): n_cenas_min/valid_fraction/
     score_ci/confidence presentes e coerentes com a regra publicada;
  V11 bandas relativas (v4): método/cortes publicados, cortes absolutos
     preservados, distribuição percentílica e rebaixamento por CI
     (`band_reason`) coerentes com o escore e o intervalo;
  V12 sensibilidade dos pesos (v4): 1000 sorteios Dirichlet semeados sobre os
     componentes publicados, resumo (overlap do top-20 / Kendall tau)
     reconciliado com o methods.json e `rank_stability` por trecho, com os
     trechos instáveis do top-20 sinalizados;
  V13 convergência da v4 (v5, spec #15): lê
     ``v2_validation/convergencia_v4.json``, confere schema, n, fontes,
     limitações e, quando a v4 está no data-root, os hashes congelados;
  V14 geometria e cobertura (v5-geometria, ticket #20): buffer variável e
     fallback por trecho (método declarado e reconciliado), HAND, máscaras,
     APP, cobertura e ablação;
  V15 sinal/ablação (v5-sinal): índices ópticos, SAR VV/VH, série 2019–2026,
     gap-fill declarado, coverage reconciliado, ablação pareada
     v5-geometria×v5-sinal (escore, rank estável e confiança menos saturada)
     e `signal_v5` coerente por trecho;
  V16 conectividade de paisagem (v5-conectividade, ticket #23): MapBiomas,
     floresta 1/5 km, fragmento/grafo, normalização, pesos v4 preservados,
     coverage, ablação v5-sinal×v5-conectividade e `connectivity_v5`
     coerente por trecho.
  V17 custo/acesso e portfólio (v5-portfolio, ticket #24): OSM+DEM por
     trecho, custo relativo transparente (sem tabela real), pesos v4 com
     somente o componente cost substituído, coverage, portfólio top-20 sob
     orçamento, comparação com o top-20 individual e ablação
     v5-conectividade×v5-portfolio.
  V18 incerteza e congelamento (v5, ticket #25): Monte Carlo de pesos,
     insumos e geometria com seed, intervalos/rank stability por trecho,
     top-20 estável/instável, hashes do freeze, invariância do escore em
     relação à v5-portfolio, v4 intocada e v4 ainda latest.

Uso:
    /tmp/orbee-jobs/bin/python backend/jobs/validate_basin.py \
      --basin taquari --version v1 \
      --out v2_validation/evidencias/taquari_v1_validacao.json \
      --fig v2_validation/evidencias/taquari_sr_25m.png

Saída: JSON com vereditos PASS/WARN/FAIL por gate, veredito global e
`verdicts` separando a consistência (V1–V6 + V8–V12) do crosscheck V7.
Sem verdade de campo, o veredito máximo é "consistente + plausível + fiel".
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

# Cortes da bateria (documentados no relatório)
TOP_N = 3
MIN_VALID_POS = 0.40
MIN_VALID_REGEN = 0.60
LEN_TOL = 0.20      # comprimento geodésico vs length_m
AREA_TOL = 0.05     # area_ha vs comprimento×faixa
SCORE_TOL = 1e-6
OUT_OF_RANGE_WARN = 0.01  # fração de pixels SR fora de [-1,1] que vira FAIL
BASELINE_WINDOW = ["2023-06-01", "2023-08-31"]
SEASON_MONTHS = (6, 7, 8)  # inverno (jun–ago): baseline, pós e regen

# Hashes congelados da v4 (docs/v5/03-congelamento-v4.md). O V18 só compara
# quando a bacia é taquari e a pasta v4 existe; outra bacia não é afetada.
V4_SHA256 = {
    "manifest.json": "8be075fe5becca048511970ccad63b333b244db9120b0cd5647d8d5438f8d155",
    "methods.json": "f8e5fd383765c42ade22d9ac8f717b15b4b84b7e7e602576a605ff5c4e807e03",
    "reaches.geojson": "bca8c7c181b119b5f2994c8a80f09bc30e5a488e220887c677b08c8197160e1b",
    "summary.json": "c7563ba688cc8e179e3a12529565dd2522f4592474a5376ed809d75fe738945e",
    "crosscheck.json": "e935c72a3b64a8d3c45fbbf75e7e2a0d7cd32283bd9e247bdf07e049c7092160",
    "validation.json": "fcfd0909f8b7d8a1c957669bd5ddc2b73cecbb2ffd26dbeea9475fb2424d9a69",
    "sr_summary.json": "5431abbca278ea11c72244793bf1612e903fd7dc3d42b9c3f6478c2f2d5e2879",
    "field.json": "35ae7ad8a84ed6253db23898c924bc095a0b7eadf5c07a60aa9df6b661fdbb6b",
}

# Mapa público dos gates novos (V13–V18). O V7 continua separado e V1–V12
# são herdados; a numeração segue o spec #15, com portfólio e incerteza
# separados em V17/V18 quando a implementação dividiu o antigo V16.
GATE_MAP = {
    "V13": "convergência da v4 (schema, n, fontes, limitações e hashes)",
    "V14": "geometria/cobertura (buffer variável ou fallback, HAND, máscaras)",
    "V15": "sinal/ablação (S1, NDMI/EVI/SAVI, série, gap-fill, cobertura)",
    "V16": "conectividade (MapBiomas, floresta 1/5 km, grafo de manchas)",
    "V17": "custo/acesso e portfólio (OSM+DEM, orçamento, top-20)",
    "V18": "incerteza e congelamento (Monte Carlo, hashes, v4 latest)",
}

CONVERGENCE_ARTIFACT = Path("v2_validation") / "convergencia_v4.json"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Valida artefatos v2 (só leitura)")
    p.add_argument("--basin", default="taquari")
    p.add_argument("--version", default="v1")
    p.add_argument("--data-root", default=None,
                   help="padrão: backend/data/basins")
    p.add_argument("--out", required=True)
    p.add_argument("--fig", default=None)
    return p.parse_args(argv)


def check(status, detail, checks, gate):
    checks.append({"gate": gate, "status": status, "detail": detail})
    return status


def _same_dry_season(window) -> bool:
    """True se a janela é jun–ago de um único ano (mesma estação)."""
    try:
        ini, fim = (dt.date.fromisoformat(str(x)) for x in window)
    except (TypeError, ValueError):
        return False
    return (ini.year == fim.year
            and ini.month == SEASON_MONTHS[0]
            and fim.month == SEASON_MONTHS[-1]
            and ini < fim)


def _check_v13_convergence(checks, *, basin: str, version: str,
                           vdir: Path) -> bool:
    """V13 — contrato do artefato de convergência da v4.

    O gate é aplicável às versões v5 do Taquari (a v4 congelada é a base do
    ranking). A v4 publicada mantém V1–V12 e o validation.json congelado.
    """
    if basin != "taquari" or not version.startswith("v5"):
        return False
    path = REPO_ROOT / CONVERGENCE_ARTIFACT
    if not path.is_file():
        check("FAIL", f"ausente: {CONVERGENCE_ARTIFACT.as_posix()}",
              checks, "V13")
        return True
    try:
        doc = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        check("FAIL", f"convergencia_v4.json ilegível: {exc}", checks, "V13")
        return True
    v4_dir = vdir.parent / "v4"
    try:
        from app.services.convergence_v4 import (
            SCHEMA as CONVERGENCE_SCHEMA,
            validate_artifact,
        )

        validate_artifact(doc, v4_dir=v4_dir if v4_dir.is_dir() else None)
    except Exception as exc:  # noqa: BLE001
        check("FAIL", f"convergencia_v4.json inválido: {exc}", checks, "V13")
        return True
    n = int(doc["v4"]["n_reaches"])
    check("PASS", f"convergencia_v4.json schema {CONVERGENCE_SCHEMA}; "
          f"n={n} trechos reconciliado com o design", checks, "V13")
    sources = doc.get("sources") or []
    check("PASS", f"convergencia_v4.json: {len(sources)} fontes e limitações "
          f"declaradas para {len(doc.get('references') or {})} referências",
          checks, "V13")
    if v4_dir.is_dir():
        n_hashes = len(doc["v4"].get("files_sha256") or {})
        check("PASS", f"hashes SHA-256 de {n_hashes} artefatos da v4 conferem",
              checks, "V13")
    else:
        check("WARN", "v4 ausente no data-root: hashes da convergência não "
              "recomputados", checks, "V13")
    return True


def main(argv=None) -> int:
    from app.core.priority_weights import WEIGHTS, band_for
    from app.services.bands import (
        BAND_ORDER,
        apply_ci_downgrade,
        band_for_score,
    )
    from app.services.confidence import (
        confidence_label,
        n_cenas_min as min_cenas,
        valid_fraction_from_stats,
    )
    from app.services.reaches_service import score_all, stable_reach_id

    args = parse_args(argv)
    root = Path(args.data_root) if args.data_root else REPO_ROOT / "backend" / "data" / "basins"
    vdir = root / args.basin / args.version
    checks: list[dict] = []

    def J(name):
        p = vdir / name
        if not p.is_file():
            check("FAIL", f"ausente: {name}", checks, "V0")
            raise SystemExit(f"artefato ausente: {p}")
        return json.loads(p.read_text())

    manifest, methods, summary = J("manifest.json"), J("methods.json"), J("summary.json")
    fc = J("reaches.geojson")
    feats = fc.get("features", [])

    # Janelas declaradas no manifest (v4: baseline/pre/pos/regen_2025/regen;
    # v1–v3: pre/pos/regen). As stats por trecho são `stats_<janela>`.
    windows = manifest.get("windows") or methods.get("windows") or {
        "pre": ["2024-01-01", "2024-03-31"],
        "pos": ["2024-06-01", "2024-08-31"],
        "regen": ["2025-06-01", "2025-08-31"],
    }
    stats_windows = [f"stats_{w}" for w in windows]

    # Bandas: v4 publica o método percentílico no methods.json; versões
    # antigas (ou payloads sem o campo) seguem o corte absoluto legado.
    band_method = methods.get("band_method", "absolute")
    band_cutoffs = (methods.get("band_cutoffs")
                    or (methods.get("bands") or {}).get("cutoffs") or {})

    def published_band(score, score_ci):
        if band_method == "percentile":
            b = band_for_score(score, band_cutoffs)
            return apply_ci_downgrade(b, score_ci, band_cutoffs)
        return band_for(score), None

    # ---- V1: consistência interna ----
    if abs(sum(methods.get("weights", {}).values()) - 1.0) < 1e-9:
        check("PASS", "pesos somam 1", checks, "V1")
    else:
        check("FAIL", f"pesos não somam 1: {methods.get('weights')}", checks, "V1")

    # score_all usa vizinhos (ordens adjacentes por rio); ordens podem
    # repetir entre linhas OSM distintas — reexecuta na lista cheia e
    # casa por id (nunca por (rio, ordem)).
    raw = [{"id": f["properties"].get("id"),
            "river_key": f["properties"].get("river"), "order": f["properties"].get("order"),
            "stats_baseline": f["properties"].get("stats_baseline") or {},
            "stats_pre": f["properties"].get("stats_pre") or {},
            "stats_pos": f["properties"].get("stats_pos") or {},
            "stats_regen_2025": f["properties"].get("stats_regen_2025") or {},
            "stats_regen": f["properties"].get("stats_regen") or {},
            "score_ci": f["properties"].get("score_ci"),
            "connectivity_component": f["properties"].get(
                "connectivity_component"),
            "cost_component": f["properties"].get("cost_component"),
            "area_ha": f["properties"].get("area_ha", 5.0)} for f in feats]
    rescored = {r["id"]: r for r in score_all(raw)}
    nok = 0
    for f in feats:
        p = f["properties"]
        s = rescored.get(p.get("id"))
        if s is None:
            check("FAIL", f"{p.get('id')}: não reexecutado", checks, "V1")
            continue
        ok = (abs(s["score"] - p.get("score", -9)) <= SCORE_TOL
              and s["components"] == p.get("components")
              and s["valid_fraction"] == p.get("valid_fraction")
              and s["delta_regen"] == p.get("delta_regen")
              and published_band(p.get("score"), p.get("score_ci"))
              == (p.get("band"), p.get("band_reason") or None)
              and (p.get("confidence") is None
                   or s["confidence"] == p["confidence"])
              and (p.get("score_ci") is None
                   or s["score_ci"] == p["score_ci"])
              and (p.get("n_cenas_min") is None
                   or s["n_cenas_min"] == p["n_cenas_min"]))
        if not ok:
            nok += 1
            check("FAIL", f"{p.get('id')}: score/banda divergente "
                  f"(pub {p.get('score')}/{p.get('band')} vs calc {s['score']}/"
                  f"{published_band(p.get('score'), p.get('score_ci'))})",
                  checks, "V1")
    if nok == 0:
        check("PASS", f"score/banda/componentes reexecutados em {len(feats)} trechos", checks, "V1")

    bands: dict[str, int] = (
        {label: 0 for label in BAND_ORDER} if band_method == "percentile" else {}
    )
    for f in feats:
        bands[f["properties"]["band"]] = bands.get(f["properties"]["band"], 0) + 1
    if (summary.get("n_reaches") == len(feats) and summary.get("bands") == bands
            and manifest.get("n_reaches") == len(feats)
            and manifest.get("methods_version") == methods.get("methods_version")):
        check("PASS", f"summary/manifest reconciliam ({len(feats)} trechos, {bands})", checks, "V1")
    else:
        check("FAIL", f"summary/manifest divergem: {summary} vs {bands}", checks, "V1")

    # ---- geometrias ----
    from pyproj import Geod
    from shapely.geometry import shape

    geod = Geod(ellps="WGS84")
    pb = manifest.get("pilot_bbox")
    geometry_meta = manifest.get("geometry") or {}
    signal_meta = manifest.get("signal") or {}
    connectivity_meta = manifest.get("connectivity") or {}
    portfolio_meta = manifest.get("portfolio") or {}
    freeze_meta = manifest.get("freeze") or {}
    uncertainty_meta = manifest.get("uncertainty") or {}
    variable_buffer = (
        geometry_meta.get("buffer_method") == "variable_width"
        or str(manifest.get("mask_method") or "").startswith("variable_")
    )
    n_geo_fail = 0
    for f in feats:
        p = f["properties"]
        try:
            g = shape(f["geometry"])
            lons, lats = zip(*list(g.coords))
            if not (-180 <= min(lons) <= max(lons) <= 180 and -90 <= min(lats) <= max(lats) <= 90):
                raise ValueError("coords fora do WGS84")
            glen = abs(geod.line_length(list(lons), list(lats)))
            if "length_m" not in p:
                check("WARN", f"{p.get('id')}: length_m/centroide não publicados "
                      f"(geodésico {glen:.0f} m; recomendo publicar no próximo build)",
                      checks, "V1")
            elif abs(glen - p["length_m"]) / max(glen, 1) > LEN_TOL:
                raise ValueError(f"length_m {p['length_m']} vs geodésico {glen:.0f}")
            if not (50 <= glen <= 650):
                check("WARN", f"{p.get('id')}: segmento atípico ({glen:.0f} m; "
                      "provável resto terminal de linha OSM)", checks, "V1")
            if variable_buffer:
                gv = p.get("geometry_v5") or {}
                buf_ha = float(gv.get("buffer_area_ha") or 0)
                frac = float(gv.get("frac_restorable") or 0)
                expected_area = buf_ha * frac
                if buf_ha <= 0 or not 0 < frac <= 1:
                    raise ValueError(
                        f"buffer_area_ha/frac_restorable inválidos: {buf_ha}/{frac}")
                if abs(float(p.get("area_ha", 0)) - expected_area) / max(expected_area, 1e-9) > AREA_TOL:
                    raise ValueError(
                        f"area_ha {p.get('area_ha')} incompatível com "
                        f"buffer restaurável {expected_area:.4f}")
            elif abs(p.get("area_ha", 0) - glen * 2 * manifest.get("buffer_m", 200) / 10000) / max(p["area_ha"], 1e-9) > AREA_TOL:
                raise ValueError("area_ha incompatível com comprimento×faixa")
            c = g.centroid
            if pb and not (pb[0] <= c.x <= pb[2] and pb[1] <= c.y <= pb[3]):
                raise ValueError("centroide fora do pilot_bbox")
            rid = stable_reach_id(p.get("river"), p.get("order"), c.x, c.y)
            if rid != p.get("id"):
                check("WARN", f"{p.get('id')}: id não reproduz da geometria "
                      f"(possível borda de arredondamento .1f)", checks, "V1")
        except Exception as e:  # noqa: BLE001
            n_geo_fail += 1
            check("FAIL", f"{p.get('id')}: geometria — {e}", checks, "V1")
    if n_geo_fail == 0:
        check("PASS", f"{len(feats)} geometrias válidas (~500 m, centroides no piloto)", checks, "V1")

    # ---- V2: cobertura S2 ----
    for f in feats:
        p = f["properties"]
        for w in stats_windows:
            s = p.get(w) or {}
            if s.get("no_scenes") or s.get("status") == "no_scenes":
                check("FAIL", f"{p['id']}/{w}: sem cenas (no_scenes) — janela "
                      "não pode publicar zeros silenciosos", checks, "V2")
                continue
            if s.get("n_cenas") == 0:
                check("FAIL", f"{p['id']}/{w}: n_cenas=0 sem status "
                      "`no_scenes` (zero silencioso)", checks, "V2")
                continue
            if s.get("n_cenas", 0) < TOP_N:
                check("WARN", f"{p['id']}/{w}: n_cenas={s.get('n_cenas')} < top_n={TOP_N} "
                      "(janela apertada; déficit de cobertura)", checks, "V2")
            no_valid = (int(s.get("n_pixels_validos") or 0) == 0
                        and s.get("valid_status") == "no_valid_pixels")
            if no_valid:
                # Sem pixel válido é ausência de observação: NDVI null
                # declarado, não NaN nem zero silencioso.
                for k in ("ndvi_mean", "ndvi_min", "ndvi_max"):
                    if s.get(k) is not None:
                        check("FAIL", f"{p['id']}/{w}.{k}={s.get(k)} deveria "
                              "ser null (n_pixels_validos=0)", checks, "V2")
                for k in ("frac_critico", "frac_moderado", "frac_validos"):
                    v = s.get(k)
                    if v is None or not (0.0 <= v <= 1.0):
                        check("FAIL", f"{p['id']}/{w}.{k}={v} fora do "
                              "intervalo", checks, "V2")
                continue
            for k in ("ndvi_mean", "ndvi_min", "ndvi_max", "frac_critico", "frac_moderado", "frac_validos"):
                v = s.get(k)
                if v is None or not (math.isfinite(float(v))
                                     and (-1.5 <= v <= 1.5 if "ndvi" in k
                                          else 0.0 <= v <= 1.0)):
                    check("FAIL", f"{p['id']}/{w}.{k}={v} fora do intervalo", checks, "V2")
        if (p.get("stats_pos") or {}).get("frac_validos", 1) < MIN_VALID_POS:
            check("WARN", f"{p['id']}: frac_validos pos baixo "
                  f"({(p.get('stats_pos') or {}).get('frac_validos')})", checks, "V2")
        if (p.get("stats_regen") or {}).get("frac_validos", 1) < MIN_VALID_REGEN:
            check("WARN", f"{p['id']}: frac_validos regen baixo", checks, "V2")
    if not any(c["gate"] == "V2" and c["status"] == "FAIL" for c in checks):
        check("PASS", "intervalos S2 íntegros; déficits só como WARN", checks, "V2")

    # ---- V3: plausibilidade física ----
    def _ndvi_mean(stats):
        v = (stats or {}).get("ndvi_mean")
        if isinstance(v, (int, float)) and math.isfinite(float(v)):
            return float(v)
        return None

    pairs = [(f["properties"].get("stats_pre"),
              f["properties"].get("stats_pos"),
              f["properties"].get("stats_regen")) for f in feats]
    cmp_q = [(pre, pos) for pre, pos, _ in pairs
             if _ndvi_mean(pre) is not None and _ndvi_mean(pos) is not None]
    cmp_r = [(pos, reg) for _, pos, reg in pairs
             if _ndvi_mean(pos) is not None and _ndvi_mean(reg) is not None]
    qf = sum(1 for pre, pos in cmp_q
             if _ndvi_mean(pos) < _ndvi_mean(pre))
    rc = sum(1 for pos, reg in cmp_r
             if _ndvi_mean(reg) > _ndvi_mean(pos))
    if cmp_q and qf >= len(cmp_q) - 1:
        check("PASS", f"queda pre→pos em {qf}/{len(cmp_q)} comparáveis "
              "(dano do evento)", checks, "V3")
    else:
        check("WARN", f"queda pre→pos só em {qf}/{len(cmp_q)} comparáveis",
              checks, "V3")
    if cmp_r and rc >= len(cmp_r) - 1:
        check("PASS", f"recuperação pos→regen em {rc}/{len(cmp_r)} "
              "comparáveis", checks, "V3")
    else:
        check("WARN", f"recuperação pos→regen só em {rc}/{len(cmp_r)} "
              "comparáveis", checks, "V3")
    for f in feats:
        p = f["properties"]
        # v4: risco contra a baseline same-season; v1–v3: contra o pré (legado).
        # v5: a referência segue a mesma regra do score (baseline só se
        # utilizável; máscara restaurável vazia na baseline cai no pré).
        baseline_stats = p.get("stats_baseline") or {}
        try:
            from app.services.confidence import usable_baseline_stats

            use_baseline = usable_baseline_stats(baseline_stats)
        except Exception:  # noqa: BLE001
            use_baseline = bool(baseline_stats)
        reference = baseline_stats if use_baseline else (
            p.get("stats_pre") or baseline_stats)
        exp_risk = max(0.0, min(1.0, ((p.get("stats_pos") or {}).get("frac_critico", 0)
                                       - reference.get("frac_critico", 0)) * 3.0))
        if abs(exp_risk - p["components"]["risk"]) > 1e-3:
            check("FAIL", f"{p['id']}: risk inconsistente", checks, "V3")
    check("PASS", "risk = surgimento de criticidade em todos", checks, "V3")

    # ---- V4: SR além dos gates ----
    import numpy as np

    srs = vdir / "sr_summary.json"
    if srs.is_file():
        doc = json.loads(srs.read_text())
        figs = []
        for r in doc.get("reaches", []):
            rd = vdir / "sr" / r["id"]
            tif = rd / "ndvi_sr.tif"
            if not tif.is_file():
                check("FAIL", f"{r['id']}: ndvi_sr.tif ausente", checks, "V4")
                continue
            import rasterio

            with rasterio.open(tif) as ds:
                a = ds.read(1).astype("float64")
            finite = np.isfinite(a)
            out = finite & ((a < -1) | (a > 1))
            frac_out = float(out.sum() / max(finite.sum(), 1))
            status = "PASS" if frac_out <= OUT_OF_RANGE_WARN else "FAIL"
            check(status, f"{r['id']}: pixels SR fora de [-1,1] = {frac_out:.4f} "
                  f"(média {float(a[finite].mean()):.3f}, n={int(finite.sum())})", checks, "V4")
            n_png = sum(1 for _ in (rd / "tiles" / "ndvi_sr").rglob("*.png"))
            if n_png != r.get("n_tiles"):
                check("FAIL", f"{r['id']}: n_tiles {r.get('n_tiles')} vs {n_png} em disco", checks, "V4")
            else:
                check("PASS", f"{r['id']}: {n_png} tiles íntegros em disco", checks, "V4")
            figs.append((r["id"], a, r.get("g1", {}), r.get("g2", {})))
        if args.fig and figs:
            import warnings

            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt

            n = len(figs)
            warnings.simplefilter("ignore", RuntimeWarning)
            figm, ax = plt.subplots(n, 2, figsize=(14, 4.2 * n), squeeze=False)
            for i, (rid, a, g1, g2) in enumerate(figs):
                h, w = a.shape
                a10 = np.nanmean(a[: h // 4 * 4, : w // 4 * 4].reshape(h // 4, 4, w // 4, 4), axis=(1, 3))
                kw = {"vmin": -0.2, "vmax": 0.9, "cmap": "YlGn"}
                ax[i][0].imshow(np.ma.masked_invalid(a10), **kw, interpolation="nearest")
                ax[i][0].set_title(f"{rid} — 10 m (coarsened)")
                ax[i][1].imshow(np.ma.masked_invalid(a), **kw, interpolation="nearest")
                ax[i][1].set_title(f"{rid} — 2,5 m SR "
                                    f"(G1 {g1.get('status')}, G2 {g2.get('status')})")
                for j in (0, 1):
                    ax[i][j].set_xticks([]), ax[i][j].set_yticks([])
            figm.suptitle(f"Taquari {args.version}: NDVI 10 m vs SR 2,5 m (SEN2SRLite x4)", fontsize=13)
            figm.tight_layout()
            figm.savefig(args.fig, dpi=100)
            check("PASS", f"figura 10m×SR em {args.fig}", checks, "V4")
    else:
        check("WARN", "sem sr_summary (versão sem SR)", checks, "V4")

    # ---- V7: crosscheck inter-sensores (S2 × CBERS-4A) ----
    cc = vdir / "crosscheck.json"
    if cc.is_file():
        doc = json.loads(cc.read_text())
        expected_regen = (windows.get("regen")
                          if isinstance(windows, dict) else None)
        got_window = doc.get("window") if isinstance(doc.get("window"), dict) else {}
        got_regen = got_window.get("regen")
        if got_regen is None:
            check("WARN", "crosscheck.json sem janela declarada: impossível "
                  "provar que cobre a regen do score", checks, "V7")
        elif expected_regen and list(got_regen) == list(expected_regen):
            check("PASS", f"crosscheck na janela regen {expected_regen[0]}.."
                  f"{expected_regen[1]} (a mesma do score)", checks, "V7")
        else:
            check("WARN", f"crosscheck em {got_regen} ≠ regen {expected_regen}: "
                  "não cobre a janela do score; 2025 não é reutilizado em "
                  "silêncio", checks, "V7")

        n_expected = manifest.get("n_reaches") or len(feats)
        n_doc = len(doc.get("reaches", []))
        if n_expected and n_doc < n_expected:
            check("WARN", f"crosscheck cobre {n_doc}/{n_expected} trechos: "
                  "justificar os ausentes no relatório", checks, "V7")
        else:
            check("PASS", f"crosscheck cobre {n_doc}/{n_expected} trechos",
                  checks, "V7")

        avail = doc.get("availability") or {}
        if avail.get("available") is False or doc.get("status") == "WARN":
            check("WARN", "CBERS indisponível na janela: "
                  f"{avail.get('note') or doc.get('note') or 'sem nota'}",
                  checks, "V7")
        else:
            for r in doc.get("reaches", []):
                st = r.get("status", "FAIL")
                if r.get("reason"):
                    check(st, f"{r.get('id')}: {r.get('reason')}", checks, "V7")
                    continue
                check(st, f"{r.get('id')}: S2×CBERS "
                      f"Δmean={r.get('delta_ndvi_mean')} "
                      f"Δcrit={r.get('delta_frac_critico')} "
                      f"(cenas: {len(r.get('scene_ids', []))})", checks, "V7")
        rho = doc.get("rank_corr_spearman")
        n_pairs = sum(1 for r in doc.get("reaches", [])
                      if isinstance(r.get("s2_ndvi_mean"), (int, float))
                      and isinstance(r.get("cbers_ndvi_mean"), (int, float)))
        if rho is not None and rho < 0.5:
            check("WARN", f"ordenação S2×CBERS inconclusiva (Spearman {rho}, "
                  f"n={n_pairs}; viés absoluto DN-vs-SR domina; campo decide)",
                  checks, "V7")
        elif rho is not None:
            check("PASS", f"ordenação S2×CBERS preservada (Spearman {rho}, "
                  f"n={n_pairs})", checks, "V7")
    else:
        check("WARN", "sem crosscheck.json (Fase A não rodada p/ esta versão; "
              "v4 exige a janela regen 2026)", checks, "V7")

    # ---- V8: máscara do buffer (v4) ----
    mask_method = str(manifest.get("mask_method") or "")
    buffer_m = manifest.get("buffer_m")
    is_buffer_version = ("buffer" in mask_method.lower()
                         or args.version == "v4")
    if not is_buffer_version:
        check("WARN", "versão sem medição no buffer (pré-v4): V8 não se aplica",
              checks, "V8")
    else:
        if buffer_m and buffer_m > 0 and "buffer" in mask_method.lower():
            check("PASS", f"buffer_m={buffer_m} m, máscara={mask_method}",
                  checks, "V8")
        else:
            check("FAIL", f"manifest sem buffer/máscara: buffer_m={buffer_m}, "
                  f"mask_method={mask_method!r}", checks, "V8")

        if manifest.get("bbox_method") == "buffer_bounds_plus_margin":
            check("PASS", "bbox derivado do buffer + margem "
                  f"({manifest.get('buffer_margin_m')} m)", checks, "V8")
        else:
            check("FAIL", "bbox_method ausente/incorreto: "
                  f"{manifest.get('bbox_method')!r}", checks, "V8")

        sb = manifest.get("search_bbox")
        if (isinstance(sb, list) and len(sb) == 4
                and -180 <= sb[0] < sb[2] <= 180
                and -90 <= sb[1] < sb[3] <= 90):
            check("PASS", f"search_bbox do build dentro do WGS84: {sb}",
                  checks, "V8")
        else:
            check("FAIL", f"search_bbox inválido: {sb}", checks, "V8")

        n_ok = 0
        for f in feats:
            p = f["properties"]
            rb = p.get("search_bbox")
            c = shape(f["geometry"]).centroid if f.get("geometry") else None
            if (not (isinstance(rb, list) and len(rb) == 4)
                    or c is None
                    or not (rb[0] <= c.x <= rb[2] and rb[1] <= c.y <= rb[3])):
                check("FAIL", f"{p.get('id')}: search_bbox ausente ou não contém "
                      "o centroide", checks, "V8")
                continue
            for w in stats_windows:
                s = p.get(w) or {}
                n = s.get("n_pixels_buffer")
                if n is None:
                    check("FAIL", f"{p.get('id')}/{w}: n_pixels_buffer ausente "
                          "(máscara não rastreada)", checks, "V8")
                    continue
                if n <= 0:
                    check("FAIL", f"{p.get('id')}/{w}: máscara vazia "
                          f"(n_pixels_buffer={n})", checks, "V8")
                    continue
                nv = s.get("n_pixels_validos")
                fv = s.get("frac_validos")
                if (nv is None or not isinstance(nv, (int, float))
                        or not 0 <= nv <= n or fv is None
                        or abs(float(fv) - float(nv) / n) > 0.01):
                    check("FAIL", f"{p.get('id')}/{w}: "
                          f"n_pixels_validos={nv} incompatível com "
                          f"n_pixels_buffer={n}/frac_validos={fv}",
                          checks, "V8")
                    continue
                if "buffer" not in str(s.get("mask_method", "")).lower():
                    check("FAIL", f"{p.get('id')}/{w}: mask_method pub "
                          f"{s.get('mask_method')!r} não é buffer", checks, "V8")
                    continue
                if variable_buffer:
                    gv = p.get("geometry_v5") or {}
                    buf_m2 = float(gv.get("buffer_area_m2") or 0)
                    n = gv.get("n_pixels_buffer")
                    if buf_m2 <= 0 or not isinstance(n, (int, float)):
                        check("FAIL", f"{p.get('id')}/{w}: geometry_v5 sem "
                              "buffer_area_m2/n_pixels_buffer", checks, "V8")
                        continue
                    expected = buf_m2 / 100.0  # pixels de 10 m
                    if float(s.get("n_pixels_validos") or 0) > float(
                            gv.get("n_pixels_restorable") or 0):
                        check("FAIL", f"{p.get('id')}/{w}: válidos "
                              f"{s.get('n_pixels_validos')} > restaurável "
                              f"{gv.get('n_pixels_restorable')}", checks, "V8")
                        continue
                else:
                    expected = ((2 * float(buffer_m) * float(p.get("length_m") or 500)
                                 + 3.141592653589793 * float(buffer_m) ** 2) / 100.0)
                ratio = float(n) / max(expected, 1.0)
                if not (0.4 <= ratio <= 2.5):
                    check("FAIL", f"{p.get('id')}/{w}: cobertura do buffer "
                          f"atípica ({n} px vs ~{expected:.0f} esperados)",
                          checks, "V8")
                    continue
                n_ok += 1
        if feats and n_ok == len(feats) * len(stats_windows):
            check("PASS", f"máscara do buffer cobriu {n_ok}/{len(feats) * len(stats_windows)} "
                  "trechos×janelas com contagem de pixels compatível",
                  checks, "V8")

    # ---- V9: baseline same-season (v4) ----
    if not is_buffer_version:
        check("WARN", "versão sem baseline same-season (pré-v4): V9 não se aplica",
              checks, "V9")
    else:
        baseline = windows.get("baseline")
        declared = manifest.get("baseline_window")
        declared_meth = methods.get("baseline_window")
        if not baseline:
            check("FAIL", "manifest sem janela baseline (v4 exige jun–ago/2023)",
                  checks, "V9")
        else:
            if list(baseline) == BASELINE_WINDOW:
                check("PASS", f"baseline={baseline} declarada no manifest",
                      checks, "V9")
            else:
                check("FAIL", f"baseline inesperada: {baseline} "
                      f"(esperado {BASELINE_WINDOW})", checks, "V9")
            if (declared and declared_meth
                    and list(declared) == list(baseline) == list(declared_meth)):
                check("PASS", "baseline_window reconciliado entre manifest/methods",
                      checks, "V9")
            else:
                check("FAIL", f"baseline_window ausente/divergente: "
                      f"manifest={declared}, methods={declared_meth}",
                      checks, "V9")

        same_season = True
        for w in ("baseline", "pos", "regen"):
            win = windows.get(w)
            if win is None:
                continue
            if not _same_dry_season(win):
                same_season = False
                check("FAIL", f"{w}={win} fora da mesma estação jun–ago",
                      checks, "V9")
        if same_season:
            check("PASS", "baseline/pos/regen na mesma estação (jun–ago)",
                  checks, "V9")

        n_ok_base = 0
        for f in feats:
            p = f["properties"]
            s = p.get("stats_baseline") or {}
            if (not s or s.get("n_pixels_buffer", 0) <= 0
                    or "ndvi_mean" not in s or "frac_critico" not in s):
                check("FAIL", f"{p.get('id')}: stats_baseline ausente/vazia",
                      checks, "V9")
                continue
            n_ok_base += 1
        if feats and n_ok_base == len(feats):
            check("PASS", f"baseline presente em {n_ok_base}/{len(feats)} trechos",
                  checks, "V9")

    # ---- V10: confiança e intervalo do escore (v4) ----
    if not is_buffer_version:
        check("WARN", "versão sem confiança/CI (pré-v4): V10 não se aplica",
              checks, "V10")
    else:
        counts = {"low": 0, "medium": 0, "high": 0}
        n_ok_conf = 0
        for f in feats:
            p = f["properties"]
            rid = p.get("id")
            missing = [k for k in ("confidence", "score_ci", "n_cenas_min",
                                   "valid_fraction") if k not in p]
            if missing:
                check("FAIL", f"{rid}: campos de confiança ausentes: {missing}",
                      checks, "V10")
                continue
            stats_windows = {
                w: p.get(f"stats_{w}") or {}
                for w in ("baseline", "pre", "pos", "regen")
            }
            exp_n = min_cenas(stats_windows)
            exp_valid = valid_fraction_from_stats(stats_windows)
            ci = p.get("score_ci")
            if (not isinstance(ci, (list, tuple)) or len(ci) != 2
                    or not all(isinstance(v, (int, float)) for v in ci)
                    or not (0.0 <= float(ci[0]) <= float(ci[1]) <= 1.0)):
                check("FAIL", f"{rid}: score_ci inválido: {ci}", checks, "V10")
                continue
            try:
                pub_n = int(p.get("n_cenas_min"))
                pub_valid = float(p.get("valid_fraction"))
            except (TypeError, ValueError):
                check("FAIL", f"{rid}: n_cenas_min/valid_fraction não numéricos: "
                      f"{p.get('n_cenas_min')!r}/{p.get('valid_fraction')!r}",
                      checks, "V10")
                continue
            exp_conf = confidence_label(exp_n, exp_valid, ci)
            errors = []
            if pub_n != exp_n:
                errors.append(f"n_cenas_min {pub_n} vs {exp_n}")
            if abs(pub_valid - exp_valid) > 1e-3:
                errors.append(f"valid_fraction {pub_valid} vs {exp_valid}")
            if p.get("confidence") != exp_conf:
                errors.append(f"confidence {p.get('confidence')} vs {exp_conf}")
            if errors:
                check("FAIL", f"{rid}: " + "; ".join(errors), checks, "V10")
                continue
            if p.get("confidence") in counts:
                counts[p["confidence"]] += 1
            n_ok_conf += 1
            if not (float(ci[0]) - 1e-6 <= float(p.get("score", 0)) <= float(ci[1]) + 1e-6):
                check("WARN", f"{rid}: escore pontual {p.get('score')} fora do "
                      f"CI {ci} (bootstrap não cobre o valor publicado)",
                      checks, "V10")
        if feats and n_ok_conf == len(feats):
            check("PASS", f"confiança/CI coerentes em {n_ok_conf}/{len(feats)} "
                  f"trechos (low {counts['low']}, medium {counts['medium']}, "
                  f"high {counts['high']})", checks, "V10")
        summary_counts = summary.get("confidence_counts")
        if summary_counts is None:
            check("FAIL", "summary sem confidence_counts", checks, "V10")
        elif summary_counts != counts:
            check("FAIL", f"summary.confidence_counts {summary_counts} != "
                  f"features {counts}", checks, "V10")
        else:
            check("PASS", "summary.confidence_counts reconciliado", checks, "V10")

    # ---- V11: bandas relativas por percentil (v4) ----
    if band_method != "percentile":
        status = "FAIL" if (args.version == "v4" or is_buffer_version) else "WARN"
        check(status, "versão sem bandas relativas: V11 exige "
              "band_method=percentile na v4" if status == "FAIL"
              else "versão sem bandas relativas (pré-v4): V11 não se aplica",
              checks, "V11")
    else:
        from collections import Counter

        from app.services.bands import ABSOLUTE_CUTOFFS, BAND_SHARES, percentile_cutoffs

        meta = methods.get("bands") or {}
        shares = methods.get("band_shares") or meta.get("shares") or {}
        abs_cut = (methods.get("band_cutoffs_absolute")
                   or (meta.get("absolute") or {}).get("cutoffs") or {})

        if meta.get("method") == "percentile" and meta.get("relative") is True:
            check("PASS", "método publicado: band_method=percentile "
                  "(bandas relativas à distribuição da versão)", checks, "V11")
        else:
            check("FAIL", f"bloco bands ausente/errado: {meta.get('method')!r} "
                  f"relative={meta.get('relative')!r}", checks, "V11")

        if shares == BAND_SHARES:
            check("PASS", "fatias 10/25/40/25 publicadas", checks, "V11")
        else:
            check("FAIL", f"fatias divergentes: {shares} != {BAND_SHARES}",
                  checks, "V11")

        try:
            media = float(band_cutoffs["Média"])
            alta = float(band_cutoffs["Alta"])
            urgente = float(band_cutoffs["Urgente"])
            ordered = 0.0 <= media < alta < urgente <= 1.0
        except (KeyError, TypeError, ValueError):
            media = alta = urgente = None
            ordered = False
        if ordered:
            check("PASS", f"cortes p25/p65/p90 ordenados: "
                  f"Média≥{media} < Alta≥{alta} < Urgente≥{urgente}",
                  checks, "V11")
        else:
            check("FAIL", f"cortes ausentes/desordenados: {band_cutoffs}",
                  checks, "V11")

        if (methods.get("band_method_absolute") == "absolute"
                and abs_cut == ABSOLUTE_CUTOFFS):
            check("PASS", "cortes absolutos antigos preservados "
                  "(0,66/0,40/0,20) para comparação", checks, "V11")
        else:
            check("FAIL", f"cortes absolutos não preservados: {abs_cut}",
                  checks, "V11")

        # Os cortes publicados precisam reproduzir a distribuição dos escores.
        scores = [p.get("score") for p in
                  (f["properties"] for f in feats) if p is not None]
        try:
            exp_cut = percentile_cutoffs(scores)
            diffs = {k: abs(float(band_cutoffs.get(k, -9)) - exp_cut[k])
                     for k in ("Urgente", "Alta", "Média")}
            max_diff = max(diffs.values())
        except (TypeError, ValueError):
            exp_cut, diffs, max_diff = {}, {}, float("inf")
        if max_diff <= 5e-4:
            check("PASS", "cortes conferem com os percentis da distribuição "
                  f"({exp_cut})", checks, "V11")
        else:
            check("FAIL", f"cortes não seguem a distribuição: pub "
                  f"{band_cutoffs} vs calc {exp_cut}", checks, "V11")

        n_bad = 0
        n_down = 0
        for f in feats:
            p = f["properties"]
            if p.get("band_method") != "percentile":
                n_bad += 1
                check("FAIL", f"{p.get('id')}: band_method "
                      f"{p.get('band_method')!r} != 'percentile'", checks, "V11")
                continue
            expected = published_band(p.get("score"), p.get("score_ci"))
            if expected != (p.get("band"), p.get("band_reason") or None):
                n_bad += 1
                check("FAIL", f"{p.get('id')}: banda publicada "
                      f"{p.get('band')}/{p.get('band_reason')} != "
                      f"calculada {expected}", checks, "V11")
            if expected[1]:
                n_down += 1
        if n_bad == 0:
            check("PASS", f"bandas conferem com cortes+CI em {len(feats)} "
                  f"trechos ({n_down} rebaixados por CI)", checks, "V11")

        # Distribuição pontual (antes do rebaixamento) deve seguir as fatias.
        point_counts = Counter(band_for_score(p.get("score"), band_cutoffs)
                               for p in (f["properties"] for f in feats))
        expected_counts = {label: round(share * len(feats))
                           for label, share in BAND_SHARES.items()}
        tol = max(1, math.ceil(0.01 * max(len(feats), 1)))
        off = {label: (point_counts.get(label, 0), expected)
               for label, expected in expected_counts.items()
               if abs(point_counts.get(label, 0) - expected) > tol}
        if off:
            check("WARN", f"distribuição pontual fora da fatia (n pequeno/empates): "
                  f"{off} (tolerância {tol})", checks, "V11")
        else:
            check("PASS", f"distribuição pontual segue as fatias "
                  f"{dict(point_counts)}", checks, "V11")

        # Contagens publicadas = bandas pontuais após o rebaixamento por CI.
        expected_pub = Counter(
            published_band(p.get("score"), p.get("score_ci"))[0]
            for p in (f["properties"] for f in feats))
        actual = Counter(p["band"] for p in
                         (f["properties"] for f in feats))
        if actual == expected_pub:
            check("PASS", f"contagens pós-CI reconciliam: {dict(actual)}",
                  checks, "V11")
        else:
            check("FAIL", f"contagens pós-CI divergem: pub {dict(actual)} vs "
                  f"calc {dict(expected_pub)}", checks, "V11")

        full_counts = {label: actual.get(label, 0) for label in BAND_ORDER}
        if (summary.get("band_method") == "percentile"
                and summary.get("band_counts") == full_counts):
            check("PASS", "summary.band_counts/band_method reconciliados",
                  checks, "V11")
        else:
            check("FAIL", f"summary band_counts/method divergem: "
                  f"{summary.get('band_counts')}/{summary.get('band_method')} "
                  f"vs {full_counts}", checks, "V11")

        if (manifest.get("band_method") == "percentile"
                and manifest.get("band_cutoffs") == band_cutoffs):
            check("PASS", "manifest.band_method/band_cutoffs reconciliados",
                  checks, "V11")
        else:
            check("FAIL", f"manifest band_method/cutoffs divergem: "
                  f"{manifest.get('band_method')}/{manifest.get('band_cutoffs')}",
                  checks, "V11")

        empty = [label for label in BAND_ORDER if actual.get(label, 0) == 0]
        if empty:
            check("WARN", f"banda(s) vazia(s): {empty} — distribuição "
                  "publicada, mas o relatório precisa de outra rodada/corte",
                  checks, "V11")
        else:
            check("PASS", "quatro bandas populadas", checks, "V11")

    # ---- V12: sensibilidade dos pesos (v4) ----
    sensitivity = None
    if not is_buffer_version:
        check("WARN", "versão sem sensibilidade dos pesos (pré-v4): V12 não "
              "se aplica", checks, "V12")
    else:
        from app.services.sensitivity import (
            DIRICHLET_CONCENTRATION,
            DIRICHLET_DRAWS,
            DIRICHLET_SEED,
            RANK_STABILITY_THRESHOLD,
            TOP_N as SENSITIVITY_TOP_N,
            sensitivity_report,
            sensitivity_summary,
        )

        meta = methods.get("sensitivity") or {}
        try:
            published_draws = int(meta.get("draws"))
            published_concentration = float(meta.get("concentration"))
            published_seed = int(meta.get("seed"))
            published_top_n = int(meta.get("top_n"))
        except (TypeError, ValueError):
            published_draws = published_concentration = None
            published_seed = published_top_n = None

        config_ok = (
            meta.get("method") == "dirichlet_weights"
            and published_draws == DIRICHLET_DRAWS
            and published_concentration is not None
            and published_concentration > 0
            and published_seed is not None
            and published_top_n == SENSITIVITY_TOP_N
        )
        if config_ok:
            check("PASS", f"método publicado: {DIRICHLET_DRAWS} sorteios "
                  f"Dirichlet (concentração {published_concentration}, seed "
                  f"{published_seed}, top-{SENSITIVITY_TOP_N})", checks, "V12")
        else:
            check("FAIL", "bloco sensitivity ausente/fora do contrato: "
                  f"method={meta.get('method')!r}, draws={meta.get('draws')!r}, "
                  f"concentration={meta.get('concentration')!r}, "
                  f"seed={meta.get('seed')!r}, top_n={meta.get('top_n')!r}",
                  checks, "V12")

        sens_reaches = [
            {"id": f["properties"].get("id"),
             "components": f["properties"].get("components")}
            for f in feats
        ]
        try:
            sensitivity = sensitivity_report(
                sens_reaches,
                draws=published_draws or DIRICHLET_DRAWS,
                concentration=(published_concentration
                               or DIRICHLET_CONCENTRATION),
                seed=(published_seed
                      if published_seed is not None else DIRICHLET_SEED),
                top_n=published_top_n or SENSITIVITY_TOP_N,
                stability_threshold=float(
                    meta.get("rank_stability_threshold")
                    or RANK_STABILITY_THRESHOLD),
            )
        except (TypeError, ValueError) as exc:
            check("FAIL", f"sensibilidade não recomputável: {exc}",
                  checks, "V12")

        if sensitivity is not None:
            computed = sensitivity_summary(sensitivity)
            published = meta.get("summary") or {}
            diffs = []
            for key in ("top20_overlap_mean", "kendall_tau_mean"):
                try:
                    if abs(float(published.get(key)) - float(computed[key])) > 1e-9:
                        diffs.append(f"{key} pub {published.get(key)} vs "
                                     f"calc {computed[key]}")
                except (TypeError, ValueError):
                    diffs.append(f"{key} ausente/inválido: "
                                 f"{published.get(key)!r}")
            for key in ("top20_robust", "n_rank_unstable",
                        "rank_unstable_ids"):
                if published.get(key) != computed[key]:
                    diffs.append(f"{key} pub {published.get(key)!r} vs "
                                 f"calc {computed[key]!r}")
            if diffs:
                check("FAIL", "resumo de sensibilidade divergente: "
                      + "; ".join(diffs), checks, "V12")
            else:
                check("PASS", f"resumo reconciliado: overlap "
                      f"{computed['top20_overlap_mean']}, tau "
                      f"{computed['kendall_tau_mean']}, "
                      f"{computed['n_rank_unstable']} instáveis no top-20",
                      checks, "V12")

            bad = []
            published_by_id = {
                p.get("id"): p for p in
                (f["properties"] for f in feats)
            }
            for item in sensitivity["reaches"]:
                stab = item.get("rank_stability")
                if (not isinstance(stab, (int, float))
                        or not 0.0 <= float(stab) <= 1.0):
                    bad.append(f"{item.get('id')}: rank_stability={stab!r}")
                    continue
                pub = published_by_id.get(item["id"])
                if pub is None:
                    bad.append(f"{item['id']}: ausente do GeoJSON")
                    continue
                if pub.get("rank_stability") != item["rank_stability"]:
                    bad.append(
                        f"{item['id']}: rank_stability pub "
                        f"{pub.get('rank_stability')!r} vs "
                        f"{item['rank_stability']!r}")
                if pub.get("rank_unstable") != item["rank_unstable"]:
                    bad.append(
                        f"{item['id']}: rank_unstable pub "
                        f"{pub.get('rank_unstable')!r} vs "
                        f"{item['rank_unstable']!r}")
                if pub.get("baseline_rank") != item["baseline_rank"]:
                    bad.append(
                        f"{item['id']}: baseline_rank pub "
                        f"{pub.get('baseline_rank')!r} vs "
                        f"{item['baseline_rank']!r}")
            if len(sensitivity["reaches"]) != len(feats):
                bad.append(f"{len(sensitivity['reaches'])} trechos vs "
                           f"{len(feats)} features")
            if bad:
                check("FAIL", "rank_stability por trecho divergente/ausente: "
                      + "; ".join(bad[:5]), checks, "V12")
            else:
                check("PASS", f"rank_stability reconciliado por trecho em "
                      f"{len(feats)} features; "
                      f"{sensitivity['n_rank_unstable']} do top-20 "
                      "sinalizados", checks, "V12")

            if not 0.0 <= sensitivity["top20_overlap_mean"] <= 1.0:
                check("FAIL", "top20_overlap_mean fora de [0,1]: "
                      f"{sensitivity['top20_overlap_mean']}", checks, "V12")
            if not -1.0 <= sensitivity["kendall_tau_mean"] <= 1.0:
                check("FAIL", "kendall_tau_mean fora de [-1,1]: "
                      f"{sensitivity['kendall_tau_mean']}", checks, "V12")

    # ---- V13: convergência da v4 (spec #15) ----
    v13_applied = _check_v13_convergence(
        checks, basin=args.basin, version=args.version, vdir=vdir)

    # ---- V14: geometria e cobertura (v5-geometria, ticket #20) ----
    coverage = None
    ablation = None
    if not geometry_meta:
        # v4 e anteriores não têm o bloco: o gate não se aplica e a lista de
        # gates publicada no validation.json antigo não muda.
        pass
    else:
        from app.services.v5_geometry import (
            BUFFER_METHOD_METADATA_VALUES,
            assert_coverage_consistent,
            buffer_method_metadata,
        )

        live_geo = None
        try:
            live_geo = buffer_method_metadata(
                [f["properties"] for f in feats])
        except ValueError as exc:
            check("FAIL", f"buffer_method por trecho inválido: {exc}",
                  checks, "V14")
        declared_method = geometry_meta.get("buffer_method")
        if live_geo is None:
            pass
        elif (declared_method in BUFFER_METHOD_METADATA_VALUES
              and declared_method == live_geo["buffer_method"]
              and geometry_meta.get("buffer_methods")
              == live_geo["buffer_methods"]
              and int(geometry_meta.get("n_reaches") or 0)
              == live_geo["n_reaches"]):
            counts = live_geo["buffer_methods"]
            check("PASS", "buffer por trecho reconciliado no manifest: "
                  f"{counts.get('variable_width', 0)} variable_width + "
                  f"{counts.get('fixed_fallback', 0)} fixed_fallback "
                  f"({live_geo['buffer_method']})", checks, "V14")
        else:
            check("FAIL", "buffer_method do manifest não reconcilia com os "
                  f"trechos: {declared_method!r}/"
                  f"{geometry_meta.get('buffer_methods')!r} vs "
                  f"{live_geo!r}", checks, "V14")
        if float(geometry_meta.get("fallback_m") or 0) == 200.0:
            check("PASS", "fallback fixo de 200 m declarado como método, "
                  "não como faixa legal", checks, "V14")
        else:
            check("FAIL", "fallback_m ausente ou fora do contrato: "
                  f"{geometry_meta.get('fallback_m')!r}", checks, "V14")
        hand_meta = geometry_meta.get("hand") or {}
        try:
            thr = float(hand_meta.get("threshold_m"))
            res = float(hand_meta.get("resolution_m"))
        except (TypeError, ValueError):
            thr = res = None
        if (hand_meta.get("method") == "euclidean_nearest_drainage"
                and thr and thr > 0 and res and res > 0
                and hand_meta.get("source")):
            check("PASS", f"HAND declarado: {hand_meta.get('source')} "
                  f"{res:g} m, limiar {thr:g} m", checks, "V14")
        else:
            check("FAIL", f"bloco HAND ausente/fora do contrato: {hand_meta}",
                  checks, "V14")
        masks_meta = geometry_meta.get("masks") or {}
        sources = set(masks_meta.get("sources") or [])
        if {"water", "urban", "road", "infrastructure"} <= sources:
            check("PASS", "máscaras de água/urbano/estrada/infraestrutura "
                  "declaradas", checks, "V14")
        else:
            check("FAIL", f"fontes de máscara incompletas: {sorted(sources)}",
                  checks, "V14")

        cov_path = vdir / "coverage.json"
        abl_path = vdir / "ablation.json"
        if not cov_path.is_file():
            check("FAIL", "coverage.json ausente", checks, "V14")
        else:
            coverage = json.loads(cov_path.read_text())
            try:
                summary = coverage.get("summary") or {}
                assert_coverage_consistent({
                    **summary,
                    "mask_fractions": (coverage.get("masks") or {}).get(
                        "frac_by_source") or {},
                })
                check("PASS", f"coverage reconciliado: bacia "
                      f"{summary.get('basin_area_km2')} km², "
                      f"{summary.get('n_reaches_scored')}/"
                      f"{summary.get('n_reaches')} trechos pontuados",
                      checks, "V14")
            except Exception as exc:  # noqa: BLE001
                check("FAIL", f"coverage inconsistente: {exc}", checks, "V14")
            buf = coverage.get("buffer") or {}
            if (live_geo is not None
                    and buf.get("buffer_method") == live_geo["buffer_method"]
                    and buf.get("buffer_methods")
                    == live_geo["buffer_methods"]
                    and int(buf.get("n_reaches") or 0)
                    == live_geo["n_reaches"]
                    and buf.get("method") == live_geo["buffer_method"]):
                check("PASS", "coverage publica o método real do buffer por "
                      f"trecho ({len(live_geo['buffer_methods'])} método(s), "
                      f"{live_geo['n_reaches']} trechos)", checks, "V14")
            else:
                check("FAIL", "coverage.buffer não reconcilia o método por "
                      f"trecho: {buf.get('method')!r}/"
                      f"{buf.get('buffer_methods')!r} vs {live_geo!r}",
                      checks, "V14")
            if (summary.get("n_reaches_scored") == len(feats)
                    and int(summary.get("n_reaches") or 0) >= len(feats)):
                check("PASS", "coverage cobre todos os trechos publicados "
                      f"({summary.get('n_reaches_scored')}/{len(feats)}; "
                      f"{summary.get('n_reaches')} amostrados)", checks, "V14")
            else:
                check("FAIL", "coverage não cobre os trechos publicados: "
                      f"{summary.get('n_reaches')}/"
                      f"{summary.get('n_reaches_scored')} vs {len(feats)}",
                      checks, "V14")
            osmc = coverage.get("osm_completeness") or {}
            try:
                n_osmc = int(osmc.get("n_ana_segments_checked") or 0)
                f_osm = float(osmc.get("frac_with_osm_line"))
                f_w = float(osmc.get("frac_with_width"))
            except (TypeError, ValueError):
                n_osmc, f_osm, f_w = 0, None, None
            if (n_osmc > 0 and f_osm is not None and 0 <= f_osm <= 1
                    and f_w is not None and 0 <= f_w <= 1):
                check("PASS", f"completude OSM medida em {n_osmc} trechos ANA "
                      f"(linha {f_osm:.2f}, largura {f_w:.2f})", checks, "V14")
            else:
                check("FAIL", "completude OSM ausente ou fora de [0,1]: "
                      f"{osmc}", checks, "V14")
            buffer_cov = coverage.get("buffer") or {}
            legal = buffer_cov.get("legal_app") or {}
            legal_frac = legal.get("mean_frac")
            if (legal.get("n_measured", 0) > 0
                    and (legal_frac is None or 0 <= float(legal_frac) <= 1)):
                check("PASS", f"APP legal medida: {legal.get('n_measured')} "
                      f"trechos com largura, média "
                      f"{legal_frac if legal_frac is not None else 'n/d'}",
                      checks, "V14")
            else:
                check("FAIL", f"APP legal sem trechos medidos ou fora de "
                      f"[0,1]: {legal}", checks, "V14")

        if not abl_path.is_file():
            check("FAIL", "ablation.json ausente", checks, "V14")
        else:
            ablation = json.loads(abl_path.read_text())
            n_pairs = int(ablation.get("n_pairs") or 0)
            rank = ablation.get("rank") or {}
            top = int(ablation.get("top_k") or 0)
            overlap = int(ablation.get("top_k_overlap") or 0)
            try:
                rho = float(rank.get("spearman"))
                tau = float(rank.get("kendall_tau"))
            except (TypeError, ValueError):
                rho = tau = None
            if (n_pairs > 0 and rho is not None and -1 <= rho <= 1
                    and tau is not None and -1 <= tau <= 1
                    and 0 <= overlap <= top):
                check("PASS", f"ablação v4×v5: {n_pairs} pares, "
                      f"Spearman {rho:g}, tau {tau:g}, "
                      f"top-{top} overlap {overlap}", checks, "V14")
            else:
                check("FAIL", "ablação ausente/fora do contrato: "
                      f"n_pairs={n_pairs}, rank={rank}, "
                      f"top={top}, overlap={overlap}", checks, "V14")

        n_ok_geo = 0
        for f in feats:
            p = f["properties"]
            rid = p.get("id")
            gv = p.get("geometry_v5") or {}
            try:
                buf_px = int(gv.get("n_pixels_buffer") or 0)
                rest_px = int(gv.get("n_pixels_restorable") or 0)
                valid_px = int(gv.get("n_pixels_validos") or 0)
                excl_px = int(gv.get("n_pixels_excluded") or 0)
                buf_m2 = float(gv.get("buffer_area_m2") or 0)
                frac_rest = float(gv.get("frac_restorable") or 0)
                width = gv.get("width_m")
            except (TypeError, ValueError):
                check("FAIL", f"{rid}: geometry_v5 não numérico", checks, "V14")
                continue
            errors = []
            if buf_m2 <= 0:
                errors.append(f"buffer_area_m2={buf_m2}")
            if buf_px <= 0:
                errors.append(f"n_pixels_buffer={buf_px}")
            if not (0 <= rest_px <= buf_px):
                errors.append(f"restorable {rest_px} fora de [0,{buf_px}]")
            if not (0 <= valid_px <= rest_px):
                errors.append(f"validos {valid_px} > restaurável {rest_px}")
            if not (0 <= excl_px <= buf_px):
                errors.append(f"excluídos {excl_px} fora de [0,{buf_px}]")
            if buf_px and abs(frac_rest - rest_px / buf_px) > 0.01:
                errors.append(f"frac_restorable {frac_rest} != {rest_px}/{buf_px}")
            if width is not None and not (0 < float(width) < 5000):
                errors.append(f"width_m={width}")
            counts = gv.get("mask_counts") or {}
            for name, value in counts.items():
                if not (0 <= int(value) <= buf_px):
                    errors.append(f"{name}={value} fora de [0,{buf_px}]")
            hand = gv.get("hand") or {}
            if not hand.get("applied"):
                errors.append("HAND não aplicado")
            legal = gv.get("legal_app") or {}
            if legal.get("frac") is not None and not (0 <= float(legal["frac"]) <= 1):
                errors.append(f"legal_app.frac={legal.get('frac')}")
            if errors:
                check("FAIL", f"{rid}: " + "; ".join(errors), checks, "V14")
            else:
                n_ok_geo += 1
        if feats and n_ok_geo == len(feats):
            check("PASS", f"geometry_v5 coerente em {n_ok_geo}/{len(feats)} "
                  "trechos (buffer, máscaras, HAND e APP)", checks, "V14")

    # ---- V15: sinal e ablação (v5-sinal, ticket #22) ----
    if not signal_meta:
        # v4/v5-geometria não têm o bloco: V15 não se aplica.
        pass
    else:
        from collections import Counter

        from app.services.v5_signal import assert_signal_coverage_consistent

        def _is_num(value):
            return isinstance(value, (int, float)) and not isinstance(value, bool) \
                and math.isfinite(float(value))

        method = (methods.get("signal") or {}).get("method")
        if (signal_meta.get("method") == "optical_multi_index_s1_annual"
                and method == "optical_multi_index_s1_annual"):
            check("PASS", "método de sinal publicado em manifest/methods",
                  checks, "V15")
        else:
            check("FAIL", f"método de sinal ausente/divergente: "
                  f"manifest={signal_meta.get('method')!r}, "
                  f"methods={method!r}", checks, "V15")

        optical = signal_meta.get("optical") or {}
        indices = optical.get("indices") or []
        if set(indices) == {"ndvi", "ndmi", "evi", "savi"}:
            check("PASS", f"índices ópticos declarados: {indices}", checks, "V15")
        else:
            check("FAIL", f"índices ópticos incompletos: {indices}", checks, "V15")

        sar = signal_meta.get("sar") or {}
        if (sar.get("collection") == "sentinel-1-rtc"
                and set(sar.get("polarizations") or []) >= {"VV", "VH"}):
            check("PASS", "SAR declarado: Sentinel-1 RTC VV/VH", checks, "V15")
        else:
            check("FAIL", f"SAR ausente/fora do contrato: {sar}", checks, "V15")

        series = signal_meta.get("series") or {}
        if (list(series.get("years") or []) == list(range(2019, 2027))
                and list(series.get("months") or []) == [6, 7, 8]):
            check("PASS", "série declarada: 2019–2026, jun–ago", checks, "V15")
        else:
            check("FAIL", f"série fora do contrato: {series}", checks, "V15")

        gap = signal_meta.get("gap_fill") or {}
        order = gap.get("order") or []
        if ({"sentinel-2", "landsat-c2-l2", "linear_interpolation"}
                <= set(order) and int(gap.get("max_interpolated_years") or 0) >= 1):
            check("PASS", "gap-fill declarado: S2 → Landsat → interpolação "
                  f"(máx. {gap.get('max_interpolated_years')} anos)",
                  checks, "V15")
        else:
            check("FAIL", f"gap-fill ausente/fora do contrato: {gap}", checks, "V15")

        score_meta = signal_meta.get("score") or {}
        if (score_meta.get("formula") == "v4_weights_unchanged"
                and score_meta.get("ndvi_calibration")
                == "v4_compatible_uncorrected_s2_plus_landsat"):
            check("PASS", "escore v4 preservado (NDVI na calibração v4; sinal "
                  "muda observações, não pesos)", checks, "V15")
        else:
            check("FAIL", f"fórmula/calibração do escore não declarada: "
                  f"{score_meta}", checks, "V15")

        cov_path = vdir / "coverage.json"
        sig_cov = None
        if not cov_path.is_file():
            check("FAIL", "coverage.json ausente para o sinal", checks, "V15")
        else:
            coverage = json.loads(cov_path.read_text())
            sig_cov = coverage.get("signal") or {}
            try:
                assert_signal_coverage_consistent(sig_cov)
                summary_sig = sig_cov.get("summary") or {}
                if int(summary_sig.get("n_reaches") or 0) == len(feats):
                    check("PASS", f"cobertura do sinal reconciliada em "
                          f"{len(feats)} trechos", checks, "V15")
                else:
                    check("FAIL", f"cobertura do sinal: "
                          f"{summary_sig.get('n_reaches')} vs {len(feats)} "
                          "trechos", checks, "V15")
                if (int(summary_sig.get("n_windows_expected") or 0)
                        == len(feats) * len(windows)):
                    check("PASS", f"janelas esperadas = {len(feats)}×"
                          f"{len(windows)}", checks, "V15")
                else:
                    check("FAIL", f"n_windows_expected "
                          f"{summary_sig.get('n_windows_expected')} != "
                          f"{len(feats) * len(windows)}", checks, "V15")
                if (int(summary_sig.get("n_reaches_with_s1") or 0) > 0
                        and int(summary_sig.get("n_series_observations") or 0)
                        >= 3 * len(feats)):
                    check("PASS", f"S1 em {summary_sig.get('n_reaches_with_s1')} "
                          f"trechos; {summary_sig.get('n_series_observations')} "
                          "observações anuais", checks, "V15")
                else:
                    check("FAIL", "cobertura SAR/série insuficiente: "
                          f"{summary_sig.get('n_reaches_with_s1')} com S1, "
                          f"{summary_sig.get('n_series_observations')} "
                          "observações", checks, "V15")
                by_window = sig_cov.get("by_window") or {}
                if set(by_window) == set(windows):
                    check("PASS", "cobertura por janela reconcilia o manifest",
                          checks, "V15")
                else:
                    check("FAIL", f"janelas de cobertura {sorted(by_window)} "
                          f"!= manifest {sorted(windows)}", checks, "V15")
                no_valid_cov = sig_cov.get("no_valid_windows") or []
                n_no_valid_rows = sum(
                    int(row.get("n_no_valid") or 0)
                    for row in by_window.values())
                if len(no_valid_cov) == n_no_valid_rows:
                    check("PASS", f"janelas sem pixel válido declaradas "
                          f"({len(no_valid_cov)})", checks, "V15")
                else:
                    check("FAIL", f"no_valid_windows {len(no_valid_cov)} != "
                          f"{n_no_valid_rows} por janela", checks, "V15")
            except Exception as exc:  # noqa: BLE001
                check("FAIL", f"coverage do sinal inconsistente: {exc}",
                      checks, "V15")

        abl_path = vdir / "ablation.json"
        abd = None
        if not abl_path.is_file():
            check("FAIL", "ablation.json ausente para o sinal", checks, "V15")
        else:
            abd = json.loads(abl_path.read_text())
            if abd.get("method") != "paired_v5_geometria_v5_sinal":
                check("PASS", "ablação do sinal herdada da v5-sinal; V15 "
                      "valida só a coerência do sinal (a ablação de "
                      "conectividade fica no V16)", checks, "V15")
            else:
                n_pairs = int(abd.get("n_pairs") or 0)
                score = abd.get("score") or {}
                rank = abd.get("rank") or {}
                top = int(abd.get("top_k") or 0)
                overlap = int(abd.get("top_k_overlap") or 0)
                try:
                    rho = float(rank.get("spearman"))
                    tau = float(rank.get("kendall_tau"))
                except (TypeError, ValueError):
                    rho = tau = None
                n_delta = sum(int(score.get(k) or 0) for k in (
                    "n_v5_sinal_higher", "n_v5_sinal_lower", "n_equal"))
                if (n_pairs == len(feats) and n_delta == n_pairs
                        and _is_num(score.get("mean_delta"))
                        and _is_num(score.get("min_delta"))
                        and _is_num(score.get("max_delta"))
                        and float(score["min_delta"]) <= float(score["mean_delta"])
                        <= float(score["max_delta"])):
                    check("PASS", f"ablação pareada v5-geometria×v5-sinal: "
                          f"{n_pairs} pares, delta médio "
                          f"{score.get('mean_delta')}", checks, "V15")
                else:
                    check("FAIL", "ablação de escore fora do contrato: "
                          f"n_pairs={n_pairs}, delta={score}", checks, "V15")
                if (rho is not None and -1 <= rho <= 1
                        and tau is not None and -1 <= tau <= 1
                        and 0 <= overlap <= top):
                    check("PASS", f"rank da ablação: Spearman {rho:g}, tau {tau:g}, "
                          f"top-{top} overlap {overlap}", checks, "V15")
                else:
                    check("FAIL", "rank da ablação fora do contrato: "
                          f"rho={rho}, tau={tau}, top={top}, overlap={overlap}",
                          checks, "V15")
                meta_abl = signal_meta.get("ablation") or {}
                min_rho = float(meta_abl.get("rank_stable_spearman_min") or 0.8)
                min_overlap = int(meta_abl.get("top_k_overlap_min") or 10)
                if rho is not None and rho >= min_rho and overlap >= min(
                        min_overlap, top):
                    check("PASS", f"rank estável: Spearman {rho:g} ≥ {min_rho:g}, "
                          f"overlap {overlap} ≥ {min(min_overlap, top)}",
                          checks, "V15")
                else:
                    check("FAIL", f"rank instável: Spearman {rho} < {min_rho} ou "
                          f"overlap {overlap} < {min(min_overlap, top)}",
                          checks, "V15")
                conf = abd.get("confidence") or {}
                counts_g = conf.get("counts_geometria") or {}
                counts_s = conf.get("counts_sinal") or {}
                if (sum(int(v or 0) for v in counts_g.values()) == n_pairs
                        and sum(int(v or 0) for v in counts_s.values()) == n_pairs):
                    check("PASS", "confiança da ablação reconcilia os pares",
                          checks, "V15")
                else:
                    check("FAIL", f"confiança da ablação não reconcilia: "
                          f"{counts_g} / {counts_s} vs {n_pairs}", checks, "V15")
                n_low_g = int(conf.get("n_low_geometria") or 0)
                n_low_s = int(conf.get("n_low_sinal") or 0)
                if n_low_s <= n_low_g:
                    check("PASS", f"confiança menos saturada: low "
                          f"{n_low_g} → {n_low_s}", checks, "V15")
                else:
                    check("FAIL", f"confiança mais saturada: low {n_low_g} → "
                          f"{n_low_s}", checks, "V15")
                comp = abd.get("components_delta") or {}
                if {"severity", "no_regen", "connectivity", "risk",
                        "cost"} <= set(comp):
                    check("PASS", "componentes do escore presentes na ablação",
                          checks, "V15")
                else:
                    check("FAIL", f"componentes ausentes na ablação: "
                          f"{sorted(comp)}", checks, "V15")

                actual_conf = Counter(p.get("confidence") for p in
                                      (f["properties"] for f in feats))
                if (counts_s.get("low", 0) == actual_conf.get("low", 0)
                        and counts_s.get("medium", 0) == actual_conf.get("medium", 0)
                        and counts_s.get("high", 0) == actual_conf.get("high", 0)):
                    check("PASS", f"confiança publicada reconciliada: "
                          f"{dict(actual_conf)}", checks, "V15")
                else:
                    check("FAIL", f"confiança publicada {dict(actual_conf)} != "
                          f"ablação {counts_s}", checks, "V15")

        n_ok_signal = 0
        for f in feats:
            p = f["properties"]
            rid = p.get("id")
            sig = p.get("signal_v5") or {}
            errors = []
            if not sig:
                errors.append("signal_v5 ausente")
            else:
                ser = sig.get("series") or {}
                years = ser.get("years") or []
                if list(years) != list(range(2019, 2027)):
                    errors.append(f"série {years}")
                for key in ("ndvi", "ndmi", "evi", "savi", "sar_rvi",
                            "ndvi_filled", "n_optical", "n_s1", "source"):
                    values = ser.get(key)
                    if not isinstance(values, list) or len(values) != len(years):
                        errors.append(f"{key} com tamanho inválido")
                gap = sig.get("gap_fill") or {}
                if (int(gap.get("n_observed") or 0)
                        + int(gap.get("n_filled") or 0)
                        + int(gap.get("n_missing") or 0) != len(years)):
                    errors.append("gap_fill não soma os anos")
                cal = sig.get("calibration") or {}
                if (cal.get("score_ndvi")
                        != "v4_compatible_uncorrected_s2_plus_landsat"
                        or cal.get("signal_ndvi")
                        != "processing_baseline_offset_corrected"):
                    errors.append("calibração do escore/sinal ausente")
                trend = sig.get("trend") or {}
                for key in ("ndvi", "ndmi", "evi", "savi", "sar_rvi"):
                    t = trend.get(key) or {}
                    if t.get("sufficient"):
                        if not _is_num(t.get("slope")):
                            errors.append(f"trend.{key}.slope inválido")
                    elif t.get("slope") is not None:
                        errors.append(f"trend.{key} insuficiente com slope")
                brk = (sig.get("break") or {}).get("ndvi")
                if brk is not None:
                    try:
                        if (not _is_num(brk.get("delta"))
                                or abs(float(brk["delta"])
                                       - (float(brk["after"])
                                          - float(brk["before"]))) > 1e-4):
                            errors.append("break.ndvi delta incoerente")
                    except (TypeError, ValueError):
                        errors.append("break.ndvi inválido")
                wins = sig.get("windows") or {}
                if set(wins) != set(windows):
                    errors.append(f"windows {sorted(wins)}")
                for w in windows:
                    row = wins.get(w) or {}
                    if int(row.get("n_cenas") or 0) != (
                            int(row.get("n_s2") or 0)
                            + int(row.get("n_landsat") or 0)):
                        errors.append(f"{w}: n_cenas != n_s2+n_landsat")
                    n_valid = int(row.get("n_pixels_validos") or 0)
                    n_buffer = int(row.get("n_pixels_buffer") or 0)
                    if n_buffer <= 0 or not 0 <= n_valid <= n_buffer:
                        errors.append(f"{w}: pixels inválidos")
                    if not 0 <= float(row.get("valid_fraction") or 0) <= 1:
                        errors.append(f"{w}: valid_fraction")
                mask = sig.get("mask") or {}
                if (int(mask.get("n_pixels_restorable") or 0)
                        > int(mask.get("n_pixels_buffer") or 0)):
                    errors.append("máscara restaurável > buffer")
            for w in windows:
                s = p.get(f"stats_{w}") or {}
                if int(s.get("n_cenas") or 0) != (
                        int(s.get("n_s2") or 0) + int(s.get("n_landsat") or 0)):
                    errors.append(f"{w}: n_cenas != S2+Landsat")
                n_valid = int(s.get("n_pixels_validos") or 0)
                n_buffer = int(s.get("n_pixels_buffer") or 0)
                if not 0 <= n_valid <= n_buffer:
                    errors.append(f"{w}: válidos fora do buffer")
                if n_buffer and abs(float(s.get("frac_validos") or 0)
                                    - n_valid / n_buffer) > 0.01:
                    errors.append(f"{w}: frac_validos incoerente")
                for key, lo, hi in (
                        ("ndmi_mean", -1.5, 1.5),
                        ("evi_mean", -1.5, 2.0),
                        ("savi_mean", -1.5, 2.0),
                        ("ndvi_corrected_mean", -1.5, 1.5),
                        ("sar_rvi_mean", 0.0, 10.0)):
                    value = s.get(key)
                    if value is not None and (
                            not _is_num(value) or not lo <= float(value) <= hi):
                        errors.append(f"{w}.{key}={value} fora de [{lo},{hi}]")
                frac_neg = s.get("frac_ndmi_negative")
                if frac_neg is not None and not 0 <= float(frac_neg) <= 1:
                    errors.append(f"{w}.frac_ndmi_negative={frac_neg}")
            if errors:
                check("FAIL", f"{rid}: sinal — " + "; ".join(errors[:4]),
                      checks, "V15")
            else:
                n_ok_signal += 1
        if feats and n_ok_signal == len(feats):
            check("PASS", f"signal_v5 coerente em {n_ok_signal}/{len(feats)} "
                  "trechos (série, gap-fill, janelas, SAR)", checks, "V15")

    # ---- V16: conectividade de paisagem (v5-conectividade, ticket #23) ----
    if not connectivity_meta:
        # v4/v5-geometria/v5-sinal não têm o bloco: V16 não se aplica.
        pass
    else:
        from app.services.v5_connectivity import (
            assert_connectivity_coverage_consistent,
            connectivity_score,
        )

        def _is_num16(value):
            return (isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(float(value)))

        method = (methods.get("connectivity") or {}).get("method")
        if (connectivity_meta.get("method")
                == "mapbiomas_landscape_patch_graph"
                and method == connectivity_meta.get("method")):
            check("PASS", "método de conectividade publicado em "
                  "manifest/methods", checks, "V16")
        else:
            check("FAIL", f"método de conectividade ausente/divergente: "
                  f"manifest={connectivity_meta.get('method')!r}, "
                  f"methods={method!r}", checks, "V16")

        source = connectivity_meta.get("source") or {}
        try:
            col = int(source.get("collection"))
            year = int(source.get("year"))
            h, w = (int(v) for v in source.get("image_size") or [])
            dy, dx = (float(v) for v in source.get("pixel_size_m") or [])
        except (TypeError, ValueError):
            col = year = h = w = dy = dx = None
        if (col == 11 and year == 2025
                and source.get("license") == "CC BY 4.0"
                and source.get("forest_colors")
                and h and w and dy > 0 and dx > 0):
            check("PASS", f"MapBiomas declarado: Coleção {col}, {year}, "
                  f"{w}×{h} px, ~{dx:.1f}×{dy:.1f} m, CC BY 4.0",
                  checks, "V16")
        else:
            check("FAIL", "fonte MapBiomas ausente/fora do contrato: "
                  f"{source}", checks, "V16")

        radii = connectivity_meta.get("radii_m") or []
        frag = connectivity_meta.get("fragments") or {}
        graph = connectivity_meta.get("graph") or {}
        if (list(radii) == [1000, 5000]
                and float(frag.get("min_fragment_ha") or 0) > 0
                and int(frag.get("connectivity") or 0) == 8
                and float(graph.get("edge_max_gap_m") or 0) > 0):
            check("PASS", f"raios 1/5 km; fragmento >= "
                  f"{frag.get('min_fragment_ha')} ha; aresta <= "
                  f"{graph.get('edge_max_gap_m')} m", checks, "V16")
        else:
            check("FAIL", "raios/fragmento/grafo fora do contrato: "
                  f"radii={radii}, fragments={frag}, graph={graph}",
                  checks, "V16")

        norm = connectivity_meta.get("normalization") or {}
        nweights = norm.get("weights") or {}
        refs = norm.get("references") or {}
        try:
            nsum = sum(float(v) for v in nweights.values())
        except (TypeError, ValueError):
            nsum = None
        if (set(nweights) == {"forest_1km", "forest_5km", "distance", "graph"}
                and nsum is not None and abs(nsum - 1.0) < 1e-9
                and all(float(refs.get(k) or 0) > 0 for k in (
                    "forest_1km", "forest_5km", "distance_m", "graph_max"))):
            check("PASS", f"normalização declarada e soma 1 "
                  f"({norm.get('formula')})", checks, "V16")
        else:
            check("FAIL", f"normalização ausente/fora do contrato: {norm}",
                  checks, "V16")

        score_meta = connectivity_meta.get("score") or {}
        weights = score_meta.get("weights") or {}
        v4_weights = {"severity": 0.35, "no_regen": 0.25,
                      "connectivity": 0.2, "risk": 0.15, "cost": 0.05}
        if (score_meta.get("formula") == "v4_weights_connectivity_replaced"
                and weights == v4_weights
                and float(score_meta.get("connectivity_weight") or 0) == 0.2
                and score_meta.get("ci")
                == "v5_sinal_ci_shifted_by_connectivity_delta"):
            check("PASS", "pesos v4 preservados; só o componente "
                  "connectivity é substituído", checks, "V16")
        else:
            check("FAIL", f"pesos/fórmula do escore fora do contrato: "
                  f"{score_meta}", checks, "V16")

        cov_path = vdir / "coverage.json"
        conn_cov = None
        if not cov_path.is_file():
            check("FAIL", "coverage.json ausente para conectividade",
                  checks, "V16")
        else:
            coverage = json.loads(cov_path.read_text())
            conn_cov = coverage.get("connectivity") or {}
            try:
                assert_connectivity_coverage_consistent(conn_cov)
                cs = conn_cov.get("summary") or {}
                if int(cs.get("n_reaches") or 0) == len(feats):
                    check("PASS", f"cobertura de conectividade reconciliada "
                          f"em {len(feats)} trechos", checks, "V16")
                else:
                    check("FAIL", f"cobertura de conectividade: "
                          f"{cs.get('n_reaches')} vs {len(feats)} trechos",
                          checks, "V16")
                if (int(cs.get("n_reaches_with_fragment_5km") or 0)
                        + int(cs.get("n_reaches_beyond_5km") or 0)
                        == int(cs.get("n_reaches") or 0)):
                    check("PASS", "trechos com/sem fragmento em 5 km "
                          "reconciliam a cobertura", checks, "V16")
                else:
                    check("FAIL", "cobertura com/sem fragmento não reconcilia",
                          checks, "V16")
            except Exception as exc:  # noqa: BLE001
                check("FAIL", f"coverage de conectividade inconsistente: {exc}",
                      checks, "V16")

        abl_path = vdir / "ablation.json"
        conn_abd = None
        if not abl_path.is_file():
            check("FAIL", "ablation.json ausente para conectividade",
                  checks, "V16")
        else:
            conn_abd = json.loads(abl_path.read_text())
            n_pairs = int(conn_abd.get("n_pairs") or 0)
            score = conn_abd.get("score") or {}
            conn_delta = conn_abd.get("connectivity") or {}
            rank = conn_abd.get("rank") or {}
            top = int(conn_abd.get("top_k") or 0)
            overlap = int(conn_abd.get("top_k_overlap") or 0)
            try:
                rho = float(rank.get("spearman"))
                tau = float(rank.get("kendall_tau"))
                conn_rho = float(conn_delta.get("spearman"))
                conn_tau = float(conn_delta.get("kendall_tau"))
            except (TypeError, ValueError):
                rho = tau = conn_rho = conn_tau = None
            n_delta = sum(int(score.get(k) or 0) for k in (
                "n_v5_conectividade_higher", "n_v5_conectividade_lower",
                "n_equal"))
            if (conn_abd.get("method")
                    == "paired_v5_sinal_v5_connectivity"
                    and n_pairs == len(feats)
                    and n_delta == n_pairs
                    and _is_num16(score.get("mean_delta"))
                    and _is_num16(score.get("min_delta"))
                    and _is_num16(score.get("max_delta"))
                    and float(score["min_delta"]) <= float(score["mean_delta"])
                    <= float(score["max_delta"])):
                check("PASS", f"ablação v5-sinal×v5-conectividade: "
                      f"{n_pairs} pares, delta médio "
                      f"{score.get('mean_delta')}", checks, "V16")
            else:
                check("FAIL", "ablação de escore fora do contrato: "
                      f"n_pairs={n_pairs}, delta={score}", checks, "V16")
            n_conn_delta = sum(int(conn_delta.get(k) or 0) for k in (
                "n_v5_conectividade_higher", "n_v5_conectividade_lower",
                "n_equal"))
            if (n_conn_delta == n_pairs
                    and _is_num16(conn_delta.get("mean_delta"))
                    and conn_rho is not None and -1 <= conn_rho <= 1
                    and conn_tau is not None and -1 <= conn_tau <= 1):
                check("PASS", f"componente connectivity medido: delta médio "
                      f"{conn_delta.get('mean_delta')}, Spearman "
                      f"{conn_rho:g}", checks, "V16")
            else:
                check("FAIL", "delta do componente connectivity fora do "
                      f"contrato: {conn_delta}", checks, "V16")
            if (rho is not None and -1 <= rho <= 1
                    and tau is not None and -1 <= tau <= 1
                    and 0 <= overlap <= top):
                check("PASS", f"rank da ablação: Spearman {rho:g}, tau "
                      f"{tau:g}, top-{top} overlap {overlap}",
                      checks, "V16")
            else:
                check("FAIL", "rank da ablação fora do contrato: "
                      f"rho={rho}, tau={tau}, top={top}, overlap={overlap}",
                      checks, "V16")
            meta_abl = connectivity_meta.get("ablation") or {}
            min_rho = float(meta_abl.get("rank_stable_spearman_min") or 0.8)
            min_overlap = int(meta_abl.get("top_k_overlap_min") or 10)
            if (rho is not None and rho >= min_rho
                    and overlap >= min(min_overlap, top)):
                check("PASS", f"rank estável: Spearman {rho:g} ≥ "
                      f"{min_rho:g}, overlap {overlap} ≥ "
                      f"{min(min_overlap, top)}", checks, "V16")
            else:
                check("FAIL", f"rank instável: Spearman {rho} < {min_rho} "
                      f"ou overlap {overlap} < {min(min_overlap, top)}",
                      checks, "V16")
            conf = conn_abd.get("confidence") or {}
            counts_s = conf.get("counts_sinal") or {}
            counts_c = conf.get("counts_conectividade") or {}
            if (sum(int(v or 0) for v in counts_s.values()) == n_pairs
                    and sum(int(v or 0) for v in counts_c.values()) == n_pairs):
                check("PASS", "confiança da ablação reconcilia os pares",
                      checks, "V16")
            else:
                check("FAIL", f"confiança da ablação não reconcilia: "
                      f"{counts_s} / {counts_c} vs {n_pairs}", checks, "V16")
            comp = conn_abd.get("components_delta") or {}
            if {"severity", "no_regen", "connectivity", "risk",
                    "cost"} <= set(comp):
                check("PASS", "componentes do escore presentes na ablação",
                      checks, "V16")
            else:
                check("FAIL", f"componentes ausentes na ablação: "
                      f"{sorted(comp)}", checks, "V16")

        n_ok_conn = 0
        for f in feats:
            p = f["properties"]
            rid = p.get("id")
            cv = p.get("connectivity_v5") or {}
            errors = []
            if not cv:
                errors.append("connectivity_v5 ausente")
            else:
                comp = p.get("components") or {}
                try:
                    component = float(cv.get("component"))
                    published = float(comp.get("connectivity"))
                    override = float(p.get("connectivity_component"))
                except (TypeError, ValueError):
                    errors.append("componente não numérico")
                    component = published = override = None
                if component is not None:
                    if abs(component - published) > 1e-4:
                        errors.append(f"componente {component} != "
                                      f"components.connectivity {published}")
                    if abs(component - override) > 1e-4:
                        errors.append(f"componente {component} != "
                                      f"connectivity_component {override}")
                    recomputed = connectivity_score(cv)
                    if abs(float(recomputed["component"]) - component) > 1e-3:
                        errors.append("normalização não reproduz o componente")
                    if abs(float(recomputed["landscape_connectivity"])
                           - float(cv.get("landscape_connectivity"))) > 1e-3:
                        errors.append("landscape_connectivity incoerente")
                for key in ("forest_fraction_1km", "forest_fraction_5km",
                            "largest_component_share"):
                    value = cv.get(key)
                    if value is None or not _is_num16(value) \
                            or not 0 <= float(value) <= 1:
                        errors.append(f"{key}={value} fora de [0,1]")
                distance = cv.get("distance_to_fragment_m")
                if distance is not None and (
                        not _is_num16(distance) or float(distance) < 0):
                    errors.append(f"distance_to_fragment_m={distance}")
                status = cv.get("distance_status")
                expected = ("within_search_radius" if distance is not None
                            else "beyond_search_radius")
                if status != expected:
                    errors.append(f"distance_status={status!r} != {expected!r}")
                try:
                    n1 = int(cv.get("n_fragments_1km"))
                    n5 = int(cv.get("n_fragments_5km"))
                    ne = int(cv.get("n_edges_5km"))
                    nc = int(cv.get("n_components_5km"))
                except (TypeError, ValueError):
                    n1 = n5 = ne = nc = None
                    errors.append("contagens do grafo não inteiras")
                if n1 is not None:
                    if n1 < 0 or n5 < n1:
                        errors.append(f"n_fragments_1km={n1} > 5km={n5}")
                    if nc < 0 or nc > n5:
                        errors.append(f"n_components_5km={nc} fora de [0,n5]")
                    if ne < 0 or (n5 > 1 and ne > n5 * (n5 - 1) // 2):
                        errors.append(f"n_edges_5km={ne} impossível")
                    deg = cv.get("mean_degree_5km")
                    if deg is None or not _is_num16(deg) or float(deg) < 0:
                        errors.append(f"mean_degree_5km={deg}")
                src = cv.get("source") or {}
                if (int(src.get("collection") or 0) != 11
                        or int(src.get("year") or 0) != 2025):
                    errors.append("source collection/year ausente")
            for w in windows:
                s = p.get(f"stats_{w}") or {}
                if int(s.get("n_cenas") or 0) < 0:
                    errors.append(f"{w}: n_cenas negativo")
            if errors:
                check("FAIL", f"{rid}: conectividade — "
                      + "; ".join(errors[:4]), checks, "V16")
            else:
                n_ok_conn += 1
        if feats and n_ok_conn == len(feats):
            check("PASS", f"connectivity_v5 coerente em {n_ok_conn}/"
                  f"{len(feats)} trechos (componente, floresta, distância, "
                  "grafo)", checks, "V16")

        # O escore publicado precisa ser a soma dos componentes com os pesos
        # v4; o V1 já reexecuta, mas aqui a checagem fica explícita para a
        # conectividade.
        bad_score = 0
        for f in feats:
            p = f["properties"]
            comp = p.get("components") or {}
            score = p.get("score")
            if not isinstance(score, (int, float)):
                bad_score += 1
                continue
            calc = round(sum(float(v4_weights[k]) * float(comp.get(k, 0.0))
                             for k in v4_weights), 4)
            if abs(calc - float(score)) > 1e-4:
                bad_score += 1
        if bad_score == 0:
            check("PASS", "escore = soma dos componentes com pesos v4",
                  checks, "V16")
        else:
            check("FAIL", f"{bad_score} trechos com escore != soma dos "
                  "componentes", checks, "V16")

    # ---- V17: custo/acesso e portfólio (v5-portfolio, ticket #24) ----
    if not portfolio_meta:
        # v4/v5-geometria/v5-sinal/v5-conectividade não têm o bloco.
        pass
    else:
        from app.services.v5_portfolio import (
            ACCESS_HIGHWAYS,
            PORTFOLIO_METHOD,
            assert_portfolio_coverage_consistent,
            cost_from_published,
        )

        def _is_num17(value):
            return (isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and math.isfinite(float(value)))

        port_method = (methods.get("portfolio") or {}).get("method")
        if (portfolio_meta.get("method") == "osm_dem_access_cost_portfolio"
                and port_method == portfolio_meta.get("method")):
            check("PASS", "método de acesso/custo/portfólio publicado em "
                  "manifest/methods", checks, "V17")
        else:
            check("FAIL", f"método do portfólio ausente/divergente: "
                  f"manifest={portfolio_meta.get('method')!r}, "
                  f"methods={port_method!r}", checks, "V17")

        port_cost = portfolio_meta.get("cost") or {}
        try:
            port_ref = float(port_cost.get("reference_units"))
        except (TypeError, ValueError):
            port_ref = None
        if (port_cost.get("method") == "relative_effort_units"
                and port_cost.get("real_table") is False
                and port_cost.get("currency") is None
                and port_ref is not None and port_ref > 0
                and port_cost.get("formula")
                and port_cost.get("component_formula")):
            check("PASS", f"custo transparente sem tabela real: referência "
                  f"{port_ref:g} unidades de esforço, sem moeda",
                  checks, "V17")
        else:
            check("FAIL", "custo/acesso fora do contrato: "
                  f"{port_cost}", checks, "V17")

        port_sources = portfolio_meta.get("sources") or {}
        port_osm = port_sources.get("osm") or {}
        port_dem = port_sources.get("dem") or {}
        try:
            port_dem_res = float(port_dem.get("resolution_m") or 0)
        except (TypeError, ValueError):
            port_dem_res = 0.0
        if (port_osm.get("license") == "ODbL 1.0"
                and set(ACCESS_HIGHWAYS) <= set(port_osm.get("classes") or [])
                and port_dem.get("license") == "CC-BY 4.0"
                and port_dem_res > 0):
            check("PASS", f"fontes OSM ({', '.join(port_osm.get('classes'))}) "
                  f"e DEM ~{port_dem_res:g} m declaradas com licença",
                  checks, "V17")
        else:
            check("FAIL", f"fontes/licenças do acesso fora do contrato: "
                  f"{port_sources}", checks, "V17")

        port_meta = portfolio_meta.get("portfolio") or {}
        try:
            port_top = int(port_meta.get("top_n"))
            port_max = int(port_meta.get("max_items"))
            port_bonus = float(port_meta.get("adjacency_bonus"))
        except (TypeError, ValueError):
            port_top = port_max = port_bonus = None
        if (port_meta.get("method") == PORTFOLIO_METHOD
                and port_top == 20 and port_max == 20
                and port_meta.get("budget_rule")
                and port_meta.get("benefit_formula")
                and port_bonus is not None and 0 <= port_bonus <= 1):
            check("PASS", "portfólio top-20 declarado: orçamento, benefício "
                  "e bônus de adjacência", checks, "V17")
        else:
            check("FAIL", f"portfólio fora do contrato: {port_meta}",
                  checks, "V17")

        port_score = portfolio_meta.get("score") or {}
        port_weights = port_score.get("weights") or {}
        port_v4_weights = {"severity": 0.35, "no_regen": 0.25,
                           "connectivity": 0.2, "risk": 0.15, "cost": 0.05}
        if (port_score.get("formula") == "v4_weights_cost_replaced"
                and port_weights == port_v4_weights
                and float(port_score.get("cost_weight") or 0) == 0.05
                and port_score.get("ci")
                == "v5_conectividade_ci_shifted_by_cost_delta"):
            check("PASS", "pesos v4 preservados; só o componente cost é "
                  "substituído", checks, "V17")
        else:
            check("FAIL", f"pesos/fórmula do escore fora do contrato: "
                  f"{port_score}", checks, "V17")

        port_cov = None
        port_cov_path = vdir / "coverage.json"
        if not port_cov_path.is_file():
            check("FAIL", "coverage.json ausente para o portfólio",
                  checks, "V17")
        else:
            port_coverage_doc = json.loads(port_cov_path.read_text())
            port_cov = port_coverage_doc.get("portfolio") or {}
            try:
                assert_portfolio_coverage_consistent(port_cov)
                pcs = port_cov.get("summary") or {}
                if int(pcs.get("n_reaches") or 0) == len(feats):
                    check("PASS", f"cobertura do portfólio reconciliada em "
                          f"{len(feats)} trechos", checks, "V17")
                else:
                    check("FAIL", f"cobertura do portfólio: "
                          f"{pcs.get('n_reaches')} vs {len(feats)} trechos",
                          checks, "V17")
                if (int(pcs.get("n_with_access") or 0)
                        + int(pcs.get("n_without_access") or 0)
                        == int(pcs.get("n_reaches") or 0)
                        and int(pcs.get("n_with_slope") or 0)
                        + int(pcs.get("n_without_slope") or 0)
                        == int(pcs.get("n_reaches") or 0)):
                    check("PASS", "acesso e declive com/sem dado reconciliam "
                          "a cobertura", checks, "V17")
                else:
                    check("FAIL", "acesso/declive não reconciliam a cobertura",
                          checks, "V17")
            except Exception as exc:  # noqa: BLE001
                check("FAIL", f"coverage do portfólio inconsistente: {exc}",
                      checks, "V17")

        port_doc = None
        port_path = vdir / "portfolio.json"
        port_ids = set()
        port_budget = None
        if not port_path.is_file():
            check("FAIL", "portfolio.json ausente", checks, "V17")
        else:
            port_doc = json.loads(port_path.read_text())
            port_selected = port_doc.get("selected") or []
            port_ids = {str(item.get("id")) for item in port_selected}
            port_budget = (port_doc.get("budget") or {}).get("units")
            port_ind = port_doc.get("individual_top20") or {}
            port_sel = port_doc.get("portfolio") or {}
            port_gain = port_doc.get("gain") or {}
            feats_ids = {str(f["properties"].get("id")) for f in feats}
            try:
                budget_f = float(port_budget)
            except (TypeError, ValueError):
                budget_f = None
            try:
                sel_cost = float(port_sel.get("cost_units"))
                ind_cost = float(port_ind.get("cost_units"))
            except (TypeError, ValueError):
                sel_cost = ind_cost = None
            if (port_doc.get("method") == "osm_dem_access_cost_portfolio"
                    and port_doc.get("portfolio_method") == PORTFOLIO_METHOD
                    and budget_f is not None and budget_f > 0
                    and int((port_doc.get("budget") or {}).get("max_items")
                            or 0) == 20):
                check("PASS", f"portfólio publicado sob orçamento "
                      f"{budget_f:g} unidades e top-20",
                      checks, "V17")
            else:
                check("FAIL", f"orçamento/portfólio inválido: "
                      f"budget={port_budget}, max_items="
                      f"{(port_doc.get('budget') or {}).get('max_items')}",
                      checks, "V17")
            if (len(port_selected) == int(port_sel.get("n") or -1)
                    and len(port_ids) == len(port_selected)
                    and port_ids <= feats_ids
                    and len(port_selected) <= 20):
                check("PASS", f"seleção do portfólio coerente: "
                      f"{len(port_selected)} trechos únicos do artefato",
                      checks, "V17")
            else:
                check("FAIL", f"seleção do portfólio inválida: "
                      f"{len(port_selected)} itens, "
                      f"{len(port_ids)} ids únicos", checks, "V17")
            if (budget_f is not None and sel_cost is not None
                    and sel_cost <= budget_f + 1e-6
                    and ind_cost is not None
                    and abs(ind_cost - budget_f) <= 1e-5):
                check("PASS", f"custo do portfólio ({sel_cost:g}) cabe no "
                      f"orçamento do top-20 individual ({budget_f:g})",
                      checks, "V17")
            else:
                check("FAIL", f"custo do portfólio estoura ou não reconcilia: "
                      f"sel={sel_cost}, ind={ind_cost}, budget={budget_f}",
                      checks, "V17")
            try:
                value_sel = float(port_sel.get("value"))
                value_ind = float(port_ind.get("value"))
                value_gain = float(port_gain.get("value_abs"))
                restore_gain = float(port_gain.get("restore_ha_abs"))
                cost_gain = float(port_gain.get("cost_abs"))
            except (TypeError, ValueError):
                value_sel = value_ind = value_gain = None
                restore_gain = cost_gain = None
            if (value_sel is not None and value_ind is not None
                    and value_sel >= value_ind - 1e-6
                    and abs((value_sel - value_ind) - value_gain) <= 1e-5
                    and _is_num17(restore_gain) and _is_num17(cost_gain)):
                check("PASS", f"ganho do portfólio vs top-20 individual: "
                      f"valor {value_gain:+.4f} "
                      f"({port_gain.get('value_frac')})",
                      checks, "V17")
            else:
                check("FAIL", f"ganho do portfólio não reconcilia: "
                      f"sel={value_sel}, ind={value_ind}, "
                      f"gain={value_gain}", checks, "V17")
            overlap_expected = len(
                port_ids & {str(x) for x in (port_ind.get("ids") or [])})
            try:
                overlap_pub = int(port_gain.get("top20_overlap"))
            except (TypeError, ValueError):
                overlap_pub = None
            if overlap_pub is not None and overlap_pub == overlap_expected:
                check("PASS", f"overlap do top-20 reconciliado "
                      f"({overlap_expected})", checks, "V17")
            else:
                check("FAIL", f"overlap do top-20 incoerente: "
                      f"{port_gain.get('top20_overlap')} vs "
                      f"{overlap_expected}", checks, "V17")

        n_ok_port = 0
        ranks = []
        for f in feats:
            p = f["properties"]
            rid = p.get("id")
            access = p.get("access_v5") or {}
            cost = p.get("cost_v5") or {}
            pv = p.get("portfolio_v5") or {}
            pc = p.get("components") or {}
            errors = []
            if not access:
                errors.append("access_v5 ausente")
            else:
                status = access.get("status")
                distance = access.get("distance_m")
                if status not in ("ok", "beyond_search_radius"):
                    errors.append(f"access.status={status!r}")
                if status == "ok" and (
                        not _is_num17(distance) or float(distance) < 0):
                    errors.append(f"access.distance_m={distance}")
                if status == "beyond_search_radius" and distance is not None:
                    errors.append("acesso ausente com distância publicada")
                highway = access.get("highway")
                if status == "ok" and highway not in ACCESS_HIGHWAYS:
                    errors.append(f"access.highway={highway!r}")
                if (access.get("source") or {}).get("osm") is None:
                    errors.append("access.source.osm ausente")
            if not cost:
                errors.append("cost_v5 ausente")
            else:
                try:
                    calc = cost_from_published(
                        access,
                        severity=pc.get("severity"),
                        area_ha=p.get("area_ha"),
                        reference_units=port_ref,
                    )
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"custo não reconstruído: {exc}")
                    calc = None
                if calc is not None:
                    try:
                        units = float(cost.get("cost_units"))
                        component = float(cost.get("component"))
                        restore = float(cost.get("restore_ha"))
                        ref_pub = float(cost.get("reference_units"))
                    except (TypeError, ValueError):
                        errors.append("cost_units/component/restore_ha "
                                      "não numéricos")
                    else:
                        if abs(units - float(calc["cost_units"])) > 1e-3:
                            errors.append(
                                f"cost_units={units} != "
                                f"{calc['cost_units']}")
                        if abs(component - float(calc["component"])) > 1e-3:
                            errors.append(
                                f"cost.component={component} != "
                                f"{calc['component']}")
                        if abs(restore - float(calc["restore_ha"])) > 1e-4:
                            errors.append("restore_ha incoerente")
                        if abs(ref_pub - float(port_ref)) > 1e-6:
                            errors.append("reference_units divergente")
                try:
                    if abs(float(cost.get("component"))
                           - float(pc.get("cost"))) > 1e-4:
                        errors.append("component cost != components.cost")
                    if abs(float(cost.get("component"))
                           - float(p.get("cost_component"))) > 1e-4:
                        errors.append("component cost != cost_component")
                except (TypeError, ValueError):
                    errors.append("componente cost não numérico")
            if not pv:
                errors.append("portfolio_v5 ausente")
            else:
                selected = bool(pv.get("selected"))
                if selected != (str(rid) in port_ids):
                    errors.append("portfolio_v5.selected != portfolio.json")
                if bool(p.get("portfolio_selected")) != selected:
                    errors.append("portfolio_selected incoerente")
                if selected:
                    rank = pv.get("rank")
                    if not isinstance(rank, int) or rank < 1 \
                            or rank > len(port_ids):
                        errors.append(f"portfolio_v5.rank={rank!r}")
                    else:
                        ranks.append(rank)
                    if cost and _is_num17(cost.get("cost_units")) \
                            and _is_num17(pv.get("cost_units")) \
                            and abs(float(cost["cost_units"])
                                    - float(pv["cost_units"])) > 1e-6:
                        errors.append("portfolio_v5.cost_units != cost_v5")
                elif pv.get("rank") is not None:
                    errors.append("trecho fora do portfólio com rank")
                if _is_num17(pv.get("benefit_ha")):
                    distance = (p.get("connectivity_v5") or {}).get(
                        "distance_to_fragment_m")
                    if distance is None:
                        prox = 0.0
                    elif float(distance) <= 500:
                        prox = 1.0
                    else:
                        prox = max(
                            0.0, 1.0 - (float(distance) - 500.0) / 4500.0)
                    conn = float(pc.get("connectivity") or 0)
                    restore = float(cost.get("restore_ha") or 0)
                    expected = restore + conn * prox * restore
                    if abs(float(pv["benefit_ha"]) - expected) > 1e-3:
                        errors.append("benefit_ha não reproduz")
            if errors:
                check("FAIL", f"{rid}: portfólio — "
                      + "; ".join(errors[:4]), checks, "V17")
            else:
                n_ok_port += 1
        if feats and n_ok_port == len(feats):
            check("PASS", f"access_v5/cost_v5/portfolio_v5 coerentes em "
                  f"{n_ok_port}/{len(feats)} trechos", checks, "V17")
        if ranks and sorted(ranks) == list(range(1, len(ranks) + 1)):
            check("PASS", f"ranks do portfólio únicos (1..{len(ranks)})",
                  checks, "V17")
        elif ranks:
            check("FAIL", f"ranks do portfólio duplicados: {sorted(ranks)}",
                  checks, "V17")

        port_abl_path = vdir / "portfolio_ablation.json"
        if not port_abl_path.is_file():
            check("FAIL", "portfolio_ablation.json ausente",
                  checks, "V17")
        else:
            port_abd = json.loads(port_abl_path.read_text())
            n_pairs = int(port_abd.get("n_pairs") or 0)
            pscore = port_abd.get("score") or {}
            prank = port_abd.get("rank") or {}
            pcomp = port_abd.get("components_delta") or {}
            ptop = int(port_abd.get("top_k") or 0)
            poverlap = int(port_abd.get("top_k_overlap") or 0)
            try:
                prho = float(prank.get("spearman"))
                ptau = float(prank.get("kendall_tau"))
            except (TypeError, ValueError):
                prho = ptau = None
            n_delta = sum(int(pscore.get(k) or 0) for k in (
                "n_portfolio_higher", "n_portfolio_lower", "n_equal"))
            if (port_abd.get("method")
                    == "paired_v5_conectividade_v5_portfolio"
                    and n_pairs == len(feats)
                    and n_delta == n_pairs
                    and _is_num17(pscore.get("mean_delta"))
                    and float(pscore["min_delta"]) <= float(
                        pscore["mean_delta"]) <= float(pscore["max_delta"])):
                check("PASS", f"ablação v5-conectividade×v5-portfolio: "
                      f"{n_pairs} pares, delta médio "
                      f"{pscore.get('mean_delta')}", checks, "V17")
            else:
                check("FAIL", f"ablação do portfólio fora do contrato: "
                      f"n_pairs={n_pairs}, delta={pscore}", checks, "V17")
            other_components = {
                key: value for key, value in pcomp.items()
                if key != "cost" and abs(float(value)) > 1e-4
            }
            if (_is_num17(pcomp.get("cost"))
                    and not other_components
                    and {"severity", "no_regen", "connectivity", "risk",
                         "cost"} <= set(pcomp)):
                check("PASS", f"ablação troca só o componente cost "
                      f"(delta {pcomp.get('cost'):+.4f})", checks, "V17")
            else:
                check("FAIL", f"ablação mexeu em componentes além de cost: "
                      f"{pcomp}", checks, "V17")
            port_abl_meta = portfolio_meta.get("ablation") or {}
            min_rho = float(port_abl_meta.get(
                "rank_stable_spearman_min") or 0.8)
            min_overlap = int(port_abl_meta.get("top_k_overlap_min") or 10)
            if (prho is not None and prho >= min_rho
                    and poverlap >= min(min_overlap, ptop)):
                check("PASS", f"rank estável: Spearman {prho:g} ≥ "
                      f"{min_rho:g}, overlap {poverlap} ≥ "
                      f"{min(min_overlap, ptop)}", checks, "V17")
            else:
                check("FAIL", f"rank instável: Spearman {prho} < {min_rho} "
                      f"ou overlap {poverlap} < {min(min_overlap, ptop)}",
                      checks, "V17")
            pconf = port_abd.get("confidence") or {}
            counts_a = pconf.get("counts_conectividade") or {}
            counts_b = pconf.get("counts_portfolio") or {}
            if (sum(int(v or 0) for v in counts_a.values()) == n_pairs
                    and sum(int(v or 0) for v in counts_b.values()) == n_pairs):
                check("PASS", "confiança da ablação do portfólio reconcilia "
                      "os pares", checks, "V17")
            else:
                check("FAIL", f"confiança da ablação não reconcilia: "
                      f"{counts_a} / {counts_b} vs {n_pairs}", checks, "V17")

    # ---- V18: incerteza e congelamento (v5, ticket #25) ----
    if not freeze_meta:
        # v4 e as previews v5 não têm o bloco: V18 não se aplica.
        pass
    else:
        from app.services.v5_freeze import (
            FREEZE_RULES,
            METHOD as FREEZE_METHOD,
            TOP_N as FREEZE_TOP_N,
            assert_uncertainty_consistent,
            freeze_artifact_names,
            verify_freeze_hashes,
        )

        feat_props = [f["properties"] for f in feats]
        n_feats = len(feats)
        if (freeze_meta.get("frozen") is True
                and freeze_meta.get("candidate") is True
                and freeze_meta.get("latest") == "v4"
                and freeze_meta.get("version") == "v5"
                and freeze_meta.get("change_policy")):
            check("PASS", "v5 congelada como candidata; v4 continua latest",
                  checks, "V18")
        else:
            check("FAIL", "manifest não declara v5 congelada/candidata com "
                  f"v4 latest: {freeze_meta}", checks, "V18")

        if (uncertainty_meta.get("method") == FREEZE_METHOD
                and int(uncertainty_meta.get("draws") or 0) > 0
                and uncertainty_meta.get("seed") is not None
                and set(uncertainty_meta.get("scenarios") or {}) == {
                    "weights", "inputs", "geometry", "combined"}
                and (uncertainty_meta.get("combined") or {}).get(
                    "top20_robust") in ("robust", "moderate", "fragile")):
            check("PASS", f"Monte Carlo declarado: {uncertainty_meta.get('method')}"
                  f", seed {uncertainty_meta.get('seed')}, "
                  f"{uncertainty_meta.get('draws')} sorteios e quatro cenários",
                  checks, "V18")
        else:
            check("FAIL", "bloco de incerteza ausente/fora do contrato: "
                  f"{uncertainty_meta}", checks, "V18")

        freeze_doc = None
        unc_doc = None
        freeze_path = vdir / "freeze.json"
        unc_path = vdir / "uncertainty.json"
        if not freeze_path.is_file():
            check("FAIL", "freeze.json ausente", checks, "V18")
        else:
            freeze_doc = json.loads(freeze_path.read_text())
            errors = verify_freeze_hashes(vdir, freeze_doc)
            if errors:
                check("FAIL", "hashes do congelamento divergem/ausentam: "
                      + ", ".join(errors[:6]), checks, "V18")
            else:
                check("PASS", f"hashes SHA-256 de "
                      f"{len(freeze_doc.get('artifacts') or {})} artefatos "
                      "conferem", checks, "V18")
            missing = set(freeze_artifact_names()) - set(
                freeze_doc.get("artifacts") or {})
            if missing:
                check("FAIL", f"freeze sem hashes obrigatórios: {sorted(missing)}",
                      checks, "V18")
            else:
                check("PASS", "todos os artefatos do contrato estão no freeze",
                      checks, "V18")
            if (freeze_doc.get("weights") == methods.get("weights")
                    and freeze_doc.get("band_cutoffs")
                    == methods.get("band_cutoffs")
                    and freeze_doc.get("methods_version")
                    == methods.get("methods_version")
                    and freeze_doc.get("source_version")
                    == manifest.get("source_version")):
                check("PASS", "pesos, cortes, methods_version e fonte "
                      "congelados reconciliam", checks, "V18")
            else:
                check("FAIL", "pesos/cortes/versão do freeze divergem do "
                      "methods/manifest", checks, "V18")
            if set(FREEZE_RULES) <= set(freeze_doc.get("rules") or []):
                check("PASS", "regras de mudança publicadas: v6 ou nada; "
                      "a v5 não é editada", checks, "V18")
            else:
                check("FAIL", "freeze sem as regras de mudança completas",
                      checks, "V18")

        if not unc_path.is_file():
            check("FAIL", "uncertainty.json ausente", checks, "V18")
        else:
            unc_doc = json.loads(unc_path.read_text())
            try:
                assert_uncertainty_consistent(unc_doc, feat_props)
                check("PASS", "relatório de incerteza reconciliado com "
                      f"{n_feats} trechos e cenários completos", checks, "V18")
            except Exception as exc:  # noqa: BLE001
                check("FAIL", f"relatório de incerteza inconsistente: {exc}",
                      checks, "V18")

            combined = unc_doc.get("combined") or {}
            expected_top = min(FREEZE_TOP_N, n_feats)
            overlap = combined.get("top20_overlap_mean")
            tau = combined.get("kendall_tau_mean")
            if (int(combined.get("effective_top_n") or 0) == expected_top
                    and isinstance(overlap, (int, float))
                    and 0 <= float(overlap) <= 1
                    and isinstance(tau, (int, float))
                    and -1 <= float(tau) <= 1
                    and combined.get("top20_robust") in (
                        "robust", "moderate", "fragile")):
                check("PASS", f"top-20 combinado: overlap {float(overlap):.4f}, "
                      f"Kendall tau {float(tau):.4f}, "
                      f"{combined.get('n_rank_unstable')} instável(is) "
                      f"({combined.get('top20_robust')})", checks, "V18")
            else:
                check("FAIL", "resumo do top-20 combinado inválido: "
                      f"{combined}", checks, "V18")

            entries = {
                str(e.get("id")): e
                for e in combined.get("reaches") or []}
            outside = []
            per_feature = []
            for p in feat_props:
                rid = str(p.get("id"))
                unc = p.get("uncertainty_v5") or {}
                expected = entries.get(rid)
                if not unc or expected is None:
                    per_feature.append(f"{rid}: bloco ausente")
                    continue
                if (unc.get("method") != unc_doc.get("method")
                        or unc.get("draws") != unc_doc.get("draws")
                        or unc.get("seed") != unc_doc.get("seed")):
                    per_feature.append(f"{rid}.method/draws/seed")
                for key in ("score_interval", "score_p50", "score_sd",
                            "rank_interval", "rank_stability",
                            "rank_unstable", "top20_probability",
                            "baseline_rank"):
                    if unc.get(key) != expected.get(key):
                        per_feature.append(f"{rid}.{key}")
                for scenario in ("weights", "inputs", "geometry"):
                    unc_s = (unc.get("scenarios") or {}).get(scenario) or {}
                    exp_s = (expected.get("scenarios") or {}).get(
                        scenario) or {}
                    for key in ("score_interval", "rank_interval",
                                "rank_stability", "rank_unstable"):
                        if unc_s.get(key) != exp_s.get(key):
                            per_feature.append(
                                f"{rid}.scenarios.{scenario}.{key}")
                interval = unc.get("score_interval") or []
                score = p.get("score")
                if (len(interval) == 2 and isinstance(score, (int, float))
                        and not (float(interval[0]) - 1e-6 <= float(score)
                                 <= float(interval[1]) + 1e-6)):
                    outside.append(rid)
            if per_feature:
                check("FAIL", "uncertainty_v5 por trecho diverge do relatório: "
                      + ", ".join(per_feature[:6]), checks, "V18")
            else:
                check("PASS", "uncertainty_v5 por trecho reconhece intervalo, "
                      "rank e cenários em todos os trechos", checks, "V18")
            if outside:
                check("FAIL", f"intervalo p5–p95 não contém o escore publicado "
                      f"em {len(outside)} trecho(s): {outside[:4]}",
                      checks, "V18")
            else:
                check("PASS", "intervalo p5–p95 contém o escore publicado em "
                      f"{n_feats}/{n_feats} trechos", checks, "V18")

        # Invariância: a v5 final só acrescenta campos; o escore/banda/
        # componentes/portfólio da v5-portfolio não podem mudar.
        source_dir = vdir.parent / "v5-portfolio"
        if freeze_doc is not None and source_dir.is_dir():
            src_errors = verify_freeze_hashes(
                source_dir, {"artifacts": freeze_doc.get("source_artifacts")})
            src_fc = json.loads((source_dir / "reaches.geojson").read_text())
            src_by = {
                str(f["properties"].get("id")): f["properties"]
                for f in src_fc.get("features") or []}
            diffs = []
            for p in feat_props:
                rid = str(p.get("id"))
                ref = src_by.get(rid)
                if ref is None:
                    diffs.append(f"{rid}: ausente na fonte")
                    continue
                for key in ("score", "band", "components", "score_ci",
                            "confidence", "portfolio_selected", "portfolio_v5",
                            "cost_v5", "access_v5"):
                    if p.get(key) != ref.get(key):
                        diffs.append(f"{rid}.{key}")
            if src_errors:
                check("FAIL", "hashes da v5-portfolio fonte divergem do "
                      f"freeze: {src_errors[:6]}", checks, "V18")
            elif diffs:
                check("FAIL", "v5 alterou escore/banda/componentes/portfólio "
                      "da v5-portfolio: " + ", ".join(diffs[:8]),
                      checks, "V18")
            else:
                check("PASS", "escore/banda/componentes/CI/portfólio idênticos "
                      f"à v5-portfolio em {n_feats} trechos (só campos "
                      "aditivos)", checks, "V18")
            try:
                src_methods = json.loads(
                    (source_dir / "methods.json").read_text())
                if (src_methods.get("weights") == methods.get("weights")
                        and src_methods.get("band_cutoffs")
                        == methods.get("band_cutoffs")):
                    check("PASS", "pesos e cortes da v5 são os da v5-portfolio; "
                          "nenhum ajuste depois do congelamento", checks, "V18")
                else:
                    check("FAIL", "pesos/cortes foram ajustados em relação à "
                          "v5-portfolio", checks, "V18")
            except (OSError, json.JSONDecodeError):
                check("FAIL", "methods.json da v5-portfolio ilegível",
                      checks, "V18")
        elif freeze_doc is not None:
            check("WARN", "v5-portfolio fonte ausente no data-root: invariância "
                  "do escore não recomputada", checks, "V18")

        # A v4 continua publicada e byte a byte intocada.
        if args.basin == "taquari":
            v4dir = vdir.parent / "v4"
            if v4dir.is_dir():
                bad_v4 = []
                for name, expected in V4_SHA256.items():
                    path = v4dir / name
                    if not path.is_file() or hashlib.sha256(
                            path.read_bytes()).hexdigest() != expected:
                        bad_v4.append(name)
                if bad_v4:
                    check("FAIL", "v4 mudou: " + ", ".join(bad_v4),
                          checks, "V18")
                else:
                    check("PASS", f"v4 intocada ({len(V4_SHA256)} hashes "
                          "conferem)", checks, "V18")
            else:
                check("WARN", "v4 ausente no data-root: hashes não comparados",
                      checks, "V18")

        # O portal publicado deve manter v4 latest e listar v5 como
        # congelada/candidata, nunca como preview.
        real_root = (REPO_ROOT / "backend" / "data" / "basins").resolve()
        if Path(root).resolve() == real_root:
            basins_path = (REPO_ROOT / "frontend" / "public" / "data"
                           / "basins" / "basins.json")
            if basins_path.is_file():
                try:
                    doc = json.loads(basins_path.read_text())
                    entry = next(
                        (b for b in doc if b.get("basin") == args.basin), None)
                    frozen = (entry or {}).get("frozen") or []
                    previews = (entry or {}).get("previews") or []
                    if (entry and entry.get("latest") == "v4"
                            and "v5" in frozen
                            and entry.get("candidate") == "v5"
                            and "v5" not in previews):
                        check("PASS", "portal mantém v4 latest e lista v5 "
                              "como congelada/candidata", checks, "V18")
                    else:
                        check("FAIL", "basins.json não publica v5 como "
                              f"congelada/candidata: {entry}", checks, "V18")
                except (OSError, json.JSONDecodeError) as exc:
                    check("FAIL", f"basins.json ilegível: {exc}", checks, "V18")
            else:
                check("WARN", "basins.json do portal ausente: seleção da v5 "
                      "não conferida", checks, "V18")

    # ---- V5: terreno conhecido ----
    rivers = {f["properties"].get("river") for f in feats}
    if rivers == {"rio_taquari"}:
        check("PASS", "todos os trechos no rio_taquari (Lajeado/RS)", checks, "V5")
    else:
        check("WARN", f"rios mistos: {sorted(rivers)}", checks, "V5")
    orders = sorted(f["properties"].get("order", -1) for f in feats)
    if all(isinstance(o, int) and o >= 0 for o in orders):
        check("PASS" if orders == list(range(len(feats))) else "WARN",
              f"ordens {'sequenciais' if orders == list(range(len(feats))) else 'não-sequenciais (várias linhas OSM)'}: {orders}",
              checks, "V5")
    else:
        check("FAIL", f"ordens inválidas: {orders}", checks, "V5")

    # ---- V6: proveniência ----
    gaps = []
    if not any("scene" in str((f["properties"].get("stats_pre") or {})) for f in feats):
        gaps.append("IDs das cenas STAC por trecho/janela (só n_cenas registrado)")
    models = root / "models" / "SEN2SRLite_NonReference_RGBN_x4"
    cands = sorted(models.glob("*.safetensor*"), key=lambda p: p.stat().st_size, reverse=True) if models.is_dir() else []
    if cands and srs.is_file():
        h = hashlib.sha256()
        with open(cands[0], "rb") as fh:
            for ch in iter(lambda: fh.read(1 << 20), b""):
                h.update(ch)
        doc = json.loads(srs.read_text())
        if doc.get("model", {}).get("weights_sha256") == h.hexdigest():
            check("PASS", f"SHA dos pesos confere ({h.hexdigest()[:12]}…)", checks, "V6")
        else:
            check("FAIL", "SHA dos pesos diverge do sr_summary", checks, "V6")
    else:
        check("WARN", "pesos SR fora do alcance (não recomputado)", checks, "V6")
    for g in gaps:
        check("WARN", f"gap de proveniência: {g} (registrar no próximo build)", checks, "V6")

    fails = sum(1 for c in checks if c["status"] == "FAIL")
    warns = sum(1 for c in checks if c["status"] == "WARN")
    gates = ["V1", "V2", "V3", "V4", "V5", "V6", "V7", "V8", "V9", "V10",
             "V11", "V12"]
    if v13_applied:
        gates.append("V13")
    if geometry_meta:
        gates.append("V14")
    if signal_meta:
        gates.append("V15")
    if connectivity_meta:
        gates.append("V16")
    if portfolio_meta:
        gates.append("V17")
    if freeze_meta:
        gates.append("V18")

    def _subset_summary(subset):
        f = sum(1 for c in subset if c["status"] == "FAIL")
        w = sum(1 for c in subset if c["status"] == "WARN")
        return {
            "n_checks": len(subset), "n_fail": f, "n_warn": w,
            "verdict": "FAIL" if f else ("PASS_WITH_WARNS" if w else "PASS"),
        }

    # V7 é a segunda opinião inter-sensores (CBERS), não a consistência do
    # artefato. Publicar os dois vereditos separados evita ler o FAIL absoluto
    # do crosscheck como falha da metodologia ou esconder o V7 atrás de um
    # PASS global.
    consistency_gates = [g for g in gates if g != "V7"]
    report = {
        "basin": args.basin, "version": args.version,
        "validated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "gates": gates,
        "gate_map": {g: GATE_MAP[g] for g in gates if g in GATE_MAP},
        "n_checks": len(checks), "n_fail": fails, "n_warn": warns,
        "verdict": "FAIL" if fails else ("PASS_WITH_WARNS" if warns else "PASS"),
        "verdicts": {
            "consistency": {
                "gates": consistency_gates,
                **_subset_summary(
                    [c for c in checks if c["gate"] != "V7"]),
            },
            "crosscheck_v7": {
                "gates": ["V7"],
                **_subset_summary(
                    [c for c in checks if c["gate"] == "V7"]),
            },
            "overall": {
                "gates": gates, **_subset_summary(checks),
            },
        },
        "checks": checks,
        "limits": ("sem verdade de campo: veredito máximo = consistente + "
                   "fisicamente plausível + SR fiel; escore é prospecção, não diagnóstico."),
    }
    if sensitivity is not None:
        report["sensitivity"] = sensitivity
    Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(f"{report['verdict']}: {len(checks)} checagens, {fails} FAIL, {warns} WARN → {args.out}")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
