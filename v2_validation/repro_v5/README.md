# Pacote de reprodutibilidade da v5

**Ticket:** #26 · **Spec pai:** #15 · **Relatório:**
[`docs/v5/10-relatorio-tecnico-v5.md`](../../docs/v5/10-relatorio-tecnico-v5.md)
· **Versão:** `v5` (`v5-2026-11`, fonte `v5-portfolio`).

Este pacote reúne o mínimo versionado para auditar e reproduzir a v5 sem
transformar o repositório em um dump de cenas satelitais. Ele não contém
dados pesados de entrada; contém hashes, seeds, comandos, artefatos
congelados e a trilha de evidências.

## O que está aqui

| Arquivo | Papel |
|---|---|
| `manifest.json` | versões, pesos, cortes, janelas, seeds, ambiente, comandos e limites |
| `SHA256SUMS` | 55 checksums: 12 artefatos da v5 (backend), 12 espelhos (frontend), 7 da v4, convergência e evidências por fase |
| `README.md` | este guia |

**Fonte canônica do freeze:** `backend/data/basins/taquari/v5/freeze.json`
(10 hashes de artefatos) e `validation.json` (V1–V18). O `SHA256SUMS`
acrescenta `freeze.json`, `validation.json`, o espelho do frontend, a v4 e as
evidências parciais.

## Verificação rápida

Do root do repositório:

```bash
sha256sum -c v2_validation/repro_v5/SHA256SUMS
```

Todos os arquivos devem responder `OK`. Se algum divergir, a v5 foi editada
ou o checkout está incompleto; a política do congelamento é **v6 ou nada**.

Verificação específica do freeze:

```bash
sha256sum backend/data/basins/taquari/v5/ablation.json \
          backend/data/basins/taquari/v5/coverage.json \
          backend/data/basins/taquari/v5/field.json \
          backend/data/basins/taquari/v5/manifest.json \
          backend/data/basins/taquari/v5/methods.json \
          backend/data/basins/taquari/v5/portfolio.json \
          backend/data/basins/taquari/v5/portfolio_ablation.json \
          backend/data/basins/taquari/v5/reaches.geojson \
          backend/data/basins/taquari/v5/summary.json \
          backend/data/basins/taquari/v5/uncertainty.json
```

Os valores devem bater com `freeze.json` (bloco `artifacts`). O espelho em
`frontend/public/data/basins/taquari/v5/` é byte a byte idêntico ao backend.

## Ambiente

- Python **3.12**; dependências em `backend/requirements.txt` e
  `backend/jobs/requirements.txt`.
- O ambiente usado nos builds foi `/tmp/atesto-v5-venv` (local, não
  versionado). Use o interpretador do seu venv no lugar de `python`.
- Node 24.x é necessário apenas para `VITE_V2_STATIC=1 npm run build`; não é
  necessário para ler os artefatos.
- Caches pesados ficam fora do repo: `/tmp/orbee-jobs/convergence`,
  `~/.cache/orbee-jobs/geometry`, `/tmp/orbee-jobs/geometry`,
  `/tmp/orbee-jobs/signal`, `/tmp/orbee-jobs/connectivity` e
  `/tmp/orbee-jobs/field`.

## Cadeia sintética (sem rede/geo)

O caminho sintético exercita contrato, artefatos e gates. Ele **não**
reproduz os números reais do piloto, porque não baixa cenas, DEM, BHO ou
MapBiomas.

```bash
python backend/jobs/build_v5_geometry.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-geometria
python backend/jobs/build_v5_signal.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-sinal
python backend/jobs/build_v5_connectivity.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-conectividade
python backend/jobs/build_v5_portfolio.py --synthetic 12 --seed 7 \
  --out /tmp/v5repro/taquari/v5-portfolio

for v in v5-geometria v5-sinal v5-conectividade v5-portfolio; do
  python backend/jobs/validate_basin.py --basin taquari --version "$v" \
    --data-root /tmp/v5repro \
    --out "/tmp/v5repro/taquari/$v/validation.json"
done

python backend/jobs/build_v5_freeze.py --synthetic 24 --seed 7 \
  --out /tmp/v5repro/taquari/v5
```

Cada `validate_basin.py` deve terminar `PASS_WITH_WARNS` (0 FAIL). O freeze
sintético roda V1–V18 e publica `validation.json` no diretório de saída.

## Cadeia real (rede + caches)

A ordem importa: cada fase lê a anterior.

```bash
# 1) convergência da v4 (cache /tmp/orbee-jobs/convergence)
python backend/jobs/convergence_v4.py --offline \
  --reaches backend/data/basins/taquari/v4/reaches.geojson \
  --out v2_validation/convergencia_v4.json

# 2) geometria (BHO, GLO-30, OSM)
python backend/jobs/build_v5_geometry.py --basin taquari \
  --max-main 64 --max-trib 40 --workers 2 \
  --out backend/data/basins/taquari/v5-geometria

# 3) sinal (S2/S1/Landsat; cache /tmp/orbee-jobs/signal)
python backend/jobs/build_v5_signal.py --basin taquari --workers 4 \
  --out backend/data/basins/taquari/v5-sinal

# 4) conectividade (PNG MapBiomas; cache /tmp/orbee-jobs/connectivity)
python backend/jobs/build_v5_connectivity.py --basin taquari --publish

# 5) acesso/declive + portfólio (OSM/DEM; cache /tmp/orbee-jobs/field)
python backend/jobs/build_field.py --basin taquari \
  --version v5-portfolio --margin-m 3000
python backend/jobs/build_v5_portfolio.py --basin taquari --publish

# 6) freeze e validação final (sem rede)
python backend/jobs/build_v5_freeze.py --basin taquari --publish
python backend/jobs/validate_basin.py --basin taquari --version v5 \
  --out backend/data/basins/taquari/v5/validation.json
```

Os builds reais exigem insumos que não são versionados. O `build_v5_freeze.py`
falha com mensagem explícita se a v5-portfolio não estiver publicada; não
inventa números. Para detalhes de cada fase, ver `docs/v5/06-*`, `07-*`,
`08-*` e os relatórios em `v2_validation/relatorio_v4_v5_*.md`.

## Seeds

| Uso | Seed | Sorteios |
|---|---|---:|
| Convergência da v4 (bootstrap por bloco) | 42 | 1000 |
| `score_ci` da v5 (bootstrap de pixel) | 42 | 1000 |
| Monte Carlo de incerteza | 42 | 1000 |
| Insumos do Monte Carlo | 1051 | 1000 |
| Geometria do Monte Carlo | 2069 | 1000 |
| Sorteio de campo | `v5-campo-2026-11` | — |
| Códigos opacos de campo | `v5-campo-codigos-2026-11` | — |
| Bootstrap de campo | `v5-campo-bootstrap-2026-11` | 10 000 |
| Contrato sintético | 7 | — |

## O que não está versionado

- BHO 250 (`.gpkg` de ~1,1 GB), tiles Copernicus GLO-30, Mapzen/SRTM.
- Cenas Sentinel-1/2 e Landsat.
- Snapshots OSM/Overpass.
- Dados brutos de CAR e alertas (privacidade/licença).
- Venv e caches em `/tmp`.

Esses insumos são necessários para reproduzir os **números reais**; os
artefatos publicados e o caminho sintético permitem auditar contrato,
gates e hashes sem baixá-los.

## Limites

Sem campo, este pacote sustenta **reprodutibilidade e robustez**, não
acurácia. A v5 é um piloto de 78 trechos; a v4 continua `latest`; a promoção
depende da campanha de campo e de decisão explícita do responsável. O custo
é relativo, o portfólio é heurístico e a convergência externa medida é a da
v4. Ver `manifest.json` (bloco `limitations`) e o relatório consolidado.
