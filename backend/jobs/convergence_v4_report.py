"""Relatório Markdown da convergência da v4 (ticket #17)."""

from __future__ import annotations

from typing import Any, Mapping, Sequence


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f"{number:.{digits}f}"


def _pct(value: Any, digits: int = 1) -> str:
    if value is None:
        return "—"
    return f"{100 * float(value):.{digits}f}%"


def _ci(bounds: Sequence[Any]) -> str:
    if not bounds or len(bounds) != 2:
        return "—"
    return f"[{_fmt(bounds[0])}, {_fmt(bounds[1])}]"


def _binary_rows(artifact: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
    return [
        (name, report)
        for name, report in artifact["references"].items()
        if report["type"] == "binary"
    ]


def _continuous_rows(
    artifact: Mapping[str, Any],
) -> list[tuple[str, Mapping[str, Any]]]:
    return [
        (name, report)
        for name, report in artifact["references"].items()
        if report["type"] == "continuous"
    ]


def _cm(report: Mapping[str, Any]) -> Mapping[str, int]:
    return report["confusion_matrix"]


def _recall(report: Mapping[str, Any]) -> float:
    cm = _cm(report)
    denom = cm["tp"] + cm["fn"]
    return cm["tp"] / denom if denom else 0.0


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    lines = [
        "| " + " | ".join(headers) + " |",
        "|" + "|".join("---" for _ in headers) + "|",
    ]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def _source_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for source in artifact["sources"]:
        limitation = " ".join(source.get("limitations", []))
        if len(limitation) > 160:
            limitation = limitation[:157] + "…"
        rows.append(
            [
                source.get("name"),
                source.get("product"),
                source.get("status"),
                source.get("n"),
                source.get("license"),
                limitation,
            ]
        )
    return _table(
        ["Fonte", "Produto", "Status", "n", "Licença", "Limitação principal"],
        rows,
    )


def _band_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for band, data in artifact["band_summary"].items():
        rows.append(
            [
                band,
                data["n"],
                _pct(data["mapbiomas_forest_land_mean"]),
                _pct(data["mapbiomas_agro_land_mean"]),
                _pct(data["mapbiomas_transition_mean"]),
                _pct(data["hansen_loss_2023_24_mean"]),
                _fmt(data["alerts_per_reach_mean"], 2),
            ]
        )
    return _table(
        [
            "Banda",
            "n",
            "Floresta (terra)",
            "Agro/silvi (terra)",
            "Transição 23→25",
            "Hansen 23/24",
            "Alertas/trecho",
        ],
        rows,
    )


def _binary_table(
    artifact: Mapping[str, Any], names: Sequence[str] | None = None
) -> str:
    rows = []
    for name, report in _binary_rows(artifact):
        if names is not None and name not in names:
            continue
        cm = _cm(report)
        rows.append(
            [
                name,
                report["n"],
                cm["tp"],
                cm["fp"],
                cm["tn"],
                cm["fn"],
                _fmt(report["iou"]["estimate"]),
                _ci(report["iou"]["ci"]),
                _fmt(report["precision"]["estimate"]),
                _fmt(_recall(report)),
            ]
        )
    return _table(
        [
            "Referência",
            "n",
            "tp",
            "fp",
            "tn",
            "fn",
            "IoU",
            "IC95% IoU",
            "Precisão",
            "Recall",
        ],
        rows,
    )


def _continuous_table(
    artifact: Mapping[str, Any], names: Sequence[str] | None = None
) -> str:
    rows = []
    for name, report in _continuous_rows(artifact):
        if names is not None and name not in names:
            continue
        rank = report["rank"]
        boot = report["bootstrap"]["spearman"]
        rows.append(
            [
                name,
                report["n"],
                report.get("direction", 1),
                _fmt(rank["spearman"]),
                _ci(boot["ci"]),
                _fmt(rank["kendall_tau"]),
                _fmt(rank["top_k_overlap"]),
                rank["top_k"],
            ]
        )
    return _table(
        [
            "Referência contínua",
            "n",
            "direction",
            "Spearman",
            "IC95%",
            "tau-b",
            "top-k",
            "k",
        ],
        rows,
    )


def _alert_tables(artifact: Mapping[str, Any]) -> str:
    rows = []
    for band, stats in artifact["alert_precision_by_band"].items():
        rows.append(
            [
                band,
                stats["n_predicted"],
                stats["n_positive"],
                stats["tp"],
                stats["fp"],
                _fmt(stats["precision"]),
            ]
        )
    precision_table = _table(
        [
            "Banda prevista",
            "n previsto",
            "n positivo (alerta)",
            "tp",
            "fp",
            "Precisão",
        ],
        rows,
    )

    scale_rows = []
    for item in artifact["alert_scale_sensitivity"]:
        scale_rows.append(
            [
                f"{item['radius_m']} m",
                item["n_positive"],
                item["n_predicted"],
                item["tp"],
                item["fp"],
                _fmt(item["precision"]),
            ]
        )
    scale_table = _table(
        ["Raio do buffer", "n positivo", "n previsto", "tp", "fp", "Precisão"],
        scale_rows,
    )
    return precision_table + "\n\n" + scale_table


def _car_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for block_id, block in sorted(artifact["car"]["by_block"].items()):
        rows.append(
            [
                block_id,
                block["status"],
                block["n_properties"],
                _fmt(block["coverage_frac"]),
                _fmt(block.get("car_area_ha"), 1),
                f"k≥{block['k_min']}",
            ]
        )
    return _table(
        [
            "Bloco",
            "Status",
            "n imóveis",
            "Cobertura",
            "Área CAR (ha)",
            "Regra",
        ],
        rows,
    )


def _osm_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for block in artifact["per_block"]:
        osm = block.get("osm", {})
        types = ", ".join(
            f"{key} ({value})"
            for key, value in (osm.get("landuse_types") or {}).items()
        )
        rows.append(
            [
                block["block_id"],
                block["n_reaches"],
                osm.get("n_landuse", 0),
                osm.get("n_reaches_with_landuse", 0),
                types or "—",
            ]
        )
    return _table(
        ["Bloco", "n trechos", "n landuse", "trechos com landuse", "Tipos"],
        rows,
    )


def _block_sensitivity_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for name, values in artifact["block_sensitivity"].items():
        for item in values:
            rows.append(
                [
                    name,
                    f"{item['block_size_m']:.0f} m",
                    _fmt(item["estimate"]),
                    _ci(item["ci"]),
                    item["n_blocks"],
                    item["n_units"],
                ]
            )
    return _table(
        ["Métrica", "Bloco", "Estimativa", "IC95%", "n blocos", "n trechos"],
        rows,
    )


def _per_block_metrics_table(artifact: Mapping[str, Any]) -> str:
    rows = []
    for block in artifact["per_block"]:
        metrics = block.get("metrics", {})
        rows.append(
            [
                block["block_id"],
                block["n_reaches"],
                _fmt(block["mapbiomas"].get("forest_land_mean")),
                _fmt(block["mapbiomas"].get("agro_land_mean")),
                _fmt(block["mapbiomas"].get("transition_mean")),
                _fmt(block["hansen"].get("loss_2023_24_mean")),
                _fmt(block["car"].get("coverage_frac")),
                _fmt(
                    metrics.get("alertas_mapbiomas", {}).get("iou")
                ),
            ]
        )
    return _table(
        [
            "Bloco",
            "n",
            "Floresta",
            "Agro/silvi",
            "Transição",
            "Hansen",
            "CAR",
            "IoU alerta",
        ],
        rows,
    )


def build_report(
    artifact: Mapping[str, Any],
    *,
    reaches: Sequence[Mapping[str, Any]],
    alerts: Mapping[str, Any],
    osm: Mapping[str, Any],
    mapbiomas: Mapping[str, Any],
    car_meta: Mapping[str, Any],
    branch: str = "",
    commit: str = "",
) -> str:
    design = artifact["design"]
    refs = artifact["references"]
    binary = _binary_rows(artifact)
    continuous = _continuous_rows(artifact)

    lines: list[str] = []
    lines.append("# Convergência da v4 — validade convergente, não acurácia")
    lines.append("")
    lines.append(
        "**Ticket:** #17 · **Spec pai:** #15 · "
        f"**Data da análise:** {artifact['analysis_date']} · "
        f"**Branch:** `{branch or 'guihirsch/t17-convergencia-v4'}` · "
        f"**Commit:** `{commit or 'a preencher'}`"
    )
    lines.append("")
    lines.append(
        "**Artefato:** `v2_validation/convergencia_v4.json` · "
        "**Figura:** `v2_validation/evidencias/convergencia_v4.png` · "
        "**Harness:** `backend/app/services/convergence.py` (#16)"
    )
    lines.append("")
    lines.append(
        "Este documento confronta o ranking **congelado** da v4 com mapas "
        "independentes. Ele **não altera** score, banda, geometria ou dado "
        "v1–v4. Sem verdade de campo, o resultado é **validade convergente**, "
        "não acurácia: a frase permitida é “concorda com X em Y”, nunca "
        "“acerta Y%”."
    )
    lines.append("")
    # Resumo executivo com os números que o leitor precisa ver primeiro.
    mb = refs.get("mapbiomas_agro_intenso", {})
    mb_tr = refs.get("mapbiomas_transicao", {})
    alert = refs.get("alertas_mapbiomas", {})
    hansen = refs.get("hansen_perda", {})
    hansen_bin = refs.get("hansen_perda_bin", {})
    alert_scale = {
        item["radius_m"]: item for item in artifact["alert_scale_sensitivity"]
    }
    car_values = [
        block["car"].get("coverage_frac")
        for block in artifact["per_block"]
        if block["car"].get("coverage_frac") is not None
    ]
    lines.append("## Resumo executivo")
    lines.append("")
    if mb:
        lines.append(
            f"- **MapBiomas (classe):** IoU {_fmt(mb['iou']['estimate'])} "
            f"({_ci(mb['iou']['ci'])}); precisão de Urgente/Alta "
            f"{_fmt(mb['precision']['estimate'])}; n={mb['n']}."
        )
    if mb_tr:
        lines.append(
            f"- **MapBiomas (transição 2023→2025):** IoU "
            f"{_fmt(mb_tr['iou']['estimate'])} "
            f"({_ci(mb_tr['iou']['ci'])}); n={mb_tr['n']}."
        )
    if alert:
        lines.append(
            f"- **Alertas (buffer 200 m):** precisão "
            f"{_fmt(alert['precision']['estimate'])} "
            f"(tp {alert['precision']['tp']}/"
            f"{alert['precision']['n_predicted']}); n={alert['n']}."
        )
        if 1000 in alert_scale:
            lines.append(
                f"- **Alertas (1 km, sensibilidade):** precisão "
                f"{_fmt(alert_scale[1000]['precision'])}; "
                "o alvo muda com o raio."
            )
    if hansen:
        lines.append(
            f"- **Hansen/GFW:** Spearman {_fmt(hansen['rank']['spearman'])} "
            f"({_ci(hansen['bootstrap']['spearman']['ci'])}); "
            f"IoU binário {_fmt(hansen_bin.get('iou', {}).get('estimate'))}."
        )
    if car_values:
        lines.append(
            f"- **CAR agregado:** cobertura por bloco "
            f"{_pct(min(car_values))}–{_pct(max(car_values))}, "
            f"k≥{design['car_k_min']}; a camada pública é de imóveis, "
            "não de APP declarada."
        )
    lines.append(
        "- **SOS:** não usada sem autorização; **GLAD/RADD:** indisponíveis "
        "sem chave do GFW. **OSM:** só contexto. **Score da v4:** inalterado."
    )
    lines.append("")
    lines.append("## Desenho")
    lines.append("")
    lines.append(
        _table(
            ["Item", "Valor"],
            [
                ["Unidade primária", "trecho da v4 (144)"],
                ["Buffer", "200 m (o mesmo do build v4)"],
                [
                    "Blocos espaciais",
                    f"{design['n_blocks']} blocos de 5 km com "
                    "`reference_lat=-30.0` fixo; a doc do #16 registra 15 "
                    "com a mediana da entrada",
                ],
                ["Sensibilidade de bloco", "2,5 km / 5 km / 10 km"],
                ["Seed / draws", f"{design['seed']} / {design['draws']}"],
                ["IC", f"{design['ci_level']:.0%} percentílico"],
                ["Latitude de referência", str(design["reference_lat"])],
                ["Bandas positivas", ", ".join(design["positive_bands"])],
                ["Top-k", str(design["top_k"])],
                ["MapBiomas", "Coleção 11, 2023 e 2025 (30 m)"],
                [
                    "Alertas",
                    f"MapBiomas Alerta {design['alert_window'][0]}.."
                    f"{design['alert_window'][1]}",
                ],
                ["Hansen/GFW", "GFC-2024-v1.12, lossyear 2023/2024"],
                ["CAR", f"WFS SICAR RS agregado por bloco, k≥{design['car_k_min']}"],
                ["OSM", "landuse como contexto (Overpass)"],
                ["SOS", "não usada (sem autorização)"],
                ["GLAD/RADD", "não usados (sem chave/footprint)"],
            ],
        )
    )
    lines.append("")
    lines.append("## Fontes usadas, recusadas e limitações")
    lines.append("")
    lines.append(_source_table(artifact))
    lines.append("")
    lines.append(
        "Na tabela, `n` é o número de **trechos avaliados** com a fonte; "
        "contagens de alertas e de imóveis aparecem nas seções 2 e 5. O "
        "detalhamento por fonte fica em `sources` no JSON. Dados brutos de "
        "CAR/OSM/alerta não são versionados; o artefato publica apenas "
        "agregados e métricas."
    )
    lines.append("")
    lines.append("## Resultados")
    lines.append("")
    lines.append("### 1. MapBiomas (classe e transição)")
    lines.append("")
    lines.append(
        "A tabela por banda mostra a composição média do buffer entre pixels "
        "de **terra** (água e nodata fora do denominador). A transição é a "
        "fração de pixels de terra que eram floresta em 2023 e viraram "
        "não-floresta em 2025, com núcleo 3×3 para reduzir ruído de borda."
    )
    lines.append("")
    lines.append(_band_table(artifact))
    lines.append("")
    lines.append(
        "Métricas de conjunto (Urgente+Alta como predito):"
    )
    lines.append("")
    lines.append(
        _binary_table(
            artifact, ["mapbiomas_agro_intenso", "mapbiomas_transicao"]
        )
    )
    lines.append("")
    lines.append(
        _continuous_table(artifact, ["mapbiomas_floresta", "mapbiomas_perda"])
    )
    lines.append("")
    lines.append(
        "O binário de classe usa **agro/silvicultura ≥ 85% da terra** "
        "(terço superior; limiar definido no código antes do cálculo final) "
        "para evitar o caso degenerado “todo trecho é não-floresta”. A "
        "fração contínua de floresta é publicada com `direction=-1`."
    )
    lines.append("")
    lines.append(
        "O IoU de MapBiomas é baixo e a classe é quase degenerada na bacia "
        "(a maior parte da terra é agro/silvicultura). A referência de "
        "**transição** é mais informativa, mas ainda tem IoU modesto. Isso é "
        "um resultado, não um erro a corrigir: a v4 mede dano/regeneração "
        "ripária, não conversão de cobertura."
    )
    lines.append("")
    lines.append("### 2. Alertas (MapBiomas Alerta)")
    lines.append("")
    lines.append(
        f"Foram encontrados **{alerts.get('n_alerts_bbox', 0)}** alertas no "
        f"recorte e janela; **{sum(1 for v in alerts.get('codes_by_reach_200m', {}).values() if v)}** "
        "trechos têm ao menos um alerta dentro do buffer de 200 m. A tabela "
        "mede precisão de Urgente/Alta contra alerta — alerta é positivo "
        "enviesado, não verdade completa. O recall da tabela é apenas "
        "descritivo; a métrica-alvo é a precisão."
    )
    lines.append("")
    lines.append(_binary_table(artifact, ["alertas_mapbiomas"]))
    lines.append("")
    lines.append(_alert_tables(artifact))
    lines.append("")
    lines.append(
        "A precisão é muito baixa no buffer de 200 m e cresce com o raio: "
        "alertas de desmatamento não são específicos de APP ripária e muitos "
        "polígonos ficam fora da faixa. O resultado não deve ser lido como "
        "“a v4 erra 95%”: é uma discordância entre alvos (dano ripário vs "
        "desmatamento detectado), com n pequeno."
    )
    lines.append("")
    lines.append("### 3. Hansen/GFW")
    lines.append("")
    lines.append(
        "A perda Hansen é a fração do buffer com `lossyear` 2023/2024. O rank "
        "usa a fração contínua; o binário usa perda ≥ 1% do buffer."
    )
    lines.append("")
    lines.append(_continuous_table(artifact, ["hansen_perda"]))
    lines.append("")
    lines.append(_binary_table(artifact, ["hansen_perda_bin"]))
    lines.append("")
    lines.append(
        "Hansen mostra a convergência mais clara entre as referências "
        "(Spearman positivo, IC cruzando zero no limite), mas ainda fraca. "
        "A perda de dossel não é degradação fina nem dano de enchente."
    )
    lines.append("")
    lines.append("### 4. SOS Mata Atlântica, GLAD e RADD")
    lines.append("")
    lines.append(
        "**SOS Mata Atlântica:** não usada. O inventário (#16) registra que "
        "não há licença aberta explícita e que a política do spec #15 é pedir "
        "autorização antes de usar ou publicar derivados. Nenhuma camada, "
        "geometria ou métrica SOS foi baixada; Hansen/GFW e MapBiomas cobrem "
        "a referência de perda."
    )
    lines.append("")
    lines.append(
        "**GLAD/RADD:** não usados. A API do Global Forest Watch respondeu "
        "403 por falta de chave; o footprint regional também não foi "
        "confirmado. Registrado como ausência, não como zero."
    )
    lines.append("")
    lines.append("### 5. CAR/SICAR (agregado)")
    lines.append("")
    lines.append(
        f"A camada pública `sicar:sicar_imoveis_rs` tem "
        f"**{car_meta.get('n_features', 0)}** imóveis no recorte. A "
        "sobreposição é calculada por bloco de 5 km; blocos com menos de "
        f"{design['car_k_min']} imóveis são suprimidos. O artefato **não** "
        "publica código, titular, limite ou atributo de imóvel."
    )
    lines.append("")
    lines.append(_car_table(artifact))
    lines.append("")
    lines.append(
        _continuous_table(artifact, ["car_cobertura_bloco"])
    )
    lines.append("")
    lines.append(_binary_table(artifact, ["car_cobertura_alta"]))
    lines.append("")
    lines.append(
        "A camada usada é de **imóveis rurais**, não de APP declarada; a "
        "cobertura é um proxy de presença fundiária, não diagnóstico de APP. "
        "O CAR é autodeclarado e incompleto. A referência CAR é exploratória "
        "e não entra como verdade."
    )
    lines.append("")
    lines.append("### 6. OSM `landuse` (contexto)")
    lines.append("")
    lines.append(
        "OSM entra apenas como contexto de uso/acesso; não é verdade "
        "ecológica nem APP legal. A tabela mostra contagem de polígonos "
        "`landuse` por bloco e trechos com interseção no buffer de 200 m."
    )
    lines.append("")
    lines.append(_osm_table(artifact))
    lines.append("")
    lines.append(
        f"OSM: {osm.get('n_elements', 0)} elementos, "
        f"{osm.get('n_polygons', 0)} polígonos válidos; "
        f"{sum(1 for v in osm.get('reaches', {}).values() if v.get('n_landuse'))} "
        "trechos com landuse no buffer. A completude rural é esparsa."
    )
    lines.append("")
    lines.append("## Métricas por bloco")
    lines.append("")
    lines.append(_per_block_metrics_table(artifact))
    lines.append("")
    lines.append(
        "Blocos sem positivo previsto **e** sem referência positiva têm IoU "
        "1,0 por convenção do harness (união vazia); isso não é evidência de "
        "concordância. A estimativa primária é o bootstrap por bloco, não a "
        "média dos blocos."
    )
    lines.append("")
    lines.append("## Sensibilidade ao tamanho do bloco")
    lines.append("")
    lines.append(_block_sensitivity_table(artifact))
    lines.append("")
    lines.append("## Limitações")
    lines.append("")
    for item in artifact["limitations"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## Reprodução")
    lines.append("")
    lines.append("```bash")
    lines.append("# com rede (cache em /tmp/orbee-jobs/convergence)")
    lines.append(
        "python backend/jobs/convergence_v4.py \\\n"
        "  --reaches backend/data/basins/taquari/v4/reaches.geojson \\\n"
        "  --out v2_validation/convergencia_v4.json \\\n"
        "  --report docs/v5/06-convergencia-v4.md \\\n"
        "  --figure v2_validation/evidencias/convergencia_v4.png"
    )
    lines.append("")
    lines.append("# sem rede, usando o cache já baixado")
    lines.append(
        "python backend/jobs/convergence_v4.py --offline \\\n"
        "  --reaches backend/data/basins/taquari/v4/reaches.geojson \\\n"
        "  --out v2_validation/convergencia_v4.json"
    )
    lines.append("")
    lines.append("cd backend && python -m pytest tests -q")
    lines.append("```")
    lines.append("")
    lines.append("## Atribuições")
    lines.append("")
    lines.append(
        "- **MapBiomas:** “Projeto MapBiomas – Coleção 11 do Mapeamento "
        "Anual de Cobertura e Uso da Terra do Brasil”, CC BY 4.0, acessado "
        f"em {artifact['analysis_date']}."
    )
    lines.append(
        "- **MapBiomas Alerta:** alertas publicados; usados apenas como "
        "métricas agregadas, sem redistribuição de geometria."
    )
    lines.append(
        "- **Hansen/GFW:** Hansen et al., Global Forest Change "
        "GFC-2024-v1.12, CC BY 4.0."
    )
    lines.append(
        "- **CAR/SICAR:** dado público com restrições de privacidade "
        "(LGPD); usado localmente e publicado apenas agregado por bloco."
    )
    lines.append(
        "- **OpenStreetMap:** © OpenStreetMap contributors, ODbL 1.0; "
        "usado só como contexto."
    )
    lines.append("")
    lines.append("## O que é validade convergente (nota para a UI/metodologia)")
    lines.append("")
    lines.append(
        "**Validade convergente** significa que o ranking da v4 concorda, "
        "em maior ou menor grau, com mapas independentes (MapBiomas, alertas, "
        "Hansen/GFW, CAR agregado) e que essa concordância é estável sob "
        "blocos espaciais e bootstrap. Ela **não** mede acurácia: os mapas de "
        "referência têm seus próprios erros, vieses e datas, e nenhum deles "
        "é verdade de campo. Acurácia (precisão/recall contra verdade) só "
        "depois do protocolo de campo pré-registrado (`01-protocolo-campo.md`)."
    )
    lines.append("")
    lines.append(
        "A frase pública correta é: “a v4 concorda com MapBiomas/Hansen em "
        "X” ou “não converge com alertas no buffer de 200 m”, sempre com n, "
        "IC e limitações. A frase proibida é “a v4 acerta Y%”."
    )
    lines.append("")
    return "\n".join(lines)
