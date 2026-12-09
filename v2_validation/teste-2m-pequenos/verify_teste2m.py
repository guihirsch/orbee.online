#!/usr/bin/env python3
"""Verificação read-only dos artefatos do teste 2 m (evidência Atesto).

Confere: lista congelada x CSV de resultados, critério pré-registrado
recomputado (0/10, teste falhou), transectos de margem x leituras
manuais, camadas do GPKG, ausência de raster versionado, e que os
números mergeados do PoC/regime (PR #38) não mudaram.
"""

from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
POC_CSV = ROOT / "v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.csv"
REGIME_CSV = ROOT / "v2_validation/poc-geometria-bcrs25/poc_regime_144.csv"
REPORT = ROOT / "docs/v6/teste-2m-pequenos.md"
SPEC = ROOT / "docs/v6/00-spec.md"
GEOMETRIA = ROOT / "docs/v6/geometria.md"
POC_REPORT = ROOT / "docs/v6/poc-geometria-bcrs25.md"


def main() -> None:
    for name in (
        "lista_congelada.csv", "lista_congelada.json", "manual_margins.csv",
        "teste_2m_pequenos.csv", "teste_2m_pequenos_transectos.csv",
        "teste_2m_pequenos.gpkg", "teste_2m_pequenos.json",
        "figura_teste_2m_pequenos.png", "reaches_teste2m_input.gpkg",
    ):
        assert (HERE / name).exists(), f"ausente: {name}"
    assert (HERE / "figura_teste_2m_pequenos.png").stat().st_size > 500_000
    # Sem raster grande versionado.
    assert not list(HERE.glob("*.tif")) and not list(HERE.glob("*.tiff")), \
        "raster versionado na pasta do teste"
    for p in HERE.iterdir():
        if p.is_file() and p.name != "lista_congelada.json":
            assert p.stat().st_size < 10_000_000, f"arquivo grande demais: {p.name}"

    frozen = pd.read_csv(HERE / "lista_congelada.csv")
    assert list(frozen.reach_id) == [
        "R06", "R07", "R08", "R09", "R10", "R11", "R12", "R13", "R14", "R15"]
    add = frozen[frozen.origem == "adicional_deterministico"]
    assert add.ordem_fid.astype(int).tolist() == [568, 595, 607, 620, 632], add.ordem_fid
    assert (frozen.regime_status[:5] == "permanente_ou_temporario").all()
    assert (frozen.regime_status[5:] == "desconhecido").all()
    fj = json.loads((HERE / "lista_congelada.json").read_text(encoding="utf-8"))
    assert fj["status"].startswith("CONGELADA")
    assert fj["scan_complete"] is True
    assert fj["candidate_filter_counts"]["sem_sobrepor_R06_R10_buffer100m"] == 3116

    df = pd.read_csv(HERE / "teste_2m_pequenos.csv")
    spec_fields = [
        "reach_id", "nome", "ordem_strahler", "regime_status", "regime_source",
        "cena_pan", "data_pan", "cobertura_pct", "largura_mediana_m",
        "largura_p10_m", "largura_p90_m", "n_transectos",
        "erro_margem_mediana_m", "erro_margem_p90_m", "passou", "motivo",
    ]
    for f in spec_fields:
        assert f in df.columns, f"campo mínimo ausente: {f}"
    assert len(df) == 10 and df.reach_id.tolist() == frozen.reach_id.tolist()
    assert (df.nome.fillna("") == frozen.nome.fillna("")).all()
    assert (df.regime_status == frozen.regime_status).all()
    assert (df.cena_pan == "CBERS_4A_WPM_20260719_207_150_L4").all()
    assert (df.data_pan == "2026-07-19").all()

    def passou_row(r):
        return bool(
            pd.notna(r.cobertura_pct) and r.cobertura_pct >= 80.0
            and pd.notna(r.erro_margem_mediana_m) and r.erro_margem_mediana_m < 10.0
            and pd.notna(r.erro_margem_p90_m) and r.erro_margem_p90_m < 15.0
        )

    # Os CSVs são arredondados a 1 casa; o critério sobre os valores
    # arredondados reproduz o `passou` gravado em todos os trechos.
    recomputed = df.apply(passou_row, axis=1)
    assert (recomputed.values == df.passou.values).all(), "critério não fecha"
    assert int(df.passou.sum()) == 0, "veredito esperado: 0/10 (teste falhou)"

    doc = json.loads((HERE / "teste_2m_pequenos.json").read_text(encoding="utf-8"))
    assert doc["n_passou"] == 0 and doc["teste_passou"] is False
    assert doc["scene_pan"]["date"] == "2026-07-19"
    assert doc["scene_pan"]["url"].endswith("CBERS_4A_WPM_20260719_207_150_L4_BAND0.tif")
    assert doc["cmask"]["excluded_values"] == [255]
    assert doc["faixa_40_60m"]["reach_ids"] == ["R12"], doc["faixa_40_60m"]

    tr = pd.read_csv(HERE / "teste_2m_pequenos_transectos.csv")
    marg = tr[tr.tipo == "margem"]
    assert len(marg) == 60, len(marg)  # 10 trechos x 3 frações x 2 lados
    assert int(marg.valido.sum()) == 12  # só R06 (6) e R09 (6) com leitura
    assert set(marg.loc[marg.valido, "reach_id"]) == {"R06", "R09"}
    width_counts = tr[(tr.tipo == "largura") & (tr.valido)].groupby("reach_id").size()
    for _, r in df.iterrows():
        assert int(width_counts.get(r.reach_id, 0)) == int(r.n_transectos), r.reach_id

    man = pd.read_csv(HERE / "manual_margins.csv")
    assert len(man) == 60 and man.d_manual_m.notna().sum() == 12
    assert set(man.loc[man.d_manual_m.notna(), "reach_id"]) == {"R06", "R09"}

    for layer, n in (("reaches", 10), ("channel", 10),
                     ("margin_points", 60), ("margin_profiles", 60)):
        g = gpd.read_file(HERE / "teste_2m_pequenos.gpkg", layer=layer)
        assert len(g) == n, f"{layer}: {len(g)} != {n}"
        assert g.crs is not None and g.crs.to_epsg() == 31982, layer
        print(f"ok camada {layer:16s} {n} EPSG:{g.crs.to_epsg()}")

    # PoC/regime mergeados (PR #38) inalterados.
    poc = pd.read_csv(POC_CSV)
    assert len(poc) == 10
    assert set(poc.loc[poc.tipo == "principal", "classe_app_m"].dropna()) == {100.0}
    assert poc.loc[poc.tipo == "pequeno", "classe_app_m"].isna().all()
    reg = pd.read_csv(REGIME_CSV)
    assert len(reg) == 144
    assert int((reg.regime_status == "permanente_ou_temporario").sum()) == 140
    assert int((reg.regime_status == "desconhecido").sum()) == 4
    assert round(reg.loc[reg.app_devida == "sim", "app_devida_ha"].sum(), 2) == 2534.95
    assert round(reg.loc[reg.app_devida == "pendente", "app_potencial_ha"].sum(), 2) == 80.00

    for path, terms in (
        (REPORT, ("0 de 10", "FALHOU", "R11", "568", "2534,95")),
        (SPEC, ("Teste 2 m nos cursos pequenos", "0 de 10")),
        (GEOMETRIA, ("0 de 10", "teste-2m-pequenos")),
        (POC_REPORT, ("Adendo — teste 2 m nos cursos pequenos", "0 de 10")),
    ):
        txt = path.read_text(encoding="utf-8")
        for term in terms:
            assert term in txt, f"{path.name} sem {term!r}"

    print("ok lista congelada: R06-R10 + fids 568/595/607/620/632; varredura completa")
    print("ok critério recomputado: 0/10 passaram; teste falhou; faixa 40-60 m = R12")
    print("ok margens: 60 transectos, 12 leituras válidas (R06/R09); demais sem leitura documentada")
    print("ok PoC/regime mergeados inalterados (5x100 m; 140/4/0; 2534,95/80,00 ha)")
    print("OK")


if __name__ == "__main__":
    main()
