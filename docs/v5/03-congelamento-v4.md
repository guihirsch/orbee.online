# Congelamento da v4 (baseline pré-campo)

**Ticket:** #16 (Fase 0) · **Data do congelamento:** 2026-11-29 ·
**Commit de referência:** `f55b6fd230ad55ad5519f520c16e32695e83b693`
(branch de integração `feat/metodologia-v5`) · **Método:** `f2-2026-11`.

A v4 está **congelada** como baseline pré-campo. Nenhum score, banda, dado,
geometria ou método da v4 é recalculado ou editado por este ticket ou pelas
fases seguintes. A v5 nasce em pasta nova; v1–v4 continuam válidas e servidas
como estão.

## O que está congelado

Artefatos publicados em `backend/data/basins/taquari/v4/` e espelhados em
`frontend/public/data/basins/taquari/v4/` (os arquivos são idênticos byte a
byte):

| Arquivo | SHA-256 | Papel |
|---|---|---|
| `manifest.json` | `8be075fe5becca048511970ccad63b333b244db9120b0cd5647d8d5438f8d155` | Buffer, janelas, máscara, confiança, bandas, seed |
| `methods.json` | `f8e5fd383765c42ade22d9ac8f717b15b4b84b7e7e602576a605ff5c4e807e03` | Texto metodológico publicado |
| `reaches.geojson` | `bca8c7c181b119b5f2994c8a80f09bc30e5a488e220887c677b08c8197160e1b` | 144 trechos, score, bandas, stats, confiança |
| `summary.json` | `c7563ba688cc8e179e3a12529565dd2522f4592474a5376ed809d75fe738945e` | Contagens e agregados |
| `crosscheck.json` | `e935c72a3b64a8d3c45fbbf75e7e2a0d7cd32283bd9e247bdf07e049c7092160` | Crosscheck CBERS (V7) |
| `validation.json` | `fcfd0909f8b7d8a1c957669bd5ddc2b73cecbb2ffd26dbeea9475fb2424d9a69` | 456 checagens V1–V12 |
| `sr_summary.json` | `5431abbca278ea11c72244793bf1612e903fd7dc3d42b9c3f6478c2f2d5e2879` | Metadados do SR |

O modo campo (ticket #18) acrescenta `field.json` ao diretório, mas **não
altera nenhum dos arquivos acima**: o artefato é aditivo e indexado por `id`.
O `test_field_mode.py` recalcula os sete hashes da tabela para garantir isso.

Estado numérico registrado (para auditoria, não para re-gerar):

- **144 trechos**, 144 ids únicos; score 0,2571–0,7749 (média 0,5220).
- **Bandas relativas:** 15 Urgente / 26 Alta / 67 Média / 36 Baixa.
- **Confiança:** 140 low / 1 medium / 3 high.
- **Buffer:** 200 m; janelas baseline 2023-06-01..2023-08-31, regen
  2026-06-01..2026-08-31, regen_2025 e pre/pos/2024 preservadas.
- **Validação:** 456 checagens; consistência V1–V6 + V8–V12 =
  `PASS_WITH_WARNS` (0 FAIL, 264 WARN); V7 (CBERS 2026) = `FAIL` (143 FAIL,
  2 WARN); veredito global `FAIL` **por causa exclusiva do V7**. O V7 não
  invalida a consistência interna nem as fases seguintes; ele é um crosscheck
  fraco e honesto (Spearman 0,226), não uma prova de acurácia.
- **Limite declarado:** sem verdade de campo o escore é prospecção, não
  diagnóstico. A v5 só pode alegar validade convergente/robustez até o campo.

## Como verificar o congelamento

```bash
cd /caminho/do/repo
sha256sum \
  backend/data/basins/taquari/v4/manifest.json \
  backend/data/basins/taquari/v4/methods.json \
  backend/data/basins/taquari/v4/reaches.geojson \
  backend/data/basins/taquari/v4/summary.json \
  backend/data/basins/taquari/v4/crosscheck.json \
  backend/data/basins/taquari/v4/validation.json \
  backend/data/basins/taquari/v4/sr_summary.json
```

Cada hash deve bater com a tabela acima. Para conferir o espelho do frontend:

```bash
for f in backend/data/basins/taquari/v4/*; do
  b=$(basename "$f")
  cmp -s "$f" "frontend/public/data/basins/taquari/v4/$b" \
    && echo "ok $b" || echo "DIVERGE $b"
done
```

O `basins.json` publicado deve continuar apontando `latest: "v4"` até a
primeira build v5; este ticket não altera esse arquivo.

## Regras de mudança

1. **Não rebuildar a v4.** Nenhum job, script, teste ou deploy escreve em
   `backend/data/basins/taquari/v4/` ou no espelho do frontend.
2. **Não editar JSON/GeoJSON da v4.** Correção de dado, score, banda,
   geometria ou texto metodológico não entra “in place”.
3. **Correção vira versão nova.** Se for um erro crítico, criar pasta/versão
   com diff explícito (ex.: v5, ou uma versão nomeada), nunca sobrescrever
   v1–v4. O `methods_version` sobe na primeira build v5.
4. **Convergência só lê.** O ticket de convergência (#17) lê os artefatos e
   grava relatório separado; não altera v4.
5. **UI pode explicar, não reescrever.** Nota/metodologia/portal podem linkar
   o relatório de convergência e declarar limitações; não podem recalcular
   banda/score no cliente.
6. **Testes não publicam v4.** Testes de contrato usam diretório temporário e
   `--synthetic`; nenhum teste grava no dado versionado.

## O que não está congelado

- Código de jobs, serviços, API, frontend e documentação podem evoluir, desde
  que não regravem a v4.
- A v5 (nova pasta) muda geometria, sinal, índice e contrato de forma aditiva,
  conforme o spec #15.
- O texto da UI pode apontar para a v5 e para o relatório de convergência; a
  v4 permanece renderizando a metodologia antiga.

## Assinatura

| Papel | Nome | Data | SHA do commit |
|---|---|---|---|
| Responsável técnico | | | `f55b6fd2` |
| Revisor | | | |
| Coordenação | | | |

> Este documento é a nota de congelamento do ticket #16. O hash dos artefatos
> acima é a evidência; qualquer divergência futura é uma nova versão, não uma
> edição da v4.
