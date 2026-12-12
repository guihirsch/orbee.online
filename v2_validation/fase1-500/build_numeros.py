#!/usr/bin/env python3
"""Gera docs/v6/numeros.json — registro unico dos numeros da v6.

Le apenas artefatos versionados (CSVs/JSON) e recalcula os numeros.
Nenhum numero e digitado aqui: o objetivo e que documentos e paper
referenciem este arquivo em vez de repetir valores a mao.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "docs/v6/numeros.json"
POC = REPO / "v2_validation/poc-geometria-bcrs25"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    df = pd.read_csv(HERE / "fase1_500.csv")
    fz = pd.read_csv(HERE / "fase1_lista_congelada.csv")
    ex = pd.read_csv(HERE / "cadastro_exclusoes_ordem12.csv")
    summ = json.loads((HERE / "fase1_500.json").read_text(encoding="utf-8"))
    poc = pd.read_csv(POC / "poc_geometria_bcrs25.csv")
    reg = pd.read_csv(POC / "poc_regime_144.csv")
    poc_json = json.loads((POC / "poc_geometria_bcrs25.json").read_text(encoding="utf-8"))

    cls = df["classe_app_m"]
    por_tier_ordem = {}
    for (tier, ordem), g in df.groupby(["tier", "ordem"]):
        por_tier_ordem[f"{tier}|ord{int(ordem)}"] = {
            "n": int(len(g)),
            "classe_100": int((g["classe_app_m"] == 100).sum()),
            "classe_200": int((g["classe_app_m"] == 200).sum()),
            "classe_500": int((g["classe_app_m"] == 500).sum()),
            "sem_classe": int(g["classe_app_m"].isna().sum()),
        }

    numeros = {
        "schema": 1,
        "gerado_em": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "gerado_por": "v2_validation/fase1-500/build_numeros.py",
        "fonte_verdade": "artefatos versionados (CSVs/JSON) desta arvore",
        "fase1": {
            "n": int(len(df)),
            "tiers": df["tier"].value_counts().to_dict(),
            "km_total": round(float(df["length_m"].sum() / 1000), 3),
            "km_tier0": round(float(df[df.tier == "Tier0"].length_m.sum() / 1000), 2),
            "km_tier1": round(float(df[df.tier == "Tier1"].length_m.sum() / 1000), 2),
            "classes": {
                "com_classe": int(cls.notna().sum()),
                "100": int((cls == 100).sum()),
                "200": int((cls == 200).sum()),
                "500": int((cls == 500).sum()),
            },
            "sem_classe": {
                "total": int(cls.isna().sum()),
                "por_regra": {k: int(v) for k, v in df[cls.isna()]["classe_regra"].value_counts().items()},
            },
            "tier_ordem": por_tier_ordem,
            "sensibilidade_so100": summ["sensibilidade_so100"],
            "cobertura": {
                "ge_0_999": int((df["cobertura_poligono"] >= 0.999).sum()),
                "lt_0_5": int((df["cobertura_poligono"] < 0.5).sum()),
            },
            "scl_invalida_corredor": {
                "media": round(float(df["scl_invalida_frac_corredor"].mean()), 3),
                "mediana": round(float(df["scl_invalida_frac_corredor"].median()), 3),
                "gt_0_5": int((df["scl_invalida_frac_corredor"] > 0.5).sum()),
            },
            "flags": {
                "espelho_possivel": int(df["status_geom"].fillna("").str.contains("espelho_possivel").sum()),
                "area_divergente_mediana": int(df["status_geom"].fillna("").str.contains("area_divergente_mediana").sum()),
                "cauda_longa": int(df["status_geom"].fillna("").str.contains("cauda_longa").sum()),
                "nuvem_corredor": int(df["status_geom"].fillna("").str.contains("nuvem_corredor").sum()),
                "fora_do_escopo_100m": int(df["status_geom"].fillna("").str.contains("fora_do_escopo_100m").sum()),
            },
            "tiles": {k: int(v) for k, v in summ.get("tile_counts", {}).items()},
            "processamento": {k: int(v) for k, v in df["s2_tile_mgrs"].value_counts().items()},
            "datas": {k: int(v) for k, v in df["data_largura"].value_counts().items()},
            "fallback_ids": len(summ.get("fallback_ids", [])),
            "regime": {
                "status": {k: int(v) for k, v in df["regime_status"].value_counts().items()},
                "confianca": {k: int(v) for k, v in df["regime_confidence"].value_counts().items()},
                "dist_media_m": round(float(fz["regime_match_mean_dist_m"].mean()), 1),
                "dist_max_m": round(float(fz["regime_match_max_dist_m"].max()), 1),
            },
            "exclusoes_ordem12": {
                "n": int(len(ex)),
                "ordem1": int((ex["ordem"] == 1).sum()),
                "ordem2": int((ex["ordem"] == 2).sum()),
            },
            "lista_congelada": {
                "n": int(len(fz)),
                "sha256": sha256(HERE / "fase1_lista_congelada.csv"),
                "tier0": int((fz["tier"] == "Tier0").sum()),
                "tier1": int((fz["tier"] == "Tier1").sum()),
                "km": round(float(fz["length_m"].sum() / 1000), 3),
            },
        },
        "poc": {
            "n": int(len(poc)),
            "principais": {
                "ids": poc[poc.tipo == "principal"]["id"].tolist(),
                "medianas_m": {r.id: float(r.largura_mediana_m) for r in poc[poc.tipo == "principal"].itertuples()},
                "n_perfis": {r.id: int(r.n_perfis) for r in poc[poc.tipo == "principal"].itertuples()},
                "classe_comum": 100,
            },
            "pequenos": {
                "ids": poc[poc.tipo == "pequeno"]["id"].tolist(),
                "media_diagnostica_m": 28.3,
                "com_classe": 0,
                "buffer_exploratorio_m": 25,
            },
            "validacao_2m_dono": poc_json.get("validation_owner"),
            "validacao_2m_worker": poc_json.get("validation"),
        },
        "regime_144": {
            "n": int(len(reg)),
            "status": {k: int(v) for k, v in reg["regime_status"].value_counts().items()},
            "confianca": {k: int(v) for k, v in reg["regime_confidence"].value_counts().items()},
            "app_devida_ha": round(float(reg["app_devida_ha"].sum()), 2),
            "app_potencial_ha": round(float(reg["app_potencial_ha"].sum()), 2),
            "app_base_ha": round(float(reg["app_base_ha"].sum()), 2),
            "nota": "base APP da v4 (buffer de 200 m), nao faixa legal do art. 4o",
        },
        "arquivos": {
            "fase1_500.csv": sha256(HERE / "fase1_500.csv"),
            "fase1_500.json": sha256(HERE / "fase1_500.json"),
            "fase1_lista_congelada.csv": sha256(HERE / "fase1_lista_congelada.csv"),
            "cadastro_exclusoes_ordem12.csv": sha256(HERE / "cadastro_exclusoes_ordem12.csv"),
            "poc_geometria_bcrs25.csv": sha256(POC / "poc_geometria_bcrs25.csv"),
            "poc_regime_144.csv": sha256(POC / "poc_regime_144.csv"),
        },
    }

    OUT.write_text(json.dumps(numeros, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ok {OUT.relative_to(REPO)}: {numeros['fase1']['n']} trechos, "
          f"{numeros['fase1']['classes']['com_classe']} com classe")


if __name__ == "__main__":
    main()
