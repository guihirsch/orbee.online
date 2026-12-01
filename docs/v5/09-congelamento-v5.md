# Congelamento da v5 (candidata pré-campo)

**Ticket:** #25 (Fase 4) · **Data do congelamento:** 2026-11-30T23:55:30.309418+00:00 · **Commit de referência:** `7fe6fd2fa3a54ec246b2ac313182fffef9b3fbcd` · **Método:** `v5-2026-11` · **Fonte:** `v5-portfolio`.

A v5 está **congelada como candidata**. A v4 continua `latest`;
nenhum peso, corte, componente, geometria, insumo ou dado da v5 é
ajustado depois deste documento. A promoção depende do campo e de
decisão explícita, nunca de reajuste do alvo.

O relatório completo de incerteza, cenários e validação está em
[`v2_validation/relatorio_v5_final.md`](../../v2_validation/relatorio_v5_final.md).

## O que está congelado

- `v5` / `v5-2026-11`;
  fonte `v5-portfolio`.
- Pesos `{'severity': 0.35, 'no_regen': 0.25, 'connectivity': 0.2, 'risk': 0.15, 'cost': 0.05}`; cortes `{'Urgente': 0.629, 'Alta': 0.4285, 'Média': 0.2177, 'Baixa': 0.0}`.
- Artefatos em `backend/data/basins/taquari/v5/` (espelho em
  `frontend/public/data/basins/taquari/v5/`).

## Hashes

| Arquivo | SHA-256 |
|---|---|
| `ablation.json` | `6874e102401d5157f3de1be7e360486724b3a492fc821d5344deac816a9256e1` |
| `coverage.json` | `12b48766229ee846b20a03244d57ae5d5ad935378a099f0f4c79c8bb5ecaddac` |
| `field.json` | `eb55d9c4931f332ae5f9aefe28685bda24b4d9f9184c334a21e94214de029772` |
| `manifest.json` | `4166d68f7d717cb4c584eed2d4ea5bc3e8e774e7326751f6a5168a55ad719203` |
| `methods.json` | `4388ea699056919be5bd3ed4d8cba0267e4a9b0962d507d592573a9a43915b8a` |
| `portfolio.json` | `d47676855e9f50802e0826bad08fbd0c2de3ced8da574bb9b844222a5cfcf1ef` |
| `portfolio_ablation.json` | `fccca48c46190b499f194afef35630fa33a26a85c84da77a87b14adf352342fe` |
| `reaches.geojson` | `e9f6b77c091ab5fd483a57ac5341deef1bbfedf9c654b6d1c62a1d6021a20028` |
| `summary.json` | `7b974845fadacc4e4e42f33a39e4eaa73633bab882c90667aead983a37508c6c` |
| `uncertainty.json` | `c7d6de5252423e69d9d94fcc16f2ca21bcfdbffb78372beaad829552756b8598` |

A fonte v5-portfolio também tem hashes em `freeze.json`
(`source_artifacts`). O V18 recomputa ambos e falha se qualquer
escore, banda, componente, CI ou seleção de portfólio divergir.

## Regras de mudança

1. v5 é congelada como candidata; a v4 continua latest até o campo.
2. Nenhum peso, corte, componente, geometria, insumo ou dado da v5 é ajustado depois do congelamento.
3. Correção ou ajuste metodológico exige v6 em pasta nova, com diff explícito e nova validação.
4. Os hashes do freeze.json são a evidência; qualquer divergência é uma nova versão, não uma edição da v5.
5. O campo valida a v5 congelada; não se ajusta o alvo depois.

## Como verificar

```bash
cd /caminho/do/repo
sha256sum backend/data/basins/taquari/v5/*
/tmp/atesto-v5-venv/bin/python backend/jobs/validate_basin.py \
  --basin taquari --version v5 \
  --out backend/data/basins/taquari/v5/validation.json
```

O `validation.json` deve publicar V1–V18 (V13 convergência + V14–V18) com 0 FAIL fora do V7 e `verdicts.consistency.verdict = PASS_WITH_WARNS` (ou PASS).

## Assinatura

| Papel | Nome | Data | SHA do commit |
|---|---|---|---|
| Responsável técnico | | 2026-11-30T23:55:30.309418+00:00 | `7fe6fd2f` |
| Revisor | | | |
| Coordenação | | | |
