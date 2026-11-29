"""Ticket #8 — bandas relativas por percentil (top 10/25/40/25).

Seams testados:
- cálculo puro dos cortes percentílicos e da banda pontual;
- rebaixamento quando o intervalo de confiança cruza o corte de Alta;
- metadados publicados (método, cortes e cortes absolutos preservados);
- aplicação em lote (`assign_bands`) com `band_method` por trecho.
"""

import sys
from collections import Counter
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.bands import (  # noqa: E402
    BAND_METHOD,
    BAND_PERCENTILES,
    BAND_SHARES,
    apply_ci_downgrade,
    assign_bands,
    band_for_score,
    band_metadata,
    percentiles_from_shares,
    percentile_cutoffs,
)


def test_percentis_derivam_das_fatias_e_nao_sao_duplicados():
    assert BAND_PERCENTILES == {
        "Urgente": 90.0, "Alta": 65.0, "Média": 25.0, "Baixa": 0.0}
    assert percentiles_from_shares(BAND_SHARES) == BAND_PERCENTILES

    with pytest.raises(ValueError, match="somar 1"):
        percentiles_from_shares({"Urgente": 0.10, "Alta": 0.25,
                                 "Média": 0.40, "Baixa": 0.10})
    with pytest.raises(ValueError, match="ausentes"):
        percentiles_from_shares({"Urgente": 0.10, "Alta": 0.25,
                                 "Média": 0.65})


def test_cutoff_ausente_falha_em_vez_de_virar_zero():
    cutoffs = {"Urgente": 0.70, "Alta": 0.50, "Média": 0.30}
    for call in (
        lambda: band_for_score(0.5, cutoffs),
        lambda: apply_ci_downgrade("Alta", [0.4, 0.6], cutoffs),
        lambda: assign_bands([{"score": 0.5, "score_ci": None}], cutoffs),
        lambda: band_metadata(cutoffs),
    ):
        with pytest.raises(ValueError, match="cortes ausentes"):
            call()


def test_percentis_10_25_40_25_distribuem_os_trechos():
    n = 144
    scores = [round(i / (n - 1), 4) for i in range(n)]

    cutoffs = percentile_cutoffs(scores)

    assert cutoffs["Baixa"] == 0.0
    assert cutoffs["Média"] < cutoffs["Alta"] < cutoffs["Urgente"] <= 1.0
    counts = Counter(band_for_score(s, cutoffs) for s in scores)
    assert abs(counts["Urgente"] - round(BAND_SHARES["Urgente"] * n)) <= 1
    assert abs(counts["Alta"] - round(BAND_SHARES["Alta"] * n)) <= 1
    assert abs(counts["Média"] - round(BAND_SHARES["Média"] * n)) <= 1
    assert abs(counts["Baixa"] - round(BAND_SHARES["Baixa"] * n)) <= 1


def test_ci_que_cruza_o_corte_de_alta_rebaixa_para_media():
    cutoffs = {"Urgente": 0.70, "Alta": 0.50, "Média": 0.30, "Baixa": 0.0}

    # Banda Alta com o p05 abaixo do corte de Alta: instável → Média.
    assert apply_ci_downgrade("Alta", [0.48, 0.62], cutoffs) == (
        "Média", "ci_crosses_alta_cutoff")
    # Banda Urgente que cruza o corte de Alta também desce para Média. O
    # ticket #8 fixa "rebaixado para Média"; o texto do story 11 ("not
    # promoted to Alta") é ambíguo, mas o comportamento aprovado é este.
    assert apply_ci_downgrade("Urgente", [0.49, 0.80], cutoffs) == (
        "Média", "ci_crosses_alta_cutoff")
    # CI inteiro acima do corte: mantém a banda pontual.
    assert apply_ci_downgrade("Alta", [0.51, 0.62], cutoffs) == ("Alta", None)
    # Bandas abaixo de Alta não são promovidas pelo CI.
    assert apply_ci_downgrade("Média", [0.20, 0.60], cutoffs) == ("Média", None)
    assert apply_ci_downgrade("Baixa", [0.10, 0.40], cutoffs) == ("Baixa", None)


def test_ci_ausente_ou_invalido_nao_rebaixa():
    cutoffs = {"Urgente": 0.70, "Alta": 0.50, "Média": 0.30, "Baixa": 0.0}
    assert apply_ci_downgrade("Alta", None, cutoffs) == ("Alta", None)
    assert apply_ci_downgrade("Alta", [0.40], cutoffs) == ("Alta", None)


def test_metadados_publicam_percentil_e_preservam_os_absolutos():
    cutoffs = {"Urgente": 0.61, "Alta": 0.55, "Média": 0.47, "Baixa": 0.0}

    meta = band_metadata(cutoffs)

    assert meta["method"] == BAND_METHOD == "percentile"
    assert meta["relative"] is True
    assert meta["shares"] == {"Urgente": 0.10, "Alta": 0.25,
                              "Média": 0.40, "Baixa": 0.25}
    assert meta["cutoffs"] == cutoffs
    # Os cortes absolutos da v1–v3 continuam publicados para comparação.
    assert meta["absolute"]["method"] == "absolute"
    assert meta["absolute"]["cutoffs"] == {
        "Urgente": 0.66, "Alta": 0.40, "Média": 0.20, "Baixa": 0.0}
    assert meta["downgrade"]["to"] == "Média"
    assert meta["downgrade"]["reason"] == "ci_crosses_alta_cutoff"


def test_assign_bands_aplica_percentil_e_explica_o_rebaixamento():
    scored = [
        {"score": 0.80, "score_ci": [0.78, 0.82]},   # Urgente estável
        {"score": 0.60, "score_ci": [0.45, 0.65]},   # Alta rebaixada
        {"score": 0.56, "score_ci": [0.555, 0.575]}, # Alta estável
        {"score": 0.50, "score_ci": [0.48, 0.52]},   # Média
        {"score": 0.40, "score_ci": [0.38, 0.42]},   # Média
        {"score": 0.30, "score_ci": [0.28, 0.32]},   # Baixa
    ]
    cutoffs = {"Urgente": 0.70, "Alta": 0.55, "Média": 0.35, "Baixa": 0.0}

    out = assign_bands(scored, cutoffs)

    assert out == cutoffs
    assert [r["band"] for r in scored] == [
        "Urgente", "Média", "Alta", "Média", "Média", "Baixa"]
    assert "band_reason" not in scored[0]
    assert scored[1]["band_reason"] == "ci_crosses_alta_cutoff"
    assert "band_reason" not in scored[2]
    assert all(r["band_method"] == "percentile" for r in scored)


def test_assign_bands_sem_cortes_calcula_da_distribuicao():
    scored = [{"score": round(i / 9, 4), "score_ci": None} for i in range(10)]

    cutoffs = assign_bands(scored)

    assert len(cutoffs) == 4
    assert {r["band"] for r in scored} == {
        "Urgente", "Alta", "Média", "Baixa"}


def test_assign_bands_nao_reaproveita_reason_de_reexecucao():
    scored = [{"score": 0.80, "score_ci": [0.78, 0.82],
               "band_reason": "ci_crosses_alta_cutoff"}]
    cutoffs = {"Urgente": 0.70, "Alta": 0.50, "Média": 0.30, "Baixa": 0.0}

    assign_bands(scored, cutoffs)

    assert "band_reason" not in scored[0]


def test_cortes_sem_escores_sao_invalidos():
    with pytest.raises(ValueError):
        percentile_cutoffs([])
