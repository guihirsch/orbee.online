#!/usr/bin/env python3
"""Gera docs/v6/evidencia.json — manifesto de evidencia da v6.

Cada entrada liga uma afirmacao ao comando que a verifica e ao hash dos
artefatos que a sustentam. E o equivalente empirico de um registro de provas:
nao prova a verdade do mundo, prova que o numero sai do artefato.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
OUT = REPO / "docs/v6/evidencia.json"
POC = REPO / "v2_validation/poc-geometria-bcrs25"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


ENTRIES = [
    {
        "id": "E1",
        "afirmacao": "A lista dos 500 foi congelada antes do lote e o hash SHA-256 confere.",
        "comando": "python v2_validation/fase1-500/verify_fase1.py",
        "artefatos": ["v2_validation/fase1-500/fase1_lista_congelada.csv"],
    },
    {
        "id": "E2",
        "afirmacao": "O lote tem 500 trechos (80 Tier0 + 420 Tier1), ids e hashes WKT identicos a lista.",
        "comando": "python v2_validation/fase1-500/verify_fase1.py",
        "artefatos": ["v2_validation/fase1-500/fase1_500.csv", "v2_validation/fase1-500/fase1_lista_congelada.csv"],
    },
    {
        "id": "E3",
        "afirmacao": "Nenhuma classe legal foi atribuida com mediana < 50 m, cobertura < 0,5 ou n < 30.",
        "comando": "python v2_validation/fase1-500/verify_fase1.py",
        "artefatos": ["v2_validation/fase1-500/fase1_500.csv"],
    },
    {
        "id": "E4",
        "afirmacao": "Os 144 trechos da v4 permanecem intactos (140/4/0; APP 2534,95/80,00 ha; 5x100 m).",
        "comando": "python v2_validation/poc-geometria-bcrs25/verify_poc.py",
        "artefatos": [
            "v2_validation/poc-geometria-bcrs25/poc_regime_144.csv",
            "v2_validation/poc-geometria-bcrs25/poc_regime_144.json",
            "v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.csv",
        ],
    },
    {
        "id": "E5",
        "afirmacao": "O teste 2 m independente reprovou o Castelhano e aprovou Taquari e Antas.",
        "comando": "python v2_validation/poc-geometria-bcrs25/verify_poc.py",
        "artefatos": ["v2_validation/poc-geometria-bcrs25/poc_geometria_bcrs25.json"],
    },
    {
        "id": "E6",
        "afirmacao": "Os numeros agregados da Fase 1 sao recalculados a partir dos CSVs.",
        "comando": "python v2_validation/fase1-500/build_numeros.py",
        "artefatos": ["docs/v6/numeros.json"],
    },
    {
        "id": "E7",
        "afirmacao": "A classe estimada muda com +-10 m (1 px) em 60 dos 284 trechos com classe (21,1%).",
        "comando": "python v2_validation/fase1-500/build_numeros.py",
        "artefatos": ["docs/v6/numeros.json"],
    },
    {
        "id": "E8",
        "afirmacao": "A area nominal de APP dos 284 trechos e 7.083,0 ha em duas margens (convencao classe x comprimento x 2).",
        "comando": "python v2_validation/fase1-500/build_numeros.py",
        "artefatos": ["docs/v6/numeros.json"],
    },
    {
        "id": "E9",
        "afirmacao": "A cobertura de classe por ordem e 100% na ordem 9, 60,6% na 8, 37,1% na 7 e 0% na 6.",
        "comando": "python v2_validation/fase1-500/build_numeros.py",
        "artefatos": ["docs/v6/numeros.json"],
    },
    {
        "id": "E10",
        "afirmacao": "292,5 km dos 515,814 km (56,7%) do lote tem classe estimada.",
        "comando": "python v2_validation/fase1-500/build_numeros.py",
        "artefatos": ["docs/v6/numeros.json"],
    },
]


def main() -> None:
    saida = {
        "schema": 1,
        "gerado_em": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "gerado_por": "v2_validation/fase1-500/build_evidencia.py",
        "nota": ("Prova de consistencia e reproducao, nao de verdade externa: "
                 "verifica que os numeros decorrem dos artefatos e dos gates declarados."),
        "entradas": [],
    }
    for e in ENTRIES:
        it = dict(e)
        it["artefatos"] = [
            {"caminho": a, "sha256": sha256(REPO / a)} for a in e["artefatos"]
        ]
        saida["entradas"].append(it)

    OUT.write_text(json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"ok {OUT.relative_to(REPO)}: {len(saida['entradas'])} entradas")


if __name__ == "__main__":
    main()
