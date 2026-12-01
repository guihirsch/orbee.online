#!/usr/bin/env python3
"""Relatório v5-sinal × v5-conectividade (ticket #23).

Lê os artefatos publicados da v5-conectividade, da v5-sinal e da v4 congelada,
copia as evidências para ``v2_validation/evidencias/`` e escreve o Markdown.
Sem rede; não recalcula score nem altera artefato.

Uso:
    python v2_validation/relatorio_v4_v5_conectividade.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V5 = REPO / "backend" / "data" / "basins" / "taquari" / "v5-conectividade"
SINAL = REPO / "backend" / "data" / "basins" / "taquari" / "v5-sinal"
GEO = REPO / "backend" / "data" / "basins" / "taquari" / "v5-geometria"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
EVID = REPO / "v2_validation" / "evidencias"
OUT = REPO / "v2_validation" / "relatorio_v4_v5_conectividade.md"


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
        raise SystemExit(f"v5-conectividade ausente: {V5}")
    summary = load(V5, "summary.json")
    coverage = load(V5, "coverage.json")
    ablation = load(V5, "ablation.json")
    validation = load(V5, "validation.json")
    graph = load(V5, "connectivity_graph.json")
    manifest = load(V5, "manifest.json")
    methods = load(V5, "methods.json")
    sinal_summary = load(SINAL, "summary.json") if SINAL.is_dir() else {}
    sinal_manifest = load(SINAL, "manifest.json") if SINAL.is_dir() else {}
    geo_summary = load(GEO, "summary.json") if GEO.is_dir() else {}
    v4_summary = load(V4, "summary.json") if V4.is_dir() else {}
    v4_validation = load(V4, "validation.json") if V4.is_dir() else {}

    EVID.mkdir(parents=True, exist_ok=True)
    for src, dst in (
        (V5 / "coverage.json", EVID / "taquari_v5_conectividade_cobertura.json"),
        (V5 / "ablation.json", EVID / "taquari_v5_conectividade_ablacao.json"),
        (V5 / "validation.json", EVID / "taquari_v5_conectividade_validacao.json"),
        (V5 / "summary.json", EVID / "taquari_v5_conectividade_summary.json"),
        (V5 / "connectivity_graph.json",
         EVID / "taquari_v5_conectividade_grafo.json"),
    ):
        shutil.copyfile(src, dst)

    conn = coverage.get("connectivity") or {}
    cs = conn.get("summary") or {}
    ab = ablation
    ab_score = ab.get("score") or {}
    ab_conn = ab.get("connectivity") or {}
    ab_rank = ab.get("rank") or {}
    ab_conf = ab.get("confidence") or {}
    v16 = [c for c in validation.get("checks", []) if c.get("gate") == "V16"]
    v16_fail = [c for c in v16 if c["status"] == "FAIL"]
    v15 = [c for c in validation.get("checks", []) if c.get("gate") == "V15"]
    v15_fail = [c for c in v15 if c["status"] == "FAIL"]
    v14 = [c for c in validation.get("checks", []) if c.get("gate") == "V14"]
    v14_fail = [c for c in v14 if c["status"] == "FAIL"]
    consistency = validation.get("verdicts", {}).get("consistency", {})
    v4_consistency = v4_validation.get("verdicts", {}).get("consistency", {})
    bands = summary.get("bands") or {}
    conf = summary.get("confidence_counts") or {}
    source = conn.get("source") or {}
    meta_source = (manifest.get("connectivity") or {}).get("source") or {}
    score_v5sinal = sinal_summary.get("score_mean")
    score_conn = summary.get("score_mean")

    lines = [
        "# Relatório v5-sinal × v5-conectividade — paisagem, fragmento e grafo",
        "",
        f"**Ticket:** #23 (Fase 4) · **Spec:** #15 · **Base:** "
        f"`feat/metodologia-v5` · **Gerado de:** "
        f"`backend/data/basins/taquari/v5-conectividade/`.",
        "",
        "A v5-conectividade é uma versão **preview**: a v4 continua `latest` e",
        "v1–v3, v5-geometria e v5-sinal seguem publicadas e intocadas. O",
        "escore mantém os pesos e os outros quatro componentes da v4; só o",
        "componente `connectivity` muda — sai o vizinho-de-rio, entra a",
        "conectividade de paisagem MapBiomas.",
        "",
        "## Resumo",
        "",
        f"- **{summary.get('n_reaches')}** trechos pontuados; escore médio "
        f"**{num(score_conn, 4)}** (v5-sinal **{num(score_v5sinal, 4)}**); "
        f"bandas {bands}; confiança {conf}.",
        f"- Floresta média em 1 km **{pct(cs.get('forest_1km_mean'))}** e em "
        f"5 km **{pct(cs.get('forest_5km_mean'))}**; distância média ao "
        f"fragmento **{num(cs.get('distance_m_mean'), 1)} m**.",
        f"- **{cs.get('n_reaches_with_fragment_5km')}/"
        f"{cs.get('n_reaches')}** trechos com fragmento (>= 1 ha) em 5 km; "
        f"média de **{num(cs.get('n_fragments_5km_mean'), 1)}** manchas e "
        f"**{num(cs.get('n_components_5km_mean'), 1)}** componentes por "
        "trecho.",
        f"- Grafo global: **{graph.get('n_fragments')}** manchas, "
        f"**{num(graph.get('forest_area_ha'), 0)} ha** de floresta, "
        f"**{graph.get('n_edges')}** arestas <= 500 m e "
        f"**{graph.get('n_components')}** componentes; "
        f"**{pct(graph.get('largest_component_share'))}** da área na maior "
        f"componente ({graph.get('largest_component', {}).get('n_fragments')} "
        "manchas).",
        f"- Ablação v5-sinal × v5-conectividade: **{ab.get('n_pairs')}** "
        f"pares; delta médio **{num(ab_score.get('mean_delta'), 4)}**; "
        f"Spearman **{num(ab_rank.get('spearman'), 3)}**, tau-b "
        f"**{num(ab_rank.get('kendall_tau'), 3)}**, top-{ab.get('top_k')} "
        f"overlap **{ab.get('top_k_overlap')}**.",
        f"- Componente `connectivity`: média **"
        f"{num(ab_conn.get('mean_v5_sinal'), 4)} → "
        f"{num(ab_conn.get('mean_v5_conectividade'), 4)}**; delta médio "
        f"**{num(ab_conn.get('mean_delta'), 4)}**; Spearman antigo×novo "
        f"**{num(ab_conn.get('spearman'), 3)}**.",
        f"- Gate V16: **{'PASS' if not v16_fail else 'FAIL'}** "
        f"({len(v16)} checagens); V15: "
        f"**{'PASS' if not v15_fail else 'FAIL'}** (sinal herdado); V14: "
        f"**{'PASS' if not v14_fail else 'FAIL'}**. Consistência V1–V16: "
        f"**{consistency.get('n_fail', 0)}** FAIL / "
        f"**{consistency.get('n_warn', 0)}** WARN (V7 é o crosscheck CBERS e "
        "fica declarado à parte).",
        "",
        "## Dados e recorte",
        "",
        "| Dataset | Versão/fonte | Licença | Papel |",
        "|---|---|---|---|",
        "| MapBiomas | Coleção 11, 2025, legenda `coverage-bypu14`, imagem "
        "pública renderizada | CC BY 4.0 | floresta, fragmentos e grafo |",
        "| v5-sinal | artefato publicado no #22 | — | trechos, geometria, "
        "sinal, escore e confiança de referência |",
        "",
        f"Recorte: piloto de **{summary.get('n_reaches')}** trechos do baixo "
        "Taquari + afluentes, com a mesma máscara restaurável da v5-sinal.",
        "A bacia inteira não é extrapolada. A imagem MapBiomas cobre o piloto",
        "com 6 km de margem para não cortar os raios de 5 km.",
        "",
        f"Resolução efetiva da imagem: **{source.get('image_size')}** px, "
        f"**~{meta_source.get('pixel_size_m', ['n/d', 'n/d'])[1]} m (lon) × "
        f"{meta_source.get('pixel_size_m', ['n/d', 'n/d'])[0]} m (lat)**; "
        f"floresta no recorte **{pct((graph.get('source') or {}).get('forest_fraction'))}**. "
        "Não é o COG de 30 m.",
        "",
        "## Método",
        "",
        "### Floresta e fragmentos",
        "",
        "- **Floresta**: classes florestais da legenda MapBiomas (mesmo",
        "  mapeamento de cores do #17). Cores fora da legenda são contadas",
        "  como `unknown_color_pixels`; nesta build foram 0.",
        "- **Fragmento**: mancha florestal 8-conectada com área >= 1 ha;",
        "  pixels isolados e corredores muito estreitos não entram.",
        "- **% de floresta em 1/5 km**: fração de pixels florestais dentro de",
        "  um buffer circular de 1 km e 5 km ao redor da linha do trecho.",
        "",
        "### Distância e grafo",
        "",
        "- **Distância ao fragmento**: mínimo, em metros, entre os pixels do",
        "  trecho e os pixels de um fragmento (>= 1 ha) dentro de 5 km. Sem",
        "  fragmento no raio, `distance_to_fragment_m` fica `null` e o",
        "  componente usa o pior caso; nada é inventado.",
        "- **Grafo**: nós = fragmentos em 5 km; aresta quando o vão mínimo",
        "  entre manchas é <= 500 m. O vão é estimado na fronteira de Voronoi",
        "  da distância ao fragmento (erro <= 1 pixel), não é distância",
        "  geodésica exata entre polígonos.",
        "- Métricas por trecho: `n_fragments_1km/5km`, `n_edges_5km`,",
        "  `n_components_5km`, `mean_degree_5km`, `largest_component_share`,",
        "  área do fragmento mais próximo e do maior fragmento.",
        "",
        "### Normalização do componente",
        "",
        "O componente mantém a semântica v4: **0 = conectado, 1 = isolado**.",
        "",
        "```",
        "landscape = 0.40 * min(1, floresta_1km / 0.50)",
        "          + 0.30 * min(1, floresta_5km / 0.60)",
        "          + 0.20 * (1 - min(1, distancia_fragmento_m / 500))",
        "          + 0.10 * largest_component_share",
        "",
        "connectivity = 1 - landscape",
        "```",
        "",
        "As referências (50% em 1 km, 60% em 5 km, 500 m e a maior componente",
        "0..1) são heurísticas declaradas para dar escala; não são limiares",
        "legais, ecológicos ou validados em campo. A normalização soma 1 e é",
        "publicada em `methods.json`/`manifest.json`.",
        "",
        "### Escore, bandas e confiança",
        "",
        "- Pesos v4 preservados: `severity 0,35 / no_regen 0,25 /",
        "  connectivity 0,20 / risk 0,15 / cost 0,05`.",
        "- Só `connectivity` muda; `severity`, `no_regen`, `risk`, `cost` e a",
        "  fórmula de banda percentílica continuam iguais.",
        "- O `score_ci` da v5-sinal é herdado e **deslocado** pelo delta",
        "  determinístico do componente (`0,20 × (novo − antigo)`). A largura",
        "  é preservada; a conectividade não tem incerteza de pixel no",
        "  bootstrap. Essa limitação está declarada no `methods.json`.",
        "",
        "## Cobertura",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Trechos | {cs.get('n_reaches')} |",
        f"| Floresta média em 1 km | {pct(cs.get('forest_1km_mean'))} |",
        f"| Floresta média em 5 km | {pct(cs.get('forest_5km_mean'))} |",
        f"| Distância média ao fragmento | {num(cs.get('distance_m_mean'), 1)} m |",
        f"| Trechos com fragmento em 5 km | "
        f"{cs.get('n_reaches_with_fragment_5km')} "
        f"({pct(cs.get('frac_reaches_with_fragment_5km'))}) |",
        f"| Manchas em 5 km (média) | {num(cs.get('n_fragments_5km_mean'), 1)} |",
        f"| Componentes em 5 km (média) | "
        f"{num(cs.get('n_components_5km_mean'), 1)} |",
        f"| Maior componente (média da fração) | "
        f"{pct(cs.get('largest_component_share_mean'))} |",
        f"| Componente connectivity médio | "
        f"{num(cs.get('component_mean'), 4)} |",
        "",
        "Distribuição (p10 / mediana / p90):",
        "",
        "| Métrica | p10 | mediana | p90 |",
        "|---|---:|---:|---:|",
        f"| Floresta 1 km | {pct((conn.get('distribution') or {}).get('forest_1km', {}).get('p10'))} | "
        f"{pct((conn.get('distribution') or {}).get('forest_1km', {}).get('median'))} | "
        f"{pct((conn.get('distribution') or {}).get('forest_1km', {}).get('p90'))} |",
        f"| Floresta 5 km | {pct((conn.get('distribution') or {}).get('forest_5km', {}).get('p10'))} | "
        f"{pct((conn.get('distribution') or {}).get('forest_5km', {}).get('median'))} | "
        f"{pct((conn.get('distribution') or {}).get('forest_5km', {}).get('p90'))} |",
        f"| Distância (m) | {num((conn.get('distribution') or {}).get('distance_m', {}).get('p10'), 0)} | "
        f"{num((conn.get('distribution') or {}).get('distance_m', {}).get('median'), 0)} | "
        f"{num((conn.get('distribution') or {}).get('distance_m', {}).get('p90'), 0)} |",
        "",
        "## Ablação vizinho-de-rio × paisagem",
        "",
        "Mesmos trechos, mesmas janelas e mesmos pesos; a única diferença é o",
        "componente `connectivity`. O delta mede sensibilidade, não acurácia.",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Pares | {ab.get('n_pairs')} |",
        f"| Escore médio v5-sinal | {num(ab_score.get('mean_v5_sinal'), 4)} |",
        f"| Escore médio v5-conectividade | "
        f"{num(ab_score.get('mean_v5_conectividade'), 4)} |",
        f"| Delta médio | {num(ab_score.get('mean_delta'), 4)} |",
        f"| Delta mediano | {num(ab_score.get('median_delta'), 4)} |",
        f"| Delta mínimo / máximo | {num(ab_score.get('min_delta'), 4)} / "
        f"{num(ab_score.get('max_delta'), 4)} |",
        f"| v5-conectividade maior / menor / igual | "
        f"{ab_score.get('n_v5_conectividade_higher')} / "
        f"{ab_score.get('n_v5_conectividade_lower')} / "
        f"{ab_score.get('n_equal')} |",
        f"| Spearman | {num(ab_rank.get('spearman'), 3)} |",
        f"| Kendall tau-b | {num(ab_rank.get('kendall_tau'), 3)} |",
        f"| Top-{ab.get('top_k')} overlap | {ab.get('top_k_overlap')} |",
        f"| Componente antigo → novo | "
        f"{num(ab_conn.get('mean_v5_sinal'), 4)} → "
        f"{num(ab_conn.get('mean_v5_conectividade'), 4)} |",
        f"| Componente: delta médio | {num(ab_conn.get('mean_delta'), 4)} |",
        f"| Componente: Spearman antigo×novo | "
        f"{num(ab_conn.get('spearman'), 3)} |",
        f"| Low v5-sinal → v5-conectividade | "
        f"{ab_conf.get('n_low_sinal')} → "
        f"{ab_conf.get('n_low_conectividade')} |",
        "",
        "Migração de banda:",
        "",
        "| Transição | n |",
        "|---|---:|",
    ]
    for key, value in (ab.get("band_migration") or {}).items():
        lines.append(f"| {key} | {value} |")
    lines += [
        "",
        "Componentes (delta médio): " + ", ".join(
            f"`{k}` {v:+.4f}"
            for k, v in (ab.get("components_delta") or {}).items()
        ) + ".",
        "",
        "## Gate V16",
        "",
        "O V16 valida o bloco `connectivity` (método, MapBiomas, raios,",
        "fragmento, grafo, normalização e pesos v4), a cobertura, a ablação",
        "pareada (escore, componente, rank estável, top-20) e",
        "`connectivity_v5` por trecho.",
        "",
        "| Status | Checagem |",
        "|---|---|",
    ]
    for c in v16:
        lines.append(f"| {c['status']} | {c['detail']} |")
    lines += [
        "",
        "## v4 / v5-geometria / v5-sinal intocadas",
        "",
        f"A v4 continua com **{v4_summary.get('n_reaches')}** trechos, bandas "
        f"`{v4_summary.get('bands')}` e confiança "
        f"`{v4_summary.get('confidence_counts')}`; consistência V1–V12 "
        f"**{v4_consistency.get('n_fail', 0)}** FAIL / "
        f"**{v4_consistency.get('n_warn', 0)}** WARN. A v5-geometria continua "
        f"com **{geo_summary.get('n_reaches')}** trechos e a v5-sinal com "
        f"**{sinal_summary.get('n_reaches')}** trechos; ambas seguem "
        "`preview: true` e não foram reescritas. O `basins.json` mantém",
        "`latest: v4` e lista as três previews.",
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
        "# lê a v5-sinal publicada; baixa/cacheia a imagem MapBiomas",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/build_v5_connectivity.py \\",
        "  --basin taquari --publish",
        "/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \\",
        "  --basin taquari --version v5-conectividade \\",
        "  --out backend/data/basins/taquari/v5-conectividade/validation.json",
        "/tmp/atesto-v5-venv/bin/python v2_validation/relatorio_v4_v5_conectividade.py",
        "```",
        "",
        "Contrato sintético (sem rede/geo):",
        "",
        "```bash",
        "python backend/jobs/build_v5_connectivity.py --synthetic 12 --seed 7 \\",
        "  --out /tmp/v5conectividade/taquari/v5-conectividade",
        "python backend/jobs/validate_basin.py --basin taquari \\",
        "  --version v5-conectividade --data-root /tmp/v5conectividade \\",
        "  --out /tmp/v5conectividade/taquari/v5-conectividade/validation.json",
        "```",
        "",
        "## Arquivos",
        "",
        "- `backend/app/services/v5_connectivity.py` — fragmentos, grafo,",
        "  distância, normalização, ablação, cobertura e metadados.",
        "- `backend/jobs/build_v5_connectivity.py` — build real/sintético.",
        "- `backend/jobs/validate_basin.py` — gate V16.",
        "- `backend/tests/test_v5_connectivity.py` e",
        "  `backend/tests/test_build_v5_connectivity_contract.py`.",
        "- `docs/v5/07-conectividade-v5.md` — método e limitações.",
        "- `frontend/public/data/basins/taquari/v5-conectividade/` — preview.",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"OK: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
