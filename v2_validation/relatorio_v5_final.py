#!/usr/bin/env python3
"""Relatório da v5 final congelada (ticket #25).

Lê os artefatos publicados da v5 e a v4 congelada, copia as evidências para
``v2_validation/evidencias/`` e escreve o relatório de incerteza/congelamento
e a nota de congelamento em ``docs/v5/09-congelamento-v5.md``. Sem rede; não
recalcula score nem altera artefato.

Uso:
    /tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v5_final.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V5 = REPO / "backend" / "data" / "basins" / "taquari" / "v5"
PORT = REPO / "backend" / "data" / "basins" / "taquari" / "v5-portfolio"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
EVID = REPO / "v2_validation" / "evidencias"
OUT = REPO / "v2_validation" / "relatorio_v5_final.md"
DOC = REPO / "docs" / "v5" / "09-congelamento-v5.md"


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


def yes(value):
    return "sim" if value else "não"


def main() -> int:
    if not V5.is_dir():
        raise SystemExit(f"v5 ausente: {V5}")
    summary = load(V5, "summary.json")
    manifest = load(V5, "manifest.json")
    methods = load(V5, "methods.json")
    uncertainty = load(V5, "uncertainty.json")
    freeze = load(V5, "freeze.json")
    validation = load(V5, "validation.json")
    portfolio = load(V5, "portfolio.json")
    v4_summary = load(V4, "summary.json") if V4.is_dir() else {}
    v4_validation = load(V4, "validation.json") if V4.is_dir() else {}

    EVID.mkdir(parents=True, exist_ok=True)
    for src, dst in (
        (V5 / "summary.json", EVID / "taquari_v5_final_summary.json"),
        (V5 / "uncertainty.json", EVID / "taquari_v5_final_incerteza.json"),
        (V5 / "freeze.json", EVID / "taquari_v5_final_freeze.json"),
        (V5 / "validation.json", EVID / "taquari_v5_final_validacao.json"),
        (V5 / "portfolio.json", EVID / "taquari_v5_final_portfolio.json"),
    ):
        shutil.copyfile(src, dst)

    checks = validation.get("checks") or []
    v18 = [c for c in checks if c.get("gate") == "V18"]
    v18_fail = [c for c in v18 if c["status"] == "FAIL"]
    warns = [c for c in checks if c["status"] == "WARN"]
    consistency = (validation.get("verdicts") or {}).get("consistency") or {}
    v7 = (validation.get("verdicts") or {}).get("crosscheck_v7") or {}
    combined = uncertainty.get("combined") or {}
    scenarios = uncertainty.get("scenarios") or {}
    weights = methods.get("weights") or {}
    cutoffs = methods.get("band_cutoffs") or {}
    bands = summary.get("bands") or {}
    conf = summary.get("confidence_counts") or {}
    po = portfolio.get("portfolio") or {}
    ind = portfolio.get("individual_top20") or {}
    gain = portfolio.get("gain") or {}

    lines = [
        "# Relatório v5 final — incerteza, robustez e congelamento",
        "",
        "**Ticket:** #25 (Fase 4) · **Spec:** #15 · **Base:** "
        "`feat/metodologia-v5` · **Fonte:** v5-portfolio · **Gerado de:** "
        "`backend/data/basins/taquari/v5/`.",
        "",
        "A v5 final congela a v5-portfolio. O escore pontual, as bandas, os",
        "componentes, o custo e o portfólio **não** foram recalculados: a v5",
        "acrescenta incerteza (Monte Carlo de pesos, insumos e geometria),",
        "rank stability, intervalos por trecho e o bloco de congelamento com",
        "hashes. A v4 continua `latest`; a v5 é uma candidata congelada.",
        "",
        "## Resumo",
        "",
        f"- **{summary.get('n_reaches')}** trechos; escore médio "
        f"**{num(summary.get('score_mean'), 4)}**; bandas {bands}; confiança "
        f"{conf}.",
        f"- Monte Carlo: **{uncertainty.get('draws')}** sorteios, seed "
        f"**{uncertainty.get('seed')}**, quatro eixos (pesos, insumos, "
        "geometria e combinado).",
        f"- Top-20 combinado: overlap médio **"
        f"{pct(combined.get('top20_overlap_mean'))}**, Kendall tau médio "
        f"**{num(combined.get('kendall_tau_mean'), 4)}**, leitura **"
        f"{combined.get('top20_robust')}**; **"
        f"{combined.get('n_rank_unstable')}** trecho(s) do top-20 "
        "sinalizado(s) como instável(is).",
        f"- Cenários: pesos {pct(scenarios.get('weights', {}).get('top20_overlap_mean'))}"
        f"/{num(scenarios.get('weights', {}).get('kendall_tau_mean'), 3)}; "
        f"insumos {pct(scenarios.get('inputs', {}).get('top20_overlap_mean'))}"
        f"/{num(scenarios.get('inputs', {}).get('kendall_tau_mean'), 3)}; "
        f"geometria {pct(scenarios.get('geometry', {}).get('top20_overlap_mean'))}"
        f"/{num(scenarios.get('geometry', {}).get('kendall_tau_mean'), 3)}.",
        f"- Validação V1–V18 (V13 convergência + V14–V18): "
        f"**{validation.get('verdict')}** "
        f"({validation.get('n_checks')} checagens, "
        f"{validation.get('n_fail')} FAIL, {validation.get('n_warn')} WARN); "
        f"V18 com **{len(v18_fail)} FAIL**; V7 declarado à parte "
        f"({v7.get('verdict')}, {v7.get('n_fail')} FAIL).",
        f"- Congelamento: **{len(freeze.get('artifacts') or {})}** artefatos "
        f"com SHA-256 em `freeze.json`; `latest` = "
        f"**{manifest.get('latest')}**; `frozen` = "
        f"**{yes(manifest.get('frozen'))}**; `candidate` = "
        f"**{yes(manifest.get('candidate'))}**.",
        "",
        "## O que está congelado",
        "",
        f"- Versão `{manifest.get('version')}`; método "
        f"`{manifest.get('methods_version')}`; fonte "
        f"`{manifest.get('source_version')}`.",
        f"- Pesos: `severity {weights.get('severity')} / no_regen "
        f"{weights.get('no_regen')} / connectivity {weights.get('connectivity')}"
        f" / risk {weights.get('risk')} / cost {weights.get('cost')}`.",
        f"- Cortes relativos: `Urgente ≥ {cutoffs.get('Urgente')} · Alta ≥ "
        f"{cutoffs.get('Alta')} · Média ≥ {cutoffs.get('Média')} · Baixa ≥ "
        f"{cutoffs.get('Baixa')}`.",
        f"- Congelada em `{freeze.get('frozen_at')}`; commit de referência "
        f"`{freeze.get('git_commit')}`.",
        f"- Política: {freeze.get('change_policy')}",
        "",
        "## Método de incerteza",
        "",
        "### Pesos",
        "",
        "1000 sorteios Dirichlet com concentração 50 em torno dos pesos",
        "aprovados, mesma seed do build. O cenário `weights` reproduz o",
        "relatório de sensibilidade que já alimenta o V12; ele mede a",
        "dependência do ranking em relação à escolha de pesos, não acurácia.",
        "",
        "### Insumos (confiança/sinal)",
        "",
        "Um deslocamento normal semeado por trecho é aplicado aos componentes",
        "`severity`, `no_regen`, `connectivity` e `risk`. O sigma é derivado",
        "do intervalo bootstrap de 90% já publicado em `score_ci`:",
        "",
        "```",
        "sigma = (score_ci_p95 − score_ci_p5) / 2 / 1,645",
        "piso 0,0015 · teto 0,15 · clip z em ±2",
        "```",
        "",
        "O deslocamento é comum aos quatro componentes, então o escore médio",
        "não é enviesado; a incerteza de pixel/modelo continua sendo o",
        "bootstrap publicado. O Monte Carlo não repara viés de alerta nem",
        "erro de modelo.",
        "",
        "### Geometria (buffer/HAND)",
        "",
        "Cenários declarados, sem novo processamento de raster:",
        "",
        "| Cenário | Regra |",
        "|---|---|",
        "| `geometry_base` | geometria publicada (buffer variável/HAND 5 m) |",
        f"| `buffer_200` | buffer fixo de {uncertainty.get('geometry', {}).get('buffer_fallback_m', 200)} m nos trechos com largura medida; fallback já publicado nos demais (método, não faixa legal) |",
        f"| `hand_2m` | razão da sensibilidade HAND 2 m / 5 m = {num((uncertainty.get('geometry', {}).get('hand_sensitivity') or {}).get('2m'), 6)} / {num((uncertainty.get('geometry', {}).get('hand_sensitivity') or {}).get('5m'), 6)} |",
        f"| `hand_10m` | razão da sensibilidade HAND 10 m / 5 m = {num((uncertainty.get('geometry', {}).get('hand_sensitivity') or {}).get('10m'), 6)} / {num((uncertainty.get('geometry', {}).get('hand_sensitivity') or {}).get('5m'), 6)} |",
        "",
        "A área restaurável muda pelo fator do cenário; a severidade acompanha",
        "com elasticidade 0,5 e o componente `cost` é recalculado com a",
        "referência congelada. O buffer 200 m usa `200 / buffer_m` quando a",
        "largura foi medida. É uma análise de sensibilidade declarada, não",
        "uma re-extração de máscara.",
        "",
        "### Combinado",
        "",
        "Cada sorteio combina um peso Dirichlet, um deslocamento de insumo por",
        "trecho e um cenário de geometria. O intervalo publicado é p5–p95 por",
        "trecho; `rank_stability` é a fração dos sorteios em que o trecho",
        "permanece no top-20. Abaixo do limiar de 90%, um trecho do top-20 é",
        "marcado como instável. O top-20 é uma medida de robustez do ranking,",
        "não de acurácia.",
        "",
        "## Resultados",
        "",
        "### Cenários",
        "",
        "| Eixo | Top-20 mantido | Kendall tau | Instáveis | Leitura |",
        "|---|---:|---:|---:|---|",
    ]
    for name, label in (
            ("weights", "Pesos"),
            ("inputs", "Insumos"),
            ("geometry", "Geometria"),
            ("combined", "Combinado")):
        s = scenarios.get(name) or {}
        lines.append(
            f"| {label} | {pct(s.get('top20_overlap_mean'))} | "
            f"{num(s.get('kendall_tau_mean'), 4)} | "
            f"{s.get('n_rank_unstable')} | {s.get('top20_robust')} |")
    lines += [
        "",
        "Leitura: o ranking completo (Kendall) e o top-20 permanecem",
        "estáveis sob cada eixo isolado; o combinado é o cenário mais",
        "exigente e ainda fica na faixa `robust`. A cauda do top-20 (posições",
        "14–20) concentra os trechos instáveis — é onde a decisão de campo",
        "deve ser tratada como hipótese.",
        "",
        "### Top-20 combinado",
        "",
        "| # | Trecho | Escore p5–p95 | Rank p5–p95 | Permanência | Status |",
        "|---:|---|---:|---:|---:|---|",
    ]
    top = [e for e in combined.get("reaches") or []
           if int(e.get("baseline_rank") or 999) <= 20]
    for e in top:
        lo, hi = e.get("score_interval") or [None, None]
        rlo, rhi = e.get("rank_interval") or [None, None]
        status = "instável" if e.get("rank_unstable") else "estável"
        lines.append(
            f"| {e.get('baseline_rank')} | `{e.get('id')}` | "
            f"{num(lo, 3)}–{num(hi, 3)} | {rlo}–{rhi} | "
            f"{pct(e.get('rank_stability'))} | {status} |")
    lines += [
        "",
        "### Portfólio publicado (herdado, sem ajuste)",
        "",
        f"- {po.get('n')} trechos; {num(po.get('restore_ha'), 1)} ha "
        f"restauráveis; custo {num(po.get('cost_units'))} de "
        f"{num((portfolio.get('budget') or {}).get('units'))} unidades; "
        f"valor {num(po.get('value'), 1)} vs {num(ind.get('value'), 1)} do "
        f"top-20 individual ({pct(gain.get('value_frac'))}).",
        "- O portfólio não é reotimizado em cada sorteio; a incerteza mede a",
        "  estabilidade do top-20 por escore, não a do otimizador.",
        "",
        "## Congelamento e hashes",
        "",
        "`freeze.json` é a evidência. SHA-256 dos artefatos publicados:",
        "",
        "| Arquivo | SHA-256 |",
        "|---|---|",
    ]
    for name, digest in sorted((freeze.get("artifacts") or {}).items()):
        lines.append(f"| `{name}` | `{digest}` |")
    lines += [
        "",
        "Hashes da fonte v5-portfolio ficam em `source_artifacts` no mesmo",
        "arquivo. O V18 recomputa os dois conjuntos e exige que o escore,",
        "banda, componentes, CI e portfólio sejam idênticos à fonte.",
        "",
        "### Regras de mudança",
        "",
    ]
    for i, rule in enumerate(freeze.get("rules") or [], start=1):
        lines.append(f"{i}. {rule}")
    lines += [
        "",
        f"**Promoção:** {freeze.get('promotion')}",
        "",
        "## Validação V1–V18 (V13–V18 explícitos)",
        "",
        "O mapa de gates é: **V13** convergência da v4 (schema, n, fontes,",
        "limitações e hashes); **V14** geometria/cobertura; **V15** sinal;",
        "**V16** conectividade; **V17** portfólio; **V18** incerteza e",
        "congelamento. O spec #15 previa V13–V16; a implementação separou",
        "conectividade, portfólio e incerteza em V16–V18, sem renumerar os",
        "gates já publicados.",
        "",
        f"Veredito: **{validation.get('verdict')}** — "
        f"{validation.get('n_checks')} checagens, "
        f"{validation.get('n_fail')} FAIL, {validation.get('n_warn')} WARN. "
        f"Consistência V1–V18 (fora V7): "
        f"**{consistency.get('verdict')}** "
        f"({consistency.get('n_fail')} FAIL / "
        f"{consistency.get('n_warn')} WARN). V7 (CBERS) fica separado: "
        f"**{v7.get('verdict')}**, {v7.get('n_fail')} FAIL, "
        f"{v7.get('n_warn')} WARN.",
        "",
        "### V13 — convergência",
        "",
        "O V13 lê `v2_validation/convergencia_v4.json` e exige schema",
        "`convergencia_v4/v1`, `n=144` reconciliado com o design, fontes com",
        "status/n/limitações, e os 8 hashes da v4 congelada. Ausência,",
        "schema inválido ou hash divergente é FAIL.",
        "",
        "### V18",
        "",
        "| Status | Checagem |",
        "|---|---|",
    ]
    for c in v18:
        lines.append(f"| {c['status']} | {c['detail']} |")
    lines += [
        "",
        "### WARNs desta build",
        "",
        "| Gate | Detalhe |",
        "|---|---|",
    ]
    for c in warns:
        lines.append(f"| {c['gate']} | {c['detail']} |")
    lines += [
        "",
        "Os WARNs são herdados e declarados: janelas com 2 cenas, rios",
        "mistos, ordens OSM não sequenciais, ausência de SR e de crosscheck",
        "CBERS nesta versão, e gaps de proveniência de cenas. Nenhum é FAIL.",
        "",
        "## v4 e previews intocadas",
        "",
        f"A v4 continua `latest` com **{v4_summary.get('n_reaches')}** trechos, "
        f"bandas {v4_summary.get('bands')} e confiança "
        f"{v4_summary.get('confidence_counts')}. O V18 confere os 8 hashes",
        "congelados da v4 (manifest, methods, reaches, summary, crosscheck,",
        "validation, sr_summary e field). As quatro previews anteriores",
        "(`v5-geometria`, `v5-sinal`, `v5-conectividade`, `v5-portfolio`)",
        "seguem com `preview: true`; a v5 é `frozen: true` e `candidate: true`",
        "no seletor, sem virar `latest`.",
        "",
        "## Limitações",
        "",
    ]
    for item in uncertainty.get("limitations") or []:
        lines.append(f"- {item}.")
    lines += [
        "- Sem campo, a v5 não pode ser chamada de acurada: a alegação",
        "  máxima é validade convergente + robustez + reprodutibilidade.",
        "- O Monte Carlo de geometria é uma sensibilidade declarada, não uma",
        "  nova extração de máscara/HAND.",
        "- O top-20 é a lista por escore; o portfólio publicado é uma",
        "  heurística separada e não é reotimizado em cada sorteio.",
        "",
        "## Pendências para a v6 (não implementadas nesta correção)",
        "",
        "- **Potencial de regeneração no escore:** entra como componente/insumo",
        "  novo, muda a fórmula e exige nova validação; não pode ser editado",
        "  dentro da v5 congelada.",
        "- **Integração de S1/EVI no escore:** hoje o sinal muda as observações,",
        "  não os pesos/componentes; incorporá-lo ao índice é mudança de modelo.",
        "- **APP legal no crosscheck CAR:** a camada pública usada é de imóveis,",
        "  não de APP declarada; usar APP legal exige outra fonte/contrato e",
        "  autorização, sem reescrever a v4.",
        "",
        "Justificativa: a v5 está congelada para o campo; qualquer mudança de",
        "modelo, peso ou alvo antes do campo quebraria o congelamento. Essas",
        "três frentes ficam para a v6, em pasta nova, com diff explícito e",
        "nova validação.",
        "",
        "## Reprodutibilidade",
        "",
        "```bash",
        "# 1) congelar a v5 a partir da v5-portfolio publicada (rede não usada)",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_freeze.py \\",
        "  --basin taquari --publish",
        "# 2) validação V1–V18 (V13 convergência; V14–V18 fases) e relatório",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \\",
        "  --basin taquari --version v5 \\",
        "  --out backend/data/basins/taquari/v5/validation.json",
        "/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v5_final.py",
        "# 3) contrato sintético (sem rede/geo)",
        "python backend/jobs/build_v5_freeze.py --synthetic 24 --seed 7 \\",
        "  --out /tmp/v5final/taquari/v5",
        "```",
        "",
        "## Evidências",
        "",
        "- `v2_validation/evidencias/taquari_v5_final_incerteza.json`",
        "- `v2_validation/evidencias/taquari_v5_final_freeze.json`",
        "- `v2_validation/evidencias/taquari_v5_final_validacao.json`",
        "- `v2_validation/evidencias/taquari_v5_final_portfolio.json`",
        "- `backend/data/basins/taquari/v5/` e espelho em",
        "  `frontend/public/data/basins/taquari/v5/`",
        "",
    ]
    OUT.write_text("\n".join(lines))

    doc_lines = [
        "# Congelamento da v5 (candidata pré-campo)",
        "",
        "**Ticket:** #25 (Fase 4) · **Data do congelamento:** "
        f"{freeze.get('frozen_at')} · **Commit de referência:** "
        f"`{freeze.get('git_commit')}` · **Método:** "
        f"`{manifest.get('methods_version')}` · **Fonte:** "
        "`v5-portfolio`.",
        "",
        "A v5 está **congelada como candidata**. A v4 continua `latest`;",
        "nenhum peso, corte, componente, geometria, insumo ou dado da v5 é",
        "ajustado depois deste documento. A promoção depende do campo e de",
        "decisão explícita, nunca de reajuste do alvo.",
        "",
        "O relatório completo de incerteza, cenários e validação está em",
        "[`v2_validation/relatorio_v5_final.md`](../../v2_validation/relatorio_v5_final.md).",
        "",
        "## O que está congelado",
        "",
        f"- `{manifest.get('version')}` / `{manifest.get('methods_version')}`;",
        f"  fonte `{manifest.get('source_version')}`.",
        f"- Pesos `{weights}`; cortes `{cutoffs}`.",
        "- Artefatos em `backend/data/basins/taquari/v5/` (espelho em",
        "  `frontend/public/data/basins/taquari/v5/`).",
        "",
        "## Hashes",
        "",
        "| Arquivo | SHA-256 |",
        "|---|---|",
    ]
    for name, digest in sorted((freeze.get("artifacts") or {}).items()):
        doc_lines.append(f"| `{name}` | `{digest}` |")
    doc_lines += [
        "",
        "A fonte v5-portfolio também tem hashes em `freeze.json`",
        "(`source_artifacts`). O V18 recomputa ambos e falha se qualquer",
        "escore, banda, componente, CI ou seleção de portfólio divergir.",
        "",
        "## Regras de mudança",
        "",
    ]
    for i, rule in enumerate(freeze.get("rules") or [], start=1):
        doc_lines.append(f"{i}. {rule}")
    doc_lines += [
        "",
        "## Como verificar",
        "",
        "```bash",
        "cd /caminho/do/repo",
        "sha256sum backend/data/basins/taquari/v5/*",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \\",
        "  --basin taquari --version v5 \\",
        "  --out backend/data/basins/taquari/v5/validation.json",
        "```",
        "",
        "O `validation.json` deve publicar V1–V18 (V13 convergência + "
        "V14–V18) com 0 FAIL fora do V7 e "
        "`verdicts.consistency.verdict = PASS_WITH_WARNS` (ou PASS).",
        "",
        "## Assinatura",
        "",
        "| Papel | Nome | Data | SHA do commit |",
        "|---|---|---|---|",
        f"| Responsável técnico | | {freeze.get('frozen_at')} | "
        f"`{(freeze.get('git_commit') or '')[:8]}` |",
        "| Revisor | | | |",
        "| Coordenação | | | |",
        "",
    ]
    DOC.write_text("\n".join(doc_lines))
    print(f"OK: {OUT} e {DOC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
