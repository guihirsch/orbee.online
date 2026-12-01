#!/usr/bin/env python3
"""Relatório v5-geometria × v5-sinal (ticket #22).

Lê os artefatos publicados da v5-sinal, a v5-geometria e a v4 congelada,
copia as evidências para ``v2_validation/evidencias/`` e escreve o Markdown.
Sem rede; não recalcula score nem altera artefato.

Uso:
    python v2_validation/relatorio_v4_v5_sinal.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V5 = REPO / "backend" / "data" / "basins" / "taquari" / "v5-sinal"
GEO = REPO / "backend" / "data" / "basins" / "taquari" / "v5-geometria"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
EVID = REPO / "v2_validation" / "evidencias"
OUT = REPO / "v2_validation" / "relatorio_v4_v5_sinal.md"


def load(path: Path, name: str):
    return json.loads((path / name).read_text())


def pct(value, digits=1):
    if value is None:
        return "n/d"
    return f"{100 * float(value):.{digits}f}%"


def num(value, digits=2):
    if value is None:
        return "n/d"
    return f"{float(value):,.{digits}f}".replace(",", " ")


def main() -> int:
    if not V5.is_dir():
        raise SystemExit(f"v5-sinal ausente: {V5}")
    coverage = load(V5, "coverage.json")
    ablation = load(V5, "ablation.json")
    validation = load(V5, "validation.json")
    summary = load(V5, "summary.json")
    methods = load(V5, "methods.json")
    manifest = load(V5, "manifest.json")
    geo_coverage = load(GEO, "coverage.json") if (GEO / "coverage.json").is_file() else {}
    geo_summary = load(GEO, "summary.json") if (GEO / "summary.json").is_file() else {}
    v4_summary = load(V4, "summary.json") if (V4 / "summary.json").is_file() else {}
    v4_validation = load(V4, "validation.json") if (V4 / "validation.json").is_file() else {}

    EVID.mkdir(parents=True, exist_ok=True)
    for src, dst in (
        (V5 / "coverage.json", EVID / "taquari_v5_sinal_cobertura.json"),
        (V5 / "ablation.json", EVID / "taquari_v5_sinal_ablacao.json"),
        (V5 / "validation.json", EVID / "taquari_v5_sinal_validacao.json"),
        (V5 / "summary.json", EVID / "taquari_v5_sinal_summary.json"),
    ):
        shutil.copyfile(src, dst)

    sig = coverage.get("signal") or {}
    s = sig.get("summary") or {}
    ser = sig.get("series") or {}
    sar = sig.get("sar") or {}
    by_window = sig.get("by_window") or {}
    ab = ablation
    ab_score = ab.get("score") or {}
    ab_rank = ab.get("rank") or {}
    ab_conf = ab.get("confidence") or {}
    v15 = [c for c in validation.get("checks", []) if c.get("gate") == "V15"]
    v15_fail = [c for c in v15 if c["status"] == "FAIL"]
    v14 = [c for c in validation.get("checks", []) if c.get("gate") == "V14"]
    v14_fail = [c for c in v14 if c["status"] == "FAIL"]
    consistency = validation.get("verdicts", {}).get("consistency", {})
    v4_consistency = v4_validation.get("verdicts", {}).get("consistency", {})
    windows = manifest.get("windows") or methods.get("windows") or {}
    window_line = "; ".join(
        f"{w} {v[0]}..{v[1]}" for w, v in windows.items()
    )
    conf = summary.get("confidence_counts") or {}
    bands = summary.get("bands") or {}
    low_geo = ab_conf.get("n_low_geometria")
    low_sig = ab_conf.get("n_low_sinal")

    lines = [
        "# Relatório v5-geometria × v5-sinal — S1, NDMI, série e gap-fill",
        "",
        f"**Ticket:** #22 (Fase 3) · **Spec:** #15 · **Base:** "
        f"`feat/metodologia-v5` · **Gerado de:** "
        f"`backend/data/basins/taquari/v5-sinal/`.",
        "",
        "A v5-sinal é uma versão **preview**: a v4 continua `latest` e a",
        "v5-geometria continua publicada e intocada. O escore mantém os pesos",
        "e componentes da v4; o sinal muda as **observações** (mais cenas S2,",
        "Sentinel-1, Landsat e série longa), não a fórmula do índice.",
        "",
        "## Resumo",
        "",
        f"- **{summary.get('n_reaches')}** trechos pontuados; escore médio "
        f"**{num(summary.get('score_mean'), 4)}**; bandas {bands}; "
        f"confiança {conf}.",
        f"- Sinal: **{s.get('n_windows_observed')}/{s.get('n_windows_expected')}** "
        f"janelas observadas; cobertura válida média "
        f"**{pct(s.get('frac_valid_mean'))}**; preenchimento Landsat médio "
        f"**{pct(s.get('frac_landsat_fill_mean'))}**.",
        f"- Série 2019–2026: **{s.get('n_series_observations')}** observações "
        f"ópticas, **{s.get('n_series_filled')}** anos interpolados "
        f"({pct(s.get('frac_series_filled'))} da matriz trecho×ano) e "
        f"**{s.get('n_series_missing')}** ausências não preenchidas.",
        f"- Sentinel-1 RTC: **{s.get('n_reaches_with_s1')}** trechos com VV/VH "
        f"({pct(s.get('frac_reaches_with_s1'))}); "
        f"**{sar.get('n_s1_scenes')}** cenas nas janelas e "
        f"**{ser.get('n_s1_scenes')}** na série anual.",
        f"- Tendência suficiente em **{s.get('n_trend_sufficient')}** trechos; "
        f"quebra de degrau detectada em **{s.get('n_break_detected')}**.",
        (f"- Correção do offset de baseline 04.00 na janela regen: NDVI "
         f"corrigido − ponte v4 = "
         f"**{num(s.get('corrected_ndvi_delta_mean'), 4)}**."
         if s.get("corrected_ndvi_delta_mean") is not None else ""),
        f"- Ablação v5-geometria × v5-sinal: **{ab.get('n_pairs')}** pares; "
        f"delta médio **{num(ab_score.get('mean_delta'), 4)}**; Spearman "
        f"**{num(ab_rank.get('spearman'), 3)}**, tau-b "
        f"**{num(ab_rank.get('kendall_tau'), 3)}**, top-"
        f"{ab.get('top_k')} overlap **{ab.get('top_k_overlap')}**.",
        f"- Confiança menos saturada: low **{low_geo} → {low_sig}** "
        f"({ab_conf.get('n_low_reduced')} trechos saíram de low).",
        f"- Gate V15: **{'PASS' if not v15_fail else 'FAIL'}** "
        f"({len(v15)} checagens); V14: "
        f"**{'PASS' if not v14_fail else 'FAIL'}**. Consistência V1–V15: "
        f"**{consistency.get('n_fail', 0)}** FAIL / "
        f"**{consistency.get('n_warn', 0)}** WARN (V7 é o crosscheck CBERS e "
        "fica declarado à parte).",
        "",
        "## Dados e recorte",
        "",
        "| Dataset | Versão/fonte | Licença | Papel |",
        "|---|---|---|---|",
        "| Sentinel-2 L2A | Planetary Computer STAC, "
        "`sentinel-2-l2a`, bandas B02/B04/B08/B11 + SCL | ESA/Copernicus "
        "(dados abertos) | NDVI, NDMI, EVI, SAVI; top-5 cenas, nuvens <20% |",
        "| Sentinel-1 RTC | Planetary Computer STAC, `sentinel-1-rtc`, "
        "VV/VH em potência linear | ESA/Copernicus (dados abertos) | SAR "
        "estrutural: RVI, razão VH/VV e dB; top-3 cenas |",
        "| Landsat C2 L2 | Planetary Computer STAC, `landsat-c2-l2`, "
        "bandas blue/red/nir08/swir16 + `qa_pixel` | USGS/NASA (domínio "
        "público) | gap-fill óptico; 30 m reamostrado para 10 m |",
        "| ANA/BHO, OSM, Copernicus GLO-30 | herdados da v5-geometria | "
        "dados abertos ANA / ODbL 1.0 © OSM / © DLR-Airbus | unidade "
        "restaurável, máscaras e HAND |",
        "| MapBiomas | não usado nesta build | CC BY 4.0 | declarado como "
        "opcional na v5-geometria |",
        "",
        f"Recorte: piloto de **{summary.get('n_reaches')}** trechos do baixo "
        "Taquari + afluentes da v5-geometria. A bacia inteira não é "
        "extrapolada; a fração de cobertura é a do piloto declarado no "
        "`coverage.json`. Janelas: " + window_line + ".",
        "",
        "## Método",
        "",
        "### Índices ópticos (interpretáveis)",
        "",
        "- **NDVI** = `(NIR-RED)/(NIR+RED)`; **NDMI** = "
        "`(NIR-SWIR1)/(NIR+SWIR1)`; **EVI** = "
        "`2.5*(NIR-RED)/(NIR+6*RED-7.5*BLUE+1)`; **SAVI** = "
        "`((NIR-RED)/(NIR+RED+0.5))*1.5`.",
        "- Reflectância S2 em 0..1 (DN/10000), SCL válido 4/5 por cena. "
        "Baseline de processamento ≥ 04.00 (2022+) tem +1000 DN de offset "
        "descontado antes de /10000 nas camadas de sinal e na série; o STAC "
        "do Planetary Computer não aplica esse offset nos assets S2. Sem a "
        "correção, a série 2019–2021 (sem offset) quebra artificialmente "
        "contra 2022+ (com offset). O **escore** usa a ponte v4: NDVI sem o "
        "offset + gap-fill Landsat, para preservar fórmula/limiares v4. "
        "Landsat C2 L2 já vem em reflectância de superfície (escala/offset "
        "do STAC), com `qa_pixel` mascarando nuvem/sombra/neve/preenchimento.",
        "- Cada pixel usa todas as bandas de uma mesma fonte; não se mistura "
        "banda S2 com banda Landsat no mesmo índice.",
        "",
        "### Sentinel-1 RTC",
        "",
        "- VV/VH em potência linear; **RVI** = `4*VH/(VV+VH)` e razão "
        "`VH/VV`; dB = `10*log10`. VV ≤ 0, VH < 0 e NaN não entram.",
        "- RTC é corrigido por terreno, mas o STAC não publica ângulo de "
        "incidência; a normalização por ângulo do prefactor **não** é "
        "aplicada nesta build. C-band satura em dossel muito denso: SAR é "
        "complemento ao óptico, não substituto.",
        "",
        "### Série longa e gap-fill",
        "",
        "- Série anual **2019–2026**, estação seca jun–ago (mesma estação da "
        "baseline); uma composição por ano.",
        "- Ordem do preenchimento: **S2 → Landsat C2 L2 → interpolação "
        "linear** só em lacuna interna de até 2 anos. Interpolação **não** "
        "conta como cena nem como observação; fica marcada em `source`.",
        "- Tendência: Theil–Sen (slope) + OLS (intercepto/r²); quebra de "
        "degrau descritiva por mediana, sem p-valor. Séries curtas ou "
        "constantes devolvem `sufficient=false`/`null`, sem reta inventada.",
        "",
        "### Escore e confiança",
        "",
        "- Pesos e componentes **v4 preservados** "
        "(`severity 0,35 / no_regen 0,25 / connectivity 0,20 / risk 0,15 / "
        "cost 0,05`). A v5-sinal não cria pesos novos; NDMI/EVI/SAVI/SAR "
        "entram como camadas e diagnóstico.",
        "- **Duas calibrações declaradas**: o escore usa NDVI na escala v4 "
        "(S2 sem offset de baseline 04.00 + gap-fill Landsat em reflectância "
        "nativa, só onde falta S2); a série e as camadas de sinal usam "
        "reflectância corrigida. `signal_v5.calibration` declara a distinção; "
        "recalibrar o índice fica para a Fase 4.",
        "- `n_cenas` passa a contar **cenas ópticas S2 + Landsat** com ao "
        "menos um pixel válido na máscara restaurável. A regra low/médium/high "
        "é a mesma da v4; a contagem mais completa reduz a saturação de low.",
        "- `score_ci` continua sendo o bootstrap semeado dos pixels NDVI "
        "válidos (1000 reamostragens), agora incluindo os pixels preenchidos "
        "por Landsat.",
        "",
        "## Cobertura",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Trechos | {summary.get('n_reaches')} |",
        f"| Janelas observadas | {s.get('n_windows_observed')}/"
        f"{s.get('n_windows_expected')} ({pct(s.get('frac_windows_observed'))}) |",
        f"| Cobertura válida média | {pct(s.get('frac_valid_mean'))} |",
        f"| Preenchimento Landsat médio | {pct(s.get('frac_landsat_fill_mean'))} |",
        f"| Observações anuais | {s.get('n_series_observations')} |",
        f"| Anos interpolados | {s.get('n_series_filled')} "
        f"({pct(s.get('frac_series_filled'))}) |",
        f"| Ausências não preenchidas | {s.get('n_series_missing')} |",
        f"| Trechos com S1 | {s.get('n_reaches_with_s1')} "
        f"({pct(s.get('frac_reaches_with_s1'))}) |",
        f"| Tendência suficiente | {s.get('n_trend_sufficient')} |",
        f"| Quebra detectada | {s.get('n_break_detected')} |",
        "",
        "Por janela:",
        "",
        "| Janela | n | S2 | Landsat | S1 | válida média | fill Landsat |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for w, row in by_window.items():
        lines.append(
            f"| {w} | {row.get('n_reaches')} | {row.get('n_s2')} | "
            f"{row.get('n_landsat')} | {row.get('n_s1')} | "
            f"{pct(row.get('frac_valid_mean'))} | "
            f"{pct(row.get('frac_landsat_fill_mean'))} |")
    lines += [
        "",
        "## Ablação v5-geometria × v5-sinal",
        "",
        "Mesmos trechos e mesmas janelas de escore. O escore usa a ponte v4",
        "(NDVI sem offset de baseline + gap-fill Landsat); a diferença é a",
        "observação de sinal: mais cenas S2, Landsat e a série longa. O delta",
        "mede sensibilidade, não ganho de acurácia. A correção radiométrica",
        "do offset 04.00 fica nas camadas de sinal e na série, não no escore.",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Pares | {ab.get('n_pairs')} |",
        f"| Escore médio v5-geometria | {num(ab_score.get('mean_v5_geometria'), 4)} |",
        f"| Escore médio v5-sinal | {num(ab_score.get('mean_v5_sinal'), 4)} |",
        f"| Delta médio | {num(ab_score.get('mean_delta'), 4)} |",
        f"| Delta mediano | {num(ab_score.get('median_delta'), 4)} |",
        f"| v5-sinal maior / menor / igual | "
        f"{ab_score.get('n_v5_sinal_higher')} / "
        f"{ab_score.get('n_v5_sinal_lower')} / {ab_score.get('n_equal')} |",
        f"| Spearman | {num(ab_rank.get('spearman'), 3)} |",
        f"| Kendall tau-b | {num(ab_rank.get('kendall_tau'), 3)} |",
        f"| Top-{ab.get('top_k')} overlap | {ab.get('top_k_overlap')} |",
        f"| Low v5-geometria → v5-sinal | {low_geo} → {low_sig} |",
        "",
        "Migração de confiança:",
        "",
        "| Transição | n |",
        "|---|---:|",
    ]
    for key, value in (ab_conf.get("migration") or {}).items():
        lines.append(f"| {key} | {value} |")
    lines += [
        "",
        "Componentes (delta médio): " + ", ".join(
            f"`{k}` {v:+.4f}" for k, v in (ab.get("components_delta") or {}).items()
        ) + ".",
        "",
        "## Gate V15",
        "",
        "O V15 valida o bloco `signal` (índices, S1 VV/VH, série 2019–2026,",
        "gap-fill), o `coverage.json` do sinal, a ablação (escore, rank",
        "estável e confiança menos saturada) e `signal_v5` por trecho.",
        "",
        "| Status | Checagem |",
        "|---|---|",
    ]
    for c in v15:
        lines.append(f"| {c['status']} | {c['detail']} |")
    lines += [
        "",
        "## v4 e v5-geometria intocadas",
        "",
        f"A v4 continua com **{v4_summary.get('n_reaches')}** trechos, bandas "
        f"`{v4_summary.get('bands')}` e confiança "
        f"`{v4_summary.get('confidence_counts')}`; consistência V1–V12 "
        f"**{v4_consistency.get('n_fail', 0)}** FAIL / "
        f"**{v4_consistency.get('n_warn', 0)}** WARN. A v5-geometria continua "
        f"com **{geo_summary.get('n_reaches')}** trechos e "
        f"`preview: true`; nenhum artefato dela foi reescrito. O",
        "`basins.json` mantém `latest: v4` e lista as duas previews.",
        "",
        "## Limitações",
        "",
    ]
    limitations = coverage.get("limitations") or []
    if limitations:
        lines += [f"- {item}" for item in limitations]
    else:
        lines += ["- sem limitações publicadas (verificar coverage.json)"]
    lines += [
        "",
        "## Reprodutibilidade",
        "",
        "```bash",
        "# insumos pesados do #20 em cache (~/.cache/orbee-jobs/geometry e",
        "# /tmp/orbee-jobs/geometry); depois:",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_signal.py \\",
        "  --basin taquari --workers 4 \\",
        "  --out backend/data/basins/taquari/v5-sinal",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \\",
        "  --basin taquari --version v5-sinal \\",
        "  --out backend/data/basins/taquari/v5-sinal/validation.json",
        "/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_sinal.py",
        "```",
        "",
        "Contrato sintético (sem rede/geo):",
        "",
        "```bash",
        "python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \\",
        "  --out /tmp/v5sinal/taquari/v5-sinal",
        "python backend/jobs/validate_basin.py --basin taquari \\",
        "  --version v5-sinal --data-root /tmp/v5sinal \\",
        "  --out /tmp/v5sinal/taquari/v5-sinal/validation.json",
        "```",
        "",
        "## Arquivos",
        "",
        "- `backend/app/services/v5_signal.py` — índices, gap-fill, série,",
        "  tendência/quebra, ablação e cobertura do sinal.",
        "- `backend/jobs/build_v5_signal.py` — build real/sintético.",
        "- `backend/jobs/validate_basin.py` — gate V15.",
        "- `backend/tests/test_v5_signal.py` e",
        "  `backend/tests/test_build_v5_signal_contract.py`.",
        "- `docs/v5/06-sinal-v5.md` — método e limitações.",
        "- `frontend/public/data/basins/taquari/v5-sinal/` — preview.",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"OK: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
