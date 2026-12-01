#!/usr/bin/env python3
"""Relatório v4 × v5-geometria (ticket #20).

Lê os artefatos publicados da v5-geometria e a v4 congelada, copia as
evidências para ``v2_validation/evidencias/`` e escreve o Markdown. Sem rede;
não recalcula score nem altera artefato.

Uso:
    python v2_validation/relatorio_v4_v5_geometria.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
V5 = REPO / "backend" / "data" / "basins" / "taquari" / "v5-geometria"
V4 = REPO / "backend" / "data" / "basins" / "taquari" / "v4"
EVID = REPO / "v2_validation" / "evidencias"
OUT = REPO / "v2_validation" / "relatorio_v4_v5_geometria.md"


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
        raise SystemExit(f"v5-geometria ausente: {V5}")
    coverage = load(V5, "coverage.json")
    ablation = load(V5, "ablation.json")
    validation = load(V5, "validation.json")
    summary = load(V5, "summary.json")
    methods = load(V5, "methods.json")
    manifest = load(V5, "manifest.json")
    v4_summary = load(V4, "summary.json")
    v4_validation = load(V4, "validation.json")

    EVID.mkdir(parents=True, exist_ok=True)
    for src, dst in (
        (V5 / "coverage.json", EVID / "taquari_v5_geometria_cobertura.json"),
        (V5 / "ablation.json", EVID / "taquari_v5_geometria_ablacao.json"),
        (V5 / "validation.json", EVID / "taquari_v5_geometria_validacao.json"),
    ):
        shutil.copyfile(src, dst)

    s = coverage["summary"]
    basin = coverage["basin"]
    ana = coverage["ana"]
    pilot = coverage["pilot"]
    buf = coverage["buffer"]
    masks = coverage["masks"]
    osmc = coverage["osm_completeness"]
    hand = coverage["hand"]
    legal = buf["legal_app"]
    width = buf["width_m"]
    ab = ablation
    band = ab.get("band_migration") or {}
    rank = ab.get("rank") or {}

    by_order = ana.get("by_order") or []
    order_line = ", ".join(
        f"ordem {r['name']}: {num(r['length_km'], 1)} km" for r in by_order[:7]
    )
    by_river = ana.get("by_river") or []
    river_line = ", ".join(
        f"{r['name']} ({num(r['length_km'], 1)} km)" for r in by_river[:8]
    )
    v14 = [c for c in validation.get("checks", []) if c.get("gate") == "V14"]
    v14_fail = [c for c in v14 if c["status"] == "FAIL"]
    no_valid_windows = coverage.get("no_valid_windows") or []
    consistency = validation.get("verdicts", {}).get("consistency", {})
    v4_consistency = v4_validation.get("verdicts", {}).get("consistency", {})

    lines = [
        "# Relatório v4 × v5-geometria — HAND, buffer variável e cobertura",
        "",
        f"**Ticket:** #20 (Fase 2) · **Spec:** #15 · **Base:** "
        f"`feat/metodologia-v5` · **Gerado de:** "
        f"`backend/data/basins/taquari/v5-geometria/`.",
        "",
        "A v5-geometria é uma versão **preview**: a v4 continua `latest` no",
        "seletor e não foi recalculada. O que muda é a unidade de medição —",
        "buffer variável pela largura do leito, HAND e máscaras de",
        "não-restaurável — não o índice (pesos e bandas v4 preservados).",
        "",
        "## Resumo",
        "",
        f"- Bacia ANA Taquari/Antas: **{num(basin['area_km2'], 0)} km²**; rede",
        f"  BHO 1:250.000 com **{num(ana['network_length_km'], 0)} km** em",
        f"  {ana['n_trechos']} trechos.",
        f"- Piloto pontuado: bbox `{pilot['bbox']}` com",
        f"  **{num(pilot['area_km2'], 0)} km²** ({pct(pilot['fraction_of_basin'])}",
        "  da bacia); a bacia inteira entra na cobertura da rede, não no score.",
        f"- **{s['n_reaches_scored']}/{s['n_reaches']}** trechos amostrados",
        f"  pontuados ({pct(s['scored_fraction'])});",
        f"  {coverage['reaches'].get('n_dropped_no_scenes', 0)} sem cena e",
        f"  {coverage['reaches'].get('n_dropped_small_mask', 0)} com máscara",
        "  restaurável pequena foram descartados e declarados.",
        *([f"- {len(no_valid_windows)} janela(s) sem pixel válido declarada(s)",
           "  com `valid_status=no_valid_pixels`; NDVI fica `null`, nunca NaN",
           "  nem zero silencioso."] if no_valid_windows else []),
        f"- Buffer variável: {buf['n_width_measured']} trechos com largura",
        f"  medida no OSM (mediana {num(width.get('median'), 1)} m; faixa",
        f"  {num(width.get('min'), 1)}–{num(width.get('max'), 1)} m);",
        "  os demais usam o fallback fixo de 200 m da v4.",
        f"- **{pct(legal.get('mean_frac'))}** do buffer de 200 m cai na APP",
        f"  legal medida (art. 4º, I), em {legal.get('n_measured', 0)} trechos",
        f"  com largura; mediana {pct(legal.get('median_frac'))}.",
        f"- Máscara restaurável: **{pct(masks.get('frac_restorable'))}** do",
        f"  buffer; exclusões por água {pct(masks['frac_by_source'].get('water'))},",
        f"  urbano {pct(masks['frac_by_source'].get('urban'))},",
        f"  estrada {pct(masks['frac_by_source'].get('road'))} e",
        f"  infraestrutura {pct(masks['frac_by_source'].get('infrastructure'))}.",
        f"- OSM: {pct(osmc.get('frac_with_osm_line'))} do comprimento ANA tem",
        f"  linha/polígono OSM a ≤{osmc.get('threshold_m')} m;",
        f"  {pct(osmc.get('frac_with_width'))} tem largura medida.",
        f"- HAND: {hand.get('source')} a {hand.get('resolution_m')} m,",
        f"  limiar {hand.get('threshold_m')} m; sensibilidade",
        f"  2/5/10 m = {hand.get('sensitivity', {}).get('by_threshold')}.",
        f"- Ablação: {ab.get('n_pairs')} pares; delta médio de escore",
        f"  {num(ab.get('score', {}).get('mean_delta'), 4)}; Spearman",
        f"  {num(rank.get('spearman'), 3)}, tau-b {num(rank.get('kendall_tau'), 3)},",
        f"  top-{ab.get('top_k')} overlap {ab.get('top_k_overlap')}.",
        f"- Gate V14: **{'FAIL' if v14_fail else 'PASS'}**"
        f" ({len(v14)} checagens). Consistência V1–V13 sem FAIL:",
        f"  **{consistency.get('n_fail', 'n/d')}** FAIL /",
        f"  {consistency.get('n_warn', 'n/d')} WARN.",
        f"- Bandas v5: {summary.get('bands')}; confiança:",
        f"  {summary.get('confidence_counts')}; escore médio",
        f"  {num(summary.get('score_mean'), 4)}.",
        "",
        "## Dados e recorte",
        "",
        "| Item | Versão/fonte | Licença | Papel |",
        "|---|---|---|---|",
        "| Hidrografia | ANA/BHO 2017 v2.3, trecho de drenagem 1:250.000 | dados abertos ANA (citar) | base; OSM como fallback/comparação |",
        "| Largura | OSM `waterway=riverbank`, `natural=water`, `water` | ODbL 1.0 © OpenStreetMap contributors | área do polígono ÷ comprimento no trecho |",
        "| DEM | Copernicus DEM GLO-30 Public (2024_1) | COPERNICUS DEM GLO-30 (© DLR/Airbus) | HAND 30 m |",
        "| Máscaras | OSM (água/urbano/estrada/infraestrutura) + linha ANA | ODbL 1.0 | remoção de pixel não-restaurável |",
        "| MapBiomas | não usado nesta build | CC BY 4.0 | declarado como fonte opcional (`--mapbiomas`) |",
        "",
        f"Bacia: {basin['source']}. A rede ANA cobre",
        f"{num(ana['network_length_km'], 0)} km; por ordem: {order_line}.",
        f"Principais rios: {river_line}.",
        "",
        f"O piloto `{pilot['bbox']}` inclui o baixo Taquari, a Forqueta e o",
        "Pardinho. O Pardinho não está no polígono DMI Taquari/Antas; ele entra",
        "como recorte explícito do piloto, e a fração da bacia é reportada como",
        "aproximação do recorte analisado, não como sub-bacia oficial.",
        "",
        "## Método",
        "",
        "1. **Hidrografia**: ANA/BHO 1:250.000 como base. OSM entra como",
        "   fallback (trechos v4 sem linha ANA), para medir largura e para a",
        "   completude. A escala e o erro posicional esperado da ANA são",
        "   declarados no `manifest.json`.",
        "2. **Buffer variável** (Lei 12.651/2012, art. 4º, I): faixa de",
        "   30/50/100/200/500 m conforme a largura do leito; buffer aplicado à",
        "   linha = largura/2 + faixa. Sem largura medida/declarada, fallback",
        "   fixo de 200 m (baseline da v4). O fallback é método, não faixa legal.",
        "3. **HAND**: `z - z(drenagem mais próxima)` no DEM GLO-30, distância",
        "   euclidiana sem roteamento de fluxo. Limiar publicado (5 m) e",
        "   sensibilidade 2/5/10 m. O HAND é recortado com margem de 2 km.",
        "4. **Máscaras**: buffer ∩ HAND ≤ limiar ∩ fora de água/urbano/estrada/",
        "   infraestrutura. A severidade e as frações passam a ser relativas",
        "   aos pixels **restauráveis**, não ao buffer bruto.",
        "5. **Score**: mesmos pesos e bandas percentílicas da v4; o `cost` usa",
        "   a área restaurável (buffer × fração restaurável).",
        "",
        "## Cobertura",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Área da bacia (ANA DMI) | {num(basin['area_km2'], 0)} km² |",
        f"| Rede ANA na bacia | {num(ana['network_length_km'], 0)} km / {ana['n_trechos']} trechos |",
        f"| Piloto | {num(pilot['area_km2'], 0)} km² ({pct(pilot['fraction_of_basin'])} da bacia) |",
        f"| Trechos amostrados | {s['n_reaches']} |",
        f"| Trechos pontuados | {s['n_reaches_scored']} ({pct(s['scored_fraction'])}) |",
        f"| Largura medida | {buf['n_width_measured']} trechos |",
        f"| HAND aplicado | {s['n_reaches_with_hand']} trechos |",
        f"| APP legal média | {pct(legal.get('mean_frac'))} do buffer de 200 m |",
        f"| APP legal mediana | {pct(legal.get('median_frac'))} |",
        f"| Buffer restaurável | {pct(masks.get('frac_restorable'))} |",
        f"| OSM linha ≤{osmc.get('threshold_m')} m | {pct(osmc.get('frac_with_osm_line'))} do comprimento ANA |",
        f"| OSM largura | {pct(osmc.get('frac_with_width'))} do comprimento ANA |",
        "",
        "### Ablação v4 × v5-geometria",
        "",
        "Mesmo trecho, mesma janela S2, mesma data: a única diferença é a",
        "geometria (buffer 200 m da v4 vs buffer variável ∩ HAND ∩ máscaras da",
        "v5). A banda da ablação usa os mesmos cortes percentílicos nos dois",
        "lados para isolar a geometria.",
        "",
        "| Métrica | Valor |",
        "|---|---|",
        f"| Pares | {ab.get('n_pairs')} |",
        f"| Escore médio v4 | {num(ab.get('score', {}).get('mean_v4'), 4)} |",
        f"| Escore médio v5 | {num(ab.get('score', {}).get('mean_v5'), 4)} |",
        f"| Delta médio | {num(ab.get('score', {}).get('mean_delta'), 4)} |",
        f"| Delta mediano | {num(ab.get('score', {}).get('median_delta'), 4)} |",
        f"| v5 maior / menor / igual | {ab.get('score', {}).get('n_v5_higher')} / {ab.get('score', {}).get('n_v5_lower')} / {ab.get('score', {}).get('n_equal')} |",
        f"| Bandas melhoraram / pioraram / iguais | {ab.get('band_counts', {}).get('improved')} / {ab.get('band_counts', {}).get('worsened')} / {ab.get('band_counts', {}).get('same')} |",
        f"| Spearman | {num(rank.get('spearman'), 3)} |",
        f"| Kendall tau-b | {num(rank.get('kendall_tau'), 3)} |",
        f"| Top-{ab.get('top_k')} overlap | {ab.get('top_k_overlap')} |",
        "",
        "Migração de banda:",
        "",
        "| Transição | n |",
        "|---|---|",
    ]
    for k in sorted(band):
        lines.append(f"| {k} | {band[k]} |")
    lines += [
        "",
        "Leitura: a geometria muda o denominador (buffer bruto → restaurável) e",
        "o `cost`; o delta não é ganho de acurácia. Sem campo, a ablação mede",
        "sensibilidade ao recorte, não acerto.",
        "",
        "## Gate V14",
        "",
        "O V14 valida o contrato da geometria: buffer/fallback declarados,",
        "HAND com limiar/resolução/fonte, máscaras, `coverage.json`,",
        "`ablation.json`, APP legal e consistência por trecho",
        "(`n_pixels_buffer`, restaurável, válidos, exclusões e HAND).",
        "",
        "| Status | Checagem |",
        "|---|---|",
    ]
    for c in v14:
        lines.append(f"| {c['status']} | {c['detail']} |")
    lines += [
        "",
        "## v4 intocada",
        "",
        f"A v4 segue com {v4_summary['n_reaches']} trechos, bandas",
        f"`{v4_summary['bands']}`, confiança `{v4_summary['confidence_counts']}`",
        f"e consistência V1–V12 com {v4_consistency.get('n_fail')} FAIL /",
        f"{v4_consistency.get('n_warn')} WARN. O `basins.json` mantém",
        "`latest: v4` e `preview: v5-geometria`; o seletor abre na v4 e mostra",
        "o sufixo `(preview)` na v5.",
        "",
        "## Limitações",
        "",
    ]
    lines += [f"- {item}" for item in coverage.get("limitations", [])]
    lines += [
        "",
        "- **Sem verdade de campo**: cobertura e ablação não são acurácia; a",
        "  alegação máxima é validade convergente, reprodutibilidade e",
        "  robustez.",
        "- **Piloto**: a bacia inteira entra na cobertura da rede ANA, mas o",
        "  HAND/score por trecho é do baixo Taquari + afluentes. Não extrapolar",
        "  o resultado do piloto para a bacia.",
        "- **Largura OSM**: `waterway=riverbank`/`natural=water` cobre parte dos",
        "  trechos; onde falta, o buffer cai no fallback de 200 m e a APP legal",
        "  fica `null` (não mensurável), nunca um chute.",
        "- **HAND euclidiano**: pode superestimar altura em vales com níveis",
        "  diferentes; DEM GLO-30 é DSM (dossel/edificações). Um HAND roteado",
        "  fica para uma fase futura.",
        "- **MapBiomas**: o COG público não estava acessível sem credencial",
        "  nesta build; as máscaras usam OSM/ANA e o `manifest.json` declara a",
        "  ausência. O parâmetro `--mapbiomas` ativa a máscara quando houver",
        "  COG local.",
        "",
        "## Reprodutibilidade",
        "",
        "```bash",
        "# insumos pesados (fora do repo; ver /tmp/orbee-jobs/geometry/prep.py)",
        "python backend/jobs/build_v5_geometry.py \\",
        "  --basin taquari --max-main 64 --max-trib 40 --workers 2 \\",
        "  --out backend/data/basins/taquari/v5-geometria",
        "python backend/jobs/validate_basin.py --basin taquari \\",
        "  --version v5-geometria \\",
        "  --out v2_validation/evidencias/taquari_v5_geometria_validacao.json",
        "python v2_validation/relatorio_v4_v5_geometria.py",
        "```",
        "",
        "Testes:",
        "",
        "```bash",
        "cd backend",
        "python -m pytest tests/test_v5_geometry.py tests/test_build_v5_contract.py -q",
        "python -m pytest tests -q",
        "```",
        "",
        "## Arquivos",
        "",
        "- `backend/app/services/v5_geometry.py` — máscara restaurável, APP",
        "  legal, largura OSM, casamento v4↔v5, ablação e cobertura.",
        "- `backend/jobs/build_v5_geometry.py` — build (sintético e real).",
        "- `backend/jobs/validate_basin.py` — gate V14.",
        "- `backend/tests/test_v5_geometry.py` e",
        "  `backend/tests/test_build_v5_contract.py`.",
        "- `frontend/public/data/basins/taquari/v5-geometria/` — artefatos",
        "  publicados no preview; `basins.json` mantém `latest: v4`.",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"OK: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
