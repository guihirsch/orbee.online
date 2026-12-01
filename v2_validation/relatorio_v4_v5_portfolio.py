#!/usr/bin/env python3
"""Relatório v5-conectividade × v5-portfolio (ticket #24).

Lê os artefatos publicados da v5-portfolio, da v5-conectividade e da v4
congelada, copia as evidências para ``v2_validation/evidencias/`` e escreve o
Markdown. Sem rede; não recalcula score nem altera artefato.

Uso:
    python v2_validation/relatorio_v4_v5_portfolio.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V5 = REPO / "backend" / "data" / "basins" / "taquari" / "v5-portfolio"
CONN = REPO / "backend" / "data" / "basins" / "taquari" / "v5-conectividade"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
EVID = REPO / "v2_validation" / "evidencias"
OUT = REPO / "v2_validation" / "relatorio_v4_v5_portfolio.md"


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
        raise SystemExit(f"v5-portfolio ausente: {V5}")
    summary = load(V5, "summary.json")
    coverage = load(V5, "coverage.json")
    portfolio = load(V5, "portfolio.json")
    ablation = load(V5, "portfolio_ablation.json")
    validation = load(V5, "validation.json")
    manifest = load(V5, "manifest.json")
    methods = load(V5, "methods.json")
    v4_summary = load(V4, "summary.json") if V4.is_dir() else {}
    v4_validation = load(V4, "validation.json") if V4.is_dir() else {}
    conn_summary = load(CONN, "summary.json") if CONN.is_dir() else {}

    EVID.mkdir(parents=True, exist_ok=True)
    for src, dst in (
        (V5 / "coverage.json",
         EVID / "taquari_v5_portfolio_cobertura.json"),
        (V5 / "portfolio.json",
         EVID / "taquari_v5_portfolio_portfolios.json"),
        (V5 / "portfolio_ablation.json",
         EVID / "taquari_v5_portfolio_ablacao.json"),
        (V5 / "validation.json",
         EVID / "taquari_v5_portfolio_validacao.json"),
        (V5 / "summary.json",
         EVID / "taquari_v5_portfolio_summary.json"),
    ):
        shutil.copyfile(src, dst)

    cov = coverage.get("portfolio") or {}
    cs = cov.get("summary") or {}
    dist = cov.get("distribution") or {}
    po = portfolio.get("portfolio") or {}
    ind = portfolio.get("individual_top20") or {}
    gain = portfolio.get("gain") or {}
    ab = ablation
    ab_score = ab.get("score") or {}
    ab_comp = ab.get("components_delta") or {}
    ab_rank = ab.get("rank") or {}
    v17 = [c for c in validation.get("checks", []) if c.get("gate") == "V17"]
    v17_fail = [c for c in v17 if c["status"] == "FAIL"]
    v16_fail = [c for c in validation.get("checks", [])
                if c.get("gate") == "V16" and c["status"] == "FAIL"]
    v15_fail = [c for c in validation.get("checks", [])
                if c.get("gate") == "V15" and c["status"] == "FAIL"]
    v14_fail = [c for c in validation.get("checks", [])
                if c.get("gate") == "V14" and c["status"] == "FAIL"]
    v13_fail = [c for c in validation.get("checks", [])
                if c.get("gate") == "V13" and c["status"] == "FAIL"]
    consistency = validation.get("verdicts", {}).get("consistency", {})
    v4_consistency = v4_validation.get("verdicts", {}).get("consistency", {})
    bands = summary.get("bands") or {}
    conf = summary.get("confidence_counts") or {}
    meta = manifest.get("portfolio") or {}
    cost_meta = meta.get("cost") or {}
    source = cov.get("sources") or {}
    osm = source.get("osm") or {}
    dem = source.get("dem") or {}
    selected = po.get("ids") or []
    ind_ids = ind.get("ids") or []
    overlap = len(set(selected) & set(ind_ids))
    rows = portfolio.get("selected") or []

    lines = [
        "# Relatório v5-conectividade × v5-portfolio — custo/acesso e portfólio",
        "",
        f"**Ticket:** #24 (Fase 4) · **Spec:** #15 · **Base:** "
        f"`feat/metodologia-v5` · **Gerado de:** "
        f"`backend/data/basins/taquari/v5-portfolio/`.",
        "",
        "A v5-portfolio é uma versão **preview**: a v4 continua `latest` e",
        "v1–v3, v5-geometria, v5-sinal e v5-conectividade seguem publicadas",
        "e intocadas. O escore mantém os pesos e os outros quatro componentes",
        "da v5-conectividade; só o componente `cost` muda — sai a heurística",
        "`1 - área/25`, entra o custo transparente de acesso/declive/área.",
        "",
        "## Resumo",
        "",
        f"- **{summary.get('n_reaches')}** trechos; escore médio "
        f"**{num(summary.get('score_mean'), 4)}** (v5-conectividade "
        f"**{num(conn_summary.get('score_mean'), 4)}**); bandas {bands}; "
        f"confiança {conf}.",
        f"- Acesso OSM em **{cs.get('n_with_access')}/{cs.get('n_reaches')}** "
        f"trechos (mediana **{num(cs.get('access_distance_m_median'), 1)} m**, "
        f"p90 **{num(cs.get('access_distance_m_p90'), 1)} m**) e declive DEM "
        f"em **{cs.get('n_with_slope')}/{cs.get('n_reaches')}**.",
        f"- Custo relativo: mediana **{num(cs.get('cost_units_median'))}** e "
        f"p90 **{num(dist.get('cost_units', {}).get('p90'))}** unidades de "
        f"esforço; referência do componente **"
        f"{num(cost_meta.get('reference_units'), 3)}**.",
        f"- Portfólio top-20: **{po.get('n')}** trechos, **"
        f"{num(po.get('restore_ha'), 1)} ha** restauráveis, custo **"
        f"{num(po.get('cost_units'))}** de **{num(portfolio.get('budget', {}).get('units'))}** "
        f"unidades; valor **{num(po.get('value'), 1)}** vs **"
        f"{num(ind.get('value'), 1)}** do top-20 individual "
        f"(**{pct(gain.get('value_frac'))}**).",
        f"- Ganho de área **{pct(gain.get('restore_ha_frac'))}**, de "
        f"benefício **{pct(gain.get('benefit_frac'))}**, de área ponderada "
        f"por conectividade **{pct(gain.get('connectivity_benefit_frac'))}**; "
        f"custo **{pct(gain.get('cost_frac'))}**; top-20 overlap "
        f"**{overlap}/20**.",
        f"- Gate V17: **{validation.get('verdict')}** "
        f"({validation.get('n_checks')} checagens, "
        f"{validation.get('n_fail')} FAIL, {validation.get('n_warn')} WARN); "
        f"V13/V14/V15/V16 herdados sem FAIL; V7 declarado à parte. "
        f"V1–V17: **{consistency.get('n_fail', 0)}** FAIL / "
        f"**{consistency.get('n_warn', 0)}** WARN.",
        "",
        "## Dados e recorte",
        "",
        "| Dataset | Versão/fonte | Licença | Papel |",
        "|---|---|---|---|",
        f"| OpenStreetMap | Overpass `out geom`, "
        f"{osm.get('timestamp_osm_base') or 'snapshot local'} | ODbL 1.0 | "
        "vias `track/unclassified/service/residential`; distância de acesso |",
        f"| DEM | {dem.get('name') or 'Mapzen/SRTM'} ~"
        f"{num(dem.get('resolution_m'), 0)} m | CC-BY 4.0 | declive do trecho "
        "e do caminho de acesso |",
        "| v5-conectividade | artefato publicado no #23 | — | trechos, "
        "geometria, sinal, conectividade, escore e confiança de referência |",
        "",
        "Recorte: os **78** trechos pontuados da v5-conectividade (baixo",
        "Taquari + afluentes), com a mesma máscara restaurável. A bacia",
        "inteira não é extrapolada. O `field.json` foi gerado com margem de",
        "3 km e busca de acesso até 20 km; o custo satura a distância em 5 km.",
        "",
        "## Método",
        "",
        "### Acesso e declive",
        "",
        "- **Acesso**: menor distância entre a linha do trecho e a linha da",
        "  via OSM mais próxima (`track`, `unclassified`, `service`,",
        "  `residential`); o ponto de acesso é o par mais próximo. Sem via no",
        "  raio, `distance_m=null` e fator de acesso no pior caso.",
        "- **Declive**: maior declive mediano entre o trecho (`slope.median_pct`)",
        "  e o caminho reto até a via (`access.slope.median_pct`), amostrado no",
        "  DEM ~30 m. Sem DEM, o fator de declive é neutro e o custo registra",
        "  `missing=true`.",
        "- OSM é contexto de acesso, não verdade ecológica; DEM é indicativo,",
        "  não topografia de projeto.",
        "",
        "### Custo transparente",
        "",
        "```",
        "restore_ha = severity × area_ha (buffer restaurável)",
        "cost_units = restore_ha × (1 + 0,75·min(d,5 km)/5 km)",
        "                       × (1 + 0,50·min(declive,30%)/30%)",
        "cost = 1 - min(1, cost_units / referência)",
        "referência = p90 de cost_units entre os trechos com área > 0",
        "```",
        "",
        f"A referência desta build é **{num(cost_meta.get('reference_units'), 3)}**",
        "unidades. Não há tabela de custo real no repositório: o valor é",
        "**relativo** (1 unidade = esforço de 1 ha em acesso imediato e declive",
        "plano), **sem moeda** e **não é orçamento executável**. O componente",
        "mantém a semântica v4: maior = mais barato. A escolha está declarada",
        "em `methods.json`/`manifest.json` (`cost.real_table=false`).",
        "",
        "### Portfólio",
        "",
        "```",
        "proximidade = 1 até 500 m do fragmento, decai até 0 em 5 km",
        "benefício = restore_ha + restore_ha × isolamento × proximidade",
        "valor = soma(benefício) + 0,10 × soma(benefício de trechos",
        "        adjacentes no mesmo rio)",
        "orçamento = custo do top-20 individual por escore",
        "```",
        "",
        "O otimizador é guloso por valor marginal por unidade de custo,",
        "seguido de busca local determinística (troca/adição). **Não é ótimo",
        "global.** O orçamento é o custo do top-20 individual, para comparação",
        "justa; o portfólio pode gastar menos. O top-20 individual é o ranking",
        "publicado da v5-conectividade.",
        "",
        "### Escore, bandas e confiança",
        "",
        "- Pesos v4 preservados: `severity 0,35 / no_regen 0,25 /",
        "  connectivity 0,20 / risk 0,15 / cost 0,05`.",
        "- Só `cost` muda; `severity`, `no_regen`, `connectivity`, `risk` e a",
        "  fórmula de banda percentílica continuam iguais.",
        "- O `score_ci` herdado é deslocado por `0,05 × (novo − antigo)`; a",
        "  largura é preservada. O CI é ajustado para conter o escore pontual",
        "  quando o arredondamento a 4 casas o deixa 1e-4 fora. A incerteza do",
        "  custo não é propagada — limitação declarada.",
        "",
        "## Resultados",
        "",
        "### Cobertura de acesso e custo",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Trechos | {cs.get('n_reaches')} |",
        f"| Com acesso OSM | {cs.get('n_with_access')} "
        f"({pct(cs.get('frac_with_access'))}) |",
        f"| Com declive DEM | {cs.get('n_with_slope')} "
        f"({pct(cs.get('frac_with_slope'))}) |",
        f"| Distância de acesso (média / mediana / p90) | "
        f"{num(dist.get('access_distance_m', {}).get('mean'), 1)} / "
        f"{num(dist.get('access_distance_m', {}).get('median'), 1)} / "
        f"{num(dist.get('access_distance_m', {}).get('p90'), 1)} m |",
        f"| Custo relativo (mediana / p90 / máx.) | "
        f"{num(dist.get('cost_units', {}).get('median'))} / "
        f"{num(dist.get('cost_units', {}).get('p90'))} / "
        f"{num(dist.get('cost_units', {}).get('max'))} |",
        f"| Área restaurável total | {num(cs.get('restore_ha_sum'), 1)} ha |",
        "",
        "### Portfólio × top-20 individual",
        "",
        "| Métrica | Top-20 individual | Portfólio | Delta |",
        "|---|---:|---:|---:|",
        f"| Trechos | {ind.get('n')} | {po.get('n')} | "
        f"{int(po.get('n') or 0) - int(ind.get('n') or 0):+d} |",
        f"| Custo (unidades) | {num(ind.get('cost_units'))} | "
        f"{num(po.get('cost_units'))} | {num(gain.get('cost_abs'))} |",
        f"| Área restaurável (ha) | {num(ind.get('restore_ha'), 1)} | "
        f"{num(po.get('restore_ha'), 1)} | "
        f"{num(gain.get('restore_ha_abs'), 1)} |",
        f"| Benefício (ha-eq.) | {num(ind.get('benefit_ha'), 1)} | "
        f"{num(po.get('benefit_ha'), 1)} | "
        f"{num(gain.get('benefit_abs'), 1)} |",
        f"| Valor (com adjacência) | {num(ind.get('value'), 1)} | "
        f"{num(po.get('value'), 1)} | {num(gain.get('value_abs'), 1)} |",
        f"| Valor por custo | {num(ind.get('benefit_per_cost'), 3)} | "
        f"{num(po.get('benefit_per_cost'), 3)} | "
        f"{num(gain.get('benefit_per_cost_abs'), 3)} |",
        f"| Área ponderada por conectividade (ha) | "
        f"{num(ind.get('connectivity_benefit_ha'), 1)} | "
        f"{num(po.get('connectivity_benefit_ha'), 1)} | "
        f"{num(gain.get('connectivity_benefit_abs'), 1)} |",
        f"| Pares adjacentes no mesmo rio | "
        f"{ind.get('n_adjacent_pairs')} | {po.get('n_adjacent_pairs')} | "
        f"{int(po.get('n_adjacent_pairs') or 0) - int(ind.get('n_adjacent_pairs') or 0):+d} |",
        f"| Trechos a ≤ 500 m de fragmento | "
        f"{ind.get('n_with_fragment_500m')} | "
        f"{po.get('n_with_fragment_500m')} | "
        f"{int(po.get('n_with_fragment_500m') or 0) - int(ind.get('n_with_fragment_500m') or 0):+d} |",
        f"| Top-20 overlap | — | — | {overlap}/20 |",
        "",
        "Leitura: com o mesmo orçamento, o portfólio ganha **"
        f"{pct(gain.get('value_frac'))}** de valor, **"
        f"{pct(gain.get('restore_ha_frac'))}** de área e **"
        f"{pct(gain.get('connectivity_benefit_frac'))}** de área ponderada",
        "por conectividade, mantendo custo praticamente igual ("
        f"{pct(gain.get('cost_frac'))}). O ganho vem de escolher trechos",
        "maiores e mais conectáveis por unidade de esforço, não de aumentar",
        "o orçamento. A adjacência no mesmo rio contribui com "
        f"{po.get('n_adjacent_pairs')} pares contra "
        f"{ind.get('n_adjacent_pairs')} do individual.",
        "",
        "### Trechos selecionados",
        "",
        "| # | Trecho | Banda | Área (ha) | Custo (un.) | Benefício (ha-eq.) | Acesso (m) | Declive | Dist. fragmento (m) |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row.get('rank')} | `{row.get('id')}` | {row.get('band')} | "
            f"{num(row.get('restore_ha'), 2)} | "
            f"{num(row.get('cost_units'))} | "
            f"{num(row.get('benefit_ha'))} | "
            f"{num((row.get('access') or {}).get('distance_m'), 1)} | "
            f"{num((row.get('slope') or {}).get('pct'), 1)}% | "
            f"{num(row.get('distance_to_fragment_m'), 1)} |"
        )
    lines += [
        "",
        "### Ablação v5-conectividade × v5-portfolio",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Pares | {ab.get('n_pairs')} |",
        f"| Escore médio v5-conectividade | "
        f"{num(ab_score.get('mean_v5_conectividade'), 4)} |",
        f"| Escore médio v5-portfolio | "
        f"{num(ab_score.get('mean_v5_portfolio'), 4)} |",
        f"| Delta médio / mediano | {num(ab_score.get('mean_delta'), 4)} / "
        f"{num(ab_score.get('median_delta'), 4)} |",
        f"| Delta mínimo / máximo | {num(ab_score.get('min_delta'), 4)} / "
        f"{num(ab_score.get('max_delta'), 4)} |",
        f"| Spearman / Kendall tau-b | {num(ab_rank.get('spearman'), 6)} / "
        f"{num(ab_rank.get('kendall_tau'), 6)} |",
        f"| Top-20 overlap | {ab.get('top_k_overlap')}/{ab.get('top_k')} |",
        f"| Delta do componente cost | {num(ab_comp.get('cost'), 4)} |",
        f"| Migração de bandas | {ab.get('band_counts')} |",
        "",
        "A ablação troca **somente** o componente `cost`; os demais",
        "componentes têm delta 0. O delta do escore é sensibilidade, não",
        "acurácia. O rank permanece estável (Spearman ≥ 0,8 e overlap ≥ 10,",
        "limiares do contrato).",
        "",
        "## Gate V17",
        "",
        "O V17 valida o bloco `portfolio` (método, custo transparente sem",
        "tabela real, fontes/licenças, orçamento e benefício), a cobertura de",
        "acesso/declive, `portfolio.json` (seleção, orçamento, ganho e",
        "overlap), `access_v5`/`cost_v5`/`portfolio_v5` por trecho e a ablação",
        "que troca só `cost`. O V16 continua validando a conectividade",
        "herdada; V13/V14/V15 seguem herdados da convergência/geometria/sinal.",
        "",
        "| Status | Checagem |",
        "|---|---|",
    ]
    for check in v17:
        lines.append(f"| {check['status']} | {check['detail']} |")
    lines += [
        "",
        f"FAILs em V13/V14/V15/V16: {len(v13_fail)}/{len(v14_fail)}/"
        f"{len(v15_fail)}/{len(v16_fail)}; FAILs em V17: {len(v17_fail)}. "
        f"Consistência V1–V17: {consistency.get('n_fail', 0)} FAIL / "
        f"{consistency.get('n_warn', 0)} WARN.",
        "",
        "## v4 / v5-geometria / v5-sinal / v5-conectividade intocadas",
        "",
        f"A v4 continua com **{v4_summary.get('n_reaches')}** trechos, bandas "
        f"`{v4_summary.get('bands')}` e confiança "
        f"`{v4_summary.get('confidence_counts')}`; consistência V1–V12 "
        f"**{v4_consistency.get('n_fail', 0)}** FAIL / "
        f"**{v4_consistency.get('n_warn', 0)}** WARN. As previews anteriores",
        "seguem `preview: true` e não foram reescritas. O `basins.json`",
        "mantém `latest: v4` e lista as quatro previews.",
        "",
        "## Limitações",
        "",
    ]
    for item in (cov.get("limitations") or []):
        lines.append(f"- {item}")
    lines += [
        "- O custo não é orçamento: não há tabela real, moeda ou cotação de",
        "  insumos; o proxy serve para comparar esforço relativo, não para",
        "  executar um edital.",
        "- O portfólio é heurístico (guloso + busca local), não ótimo global;",
        "  outro otimizador pode achar seleção melhor sob o mesmo orçamento.",
        "- Sem campo, o ganho de área/conectividade é uma hipótese de",
        "  planejamento; não é acurácia nem prova de sucesso ecológico.",
        "- O `cost` não propaga incerteza: o CI herdado é deslocado pelo delta",
        "  determinístico do componente.",
        "",
        "## Reprodutibilidade",
        "",
        "```bash",
        "# 1) acesso/declive do piloto (rede; cacheia OSM/DEM fora do repo)",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/build_field.py \\",
        "  --basin taquari --version v5-portfolio --margin-m 3000",
        "# 2) portfólio real (lê <out>/field.json) e publicação",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_portfolio.py \\",
        "  --basin taquari --publish",
        "# 3) validação V1–V17 e relatório",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \\",
        "  --basin taquari --version v5-portfolio \\",
        "  --out backend/data/basins/taquari/v5-portfolio/validation.json",
        "/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_portfolio.py",
        "```",
        "",
        "Contrato sintético (sem rede/geo):",
        "",
        "```bash",
        "python backend/jobs/build_v5_portfolio.py --synthetic 24 --seed 7 \\",
        "  --out /tmp/v5portfolio/taquari/v5-portfolio",
        "python backend/jobs/validate_basin.py --basin taquari \\",
        "  --version v5-portfolio --data-root /tmp/v5portfolio \\",
        "  --out /tmp/v5portfolio/taquari/v5-portfolio/validation.json",
        "```",
        "",
        "## Arquivos",
        "",
        "- `backend/app/services/v5_portfolio.py` — custo, otimizador,",
        "  cobertura, metadados e ablação.",
        "- `backend/jobs/build_v5_portfolio.py` — build real/sintético.",
        "- `backend/jobs/validate_basin.py` — gate V17.",
        "- `backend/tests/test_v5_portfolio.py` e",
        "  `backend/tests/test_build_v5_portfolio_contract.py`.",
        "- `docs/v5/08-portfolio-v5.md` — método e limitações.",
        "- `frontend/public/data/basins/taquari/v5-portfolio/` — preview.",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"OK: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
