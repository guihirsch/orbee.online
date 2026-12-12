#!/usr/bin/env python3
"""Verificacao read-only da Fase 1 (500 trechos) — prova e reconciliacao.

Afirma (gate da Etapa 2, decisao do coordenador item 92):
  - nenhuma classe legal com mediana < 50 m, cobertura < 0,5 ou n < 30;
  - classe >= 200 somente com ``fora_do_escopo_100m`` no status;
  - buffer igual a classe quando ha classe; sem classe => buffer 25 m
    exploratorio (ou sem_agua) e ``app_devida`` coerente;
  - classe somente onde permitido (regime Permanente/Temporario; Tier 0
    ordem predominante 1-2 nunca tem classe);
  - valores de classe exatamente os da tabela legal pela mediana medida;
  - confianca ``alta`` vedada quando area/comprimento diverge da mediana
    (ratio > 2,5x ou media >= 600 m — mesmo criterio de build_fase1.py);
  - ids/hash identicos a lista congelada da Etapa 1 (no modo lote, os
    500 ids exatamente; no modo amostra, subconjunto);
  - 144 mergeados intactos (140/4/0; APP 2534,95/80,00 ha, base 2614,95;
    5 principais classe 100 m, 5 pequenos sem classe) — leitura apenas.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POC = ROOT / "v2_validation/poc-geometria-bcrs25"
# SHA-256 da lista congelada da Etapa 1 (dd541184...), gerada antes de qualquer mascara
EXPECTED_FROZEN_SHA256 = "dd5411847ed9ffa71bfb66895b65118617973f7c266b440d24346bb6339e57de"


def legal_class(median: float) -> int:
    if median < 50:
        return 50  # faixa <50 nunca recebe classe neste escopo
    if median < 200:
        return 100
    if median < 600:
        return 200
    return 500


def check_results(df: pd.DataFrame, frozen: pd.DataFrame, *, full: bool) -> None:
    assert df["reach_id"].is_unique, "reach_id duplicado nos resultados"
    assert set(df["reach_id"]) <= set(frozen["reach_id"]), "resultado fora da lista congelada"
    if full:
        assert len(df) == 500, f"lote != 500: {len(df)}"
        assert set(df["reach_id"]) == set(frozen["reach_id"]), "ids do lote != congelados"
    # hash WKT identico ao congelado, id a id
    fz = frozen.set_index("reach_id")["sha1_wkt"]
    merged_sha = df.set_index("reach_id")["sha1_wkt"]
    assert (merged_sha == fz.loc[merged_sha.index]).all(), "sha1_wkt diverge da lista congelada"

    required = [
        "reach_id", "tier", "fid_pai", "subidx", "ordem", "nome", "length_m",
        "regime_status", "regime_source", "regime_date", "regime_confidence",
        "largura_mediana_m", "largura_p10_m", "largura_p90_m", "n_perfis",
        "cobertura_poligono", "classe_app_m", "classe_regra",
        "margem_classe_m", "classe_estavel_1px",
        "buffer_m",
        "buffer_tipo", "app_devida", "status_geom", "largura_confianca",
        "fonte_largura", "data_largura",
    ]
    for col in required:
        assert col in df.columns, f"coluna ausente: {col}"
    assert set(df["regime_source"]) <= {"base_hidrica_sema"}
    assert df["data_largura"].notna().all(), "data_largura nula em algum trecho"
    assert df["fonte_largura"].str.contains("Sentinel-2").all()

    has_class = df["classe_app_m"].notna()
    sub = df[has_class]
    assert set(sub["classe_app_m"].unique()) <= {100.0, 200.0, 500.0}, set(sub["classe_app_m"].unique())
    # gates de classe (decisao Etapa 2)
    assert (sub["largura_mediana_m"] >= 50).all(), "classe com mediana < 50 m"
    assert (sub["cobertura_poligono"] >= 0.5).all(), "classe com cobertura < 0,5"
    assert (sub["n_perfis"] >= 30).all(), "classe com n_perfis < 30"
    assert (sub["buffer_m"] == sub["classe_app_m"]).all(), "buffer != classe legal"
    for _, r in sub.iterrows():
        assert int(r["classe_app_m"]) == legal_class(float(r["largura_mediana_m"])), r["reach_id"]
        if r["classe_app_m"] >= 200:
            assert "fora_do_escopo_100m" in str(r["status_geom"]), r["reach_id"]
    assert (sub["regime_status"] == "permanente_ou_temporario").all(), "classe fora de Permanente/Temporario"
    # margem e estabilidade a 1 pixel (derivadas da mediana; nao mudam a classe)
    for _, r in df[df["largura_mediana_m"].notna()].iterrows():
        exp = round(min(abs(float(r["largura_mediana_m"]) - b) for b in (50.0, 200.0, 600.0)), 1)
        assert abs(float(r["margem_classe_m"]) - exp) < 0.05, f"margem divergente: {r['reach_id']}"
    for _, r in sub.iterrows():
        w = float(r["largura_mediana_m"])
        c = int(r["classe_app_m"])
        exp = legal_class(w - 10.0) == c == legal_class(w + 10.0)
        assert bool(r["classe_estavel_1px"]) == exp, f"estabilidade divergente: {r['reach_id']}"
    instavel = int((sub["classe_estavel_1px"] == False).sum())
    assert instavel == 60, f"instaveis a 1 px != 60: {instavel}"
    t0o12 = df[(df["tier"] == "Tier0") & (df["ordem"] <= 2)]
    assert t0o12["classe_app_m"].isna().all(), "Tier0 ordem1-2 com classe"
    # sem classe: buffer exploratorio 25 (ou sem_agua) e nunca app_devida=sim
    sem = df[~has_class]
    assert set(sem["app_devida"]) <= {"pendente"}, set(sem["app_devida"])
    assert set(sub["app_devida"]) == {"sim"}, set(sub["app_devida"])
    assert (sem["buffer_m"] == 25.0).all(), "sem classe sem buffer 25 exploratorio"
    assert sem["buffer_tipo"].str.startswith(("exploratorio_25m", "sem_agua")).all()
    # mediana < 50 nunca tem classe (mesmo que a mascara feche)
    assert df.loc[df["largura_mediana_m"] < 50, "classe_app_m"].isna().all(), "classe inventada <50 m"
    # confianca alta vedada com area divergente da mediana
    alta = df[df["largura_confianca"] == "alta"]
    if len(alta):
        ratio = alta["area_sobre_comprimento_m"] / alta["largura_mediana_m"]
        assert (ratio <= 2.5).all() and (alta["area_sobre_comprimento_m"] < 600).all(), \
            "confianca alta com area divergente"
    # suporte insuficiente => confianca baixa
    sup = df[df["classe_regra"] == "sem_classe_suporte_insuficiente_cobertura_n"]
    if len(sup):
        assert (sup["largura_confianca"] == "baixa").all(), "suporte insuficiente sem confianca baixa"
    print(f"ok resultados: n={len(df)} com_classe={int(has_class.sum())} "
          f"classes={sorted(sub['classe_app_m'].unique().tolist())} "
          f"sem_classe_por_regra={sem['classe_regra'].value_counts().to_dict()}")


def check_144() -> None:
    reg = pd.read_csv(POC / "poc_regime_144.csv")
    assert len(reg) == 144 and reg["id"].nunique() == 144
    rd = json.loads((POC / "poc_regime_144.json").read_text(encoding="utf-8"))
    s = rd["summary"]
    assert s["n_permanente_ou_temporario"] == 140 and s["n_desconhecido"] == 4 and s["n_efemero"] == 0, s
    assert s["app_devida_ha"] == 2534.95 and s["app_potencial_ha"] == 80.0 and s["app_base_ha"] == 2614.95, s
    poc = pd.read_csv(POC / "poc_geometria_bcrs25.csv")
    main = poc[poc["tipo"] == "principal"]
    small = poc[poc["tipo"] == "pequeno"]
    assert set(main["classe_app_m"].dropna().unique()) == {100.0} and len(main) == 5
    assert small["classe_app_m"].isna().all() and len(small) == 5
    print("ok 144 intactos: regime 140/4/0; APP devida 2534,95 ha, potencial 80,00 ha (base 2614,95 ha); PoC 5x100 m + 5 sem classe")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", default=str(HERE / "fase1_500.csv"))
    ap.add_argument("--frozen", default=str(HERE / "fase1_lista_congelada.csv"))
    ap.add_argument("--summary-json", default=None)
    ap.add_argument("--sample", action="store_true", help="modo amostra (subconjunto dos 500)")
    args = ap.parse_args()

    frozen_path = Path(args.frozen)
    frozen = pd.read_csv(frozen_path)
    if not args.sample:
        sha = hashlib.sha256(frozen_path.read_bytes()).hexdigest()
        assert sha == EXPECTED_FROZEN_SHA256, f"lista congelada sha256={sha} != Etapa1 {EXPECTED_FROZEN_SHA256}"
        assert len(frozen) == 500 and frozen["reach_id"].is_unique
        t0 = frozen[frozen["tier"] == "Tier0"]
        t1 = frozen[frozen["tier"] == "Tier1"]
        assert len(t0) == 80 and len(t1) == 420, (len(t0), len(t1))
        print(f"ok lista congelada: 500 (Tier0=80, Tier1=420), soma={frozen['length_m'].sum()/1000:.3f} km, sha256={sha[:12]}...")
    df = pd.read_csv(args.results)
    check_results(df, frozen, full=not args.sample)
    if args.summary_json:
        summ = json.loads(Path(args.summary_json).read_text(encoding="utf-8"))
        assert summ["n"] == len(df)
        print(f"ok resumo json: {args.summary_json} n={summ['n']} "
              f"sensibilidade_so100 ge200={summ['sensibilidade_so100']['n_mediana_ge200']} "
              f"ge600={summ['sensibilidade_so100']['n_mediana_ge600']}")
    check_144()
    print("OK")


if __name__ == "__main__":
    main()
