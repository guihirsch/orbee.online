# 04 — Reprodutibilidade

**Base:** `main` @ `b980f54b` · **Data:** 12/12/2026

A v6 tem **dois níveis de reprodução**, com exigências diferentes. Confundir os
dois é o erro mais comum: a prova é offline e leve; a regeneração do lote não é.

| Nível | O que faz | Precisa de | Tempo | Roda hoje? |
|---|---|---|---|---|
| **Prova** | confere gates, ids, hash e os 144 sobre os artefatos versionados | Python + **pandas** | segundos | **sim** (offline) |
| **Regeneração** | refaz seleção, amostra e lote a partir das bases e imagens | stack geoespacial + BCRS25 + Base Hídrica SEMA + Sentinel-2 | horas | **parcial**: faltam os caches de trabalho |

## 1. Prova (offline, só pandas)

```bash
uv venv ~/.cache/orbee-fase1/venv --python 3.13
uv pip install --python ~/.cache/orbee-fase1/venv/bin/python \
  -r v2_validation/fase1-500/requirements-verify.txt
~/.cache/orbee-fase1/venv/bin/python v2_validation/fase1-500/verify_fase1.py
~/.cache/orbee-fase1/venv/bin/python v2_validation/poc-geometria-bcrs25/verify_poc.py   # precisa de geopandas
```

Resultado esperado: `OK` no fim, com 500 trechos (80/420), 284 com classe, os
216 sem classe por motivo e os 144 intactos. As provas `E1–E5` de
[`evidencia.json`](evidencia.json) usam esses dois comandos.

Testado em 12/12/2026: Python 3.13.13, pandas 3.1.2 (venv da prova) e
geopandas 1.2.1 (venv do PoC).

## 2. Regeneração (Etapas 1–3)

Ambiente completo congelado em
[`v2_validation/fase1-500/requirements-regenerate.txt`](../../v2_validation/fase1-500/requirements-regenerate.txt)
(76 pacotes; `rasterio 1.5.2`, `geopandas 1.2.1`, `pandas 2.3.3` no freeze de
12/12). Instalação em outra máquina **não foi testada**.

```bash
uv venv ~/.cache/orbee-fase1/venv-regenerar --python 3.13
uv pip install --python ~/.cache/orbee-fase1/venv-regenerar/bin/python \
  -r v2_validation/fase1-500/requirements-regenerate.txt

# 1) Etapa 1 — congela a lista ANTES de qualquer máscara
python v2_validation/fase1-500/select_reaches.py \
  --out-dir ~/.cache/orbee-fase1/fase1-impl

# 2) Etapa 2 — amostra de conferência (10 trechos)
python v2_validation/fase1-500/build_fase1.py \
  --frozen-dir ~/.cache/orbee-fase1/fase1-impl \
  --out-dir ~/.cache/orbee-fase1/fase1-impl/amostra --out-prefix amostra \
  --only-ids F1T0-6-10,F1T0-1-0,F1T0-16-0,F1T0-4-0,F1-669556-0,F1-676896-0,F1-674233-0,F1-4555-0,F1-39629-0,F1-671507-0

# 3) Etapa 3 — lote dos 500
python v2_validation/fase1-500/build_fase1.py \
  --frozen-dir ~/.cache/orbee-fase1/fase1-impl --out-prefix lote500

# 4) figura, verificação e registro de números
python v2_validation/fase1-500/make_map.py
python v2_validation/fase1-500/verify_fase1.py
python v2_validation/fase1-500/build_numeros.py
python v2_validation/fase1-500/build_evidencia.py
```

## 3. Insumos externos

| Insumo | Onde | Situação em 12/12/2026 |
|---|---|---|
| BCRS25 (shapefiles) | `~/.cache/orbee-poc-bcrs25/raw/Secao_1_Hidrografia/` (padrão de `--raw-dir`) | **presente** |
| Base Hídrica SEMA (96 ladrilhos) | `--bh-tiles-dir ~/.cache/orbee-fase1/bh_tiles --fetch-bh` | **ausente**: o cache em `/tmp` de 10/12 sumiu; rebaixar com `--fetch-bh` |
| Sentinel-2 L2A | Planetary Computer STAC (`sentinel-2-l2a`) | disponível por rede |
| PAN 2 m (validação) | INPE BDC, cena `CBERS_4A_WPM_20260719_207_150_L4` | não versionada; o teste do dono é número fornecido |

**TLS da SEMA:** o geoportal entrega cadeia incompleta (`local issuer
certificate`); o script baixa com contexto sem verificação
(`select_reaches.py`, função `fetch_bh_tiles`). Risco aceito apenas para esse
download público e declarado aqui (REQ-10).

**Licenças dos insumos:** BCRS25 sob CC BY-NC 4.0 BR (não comercial, com
crédito); Base Hídrica SEMA **sem licença declarada** (publicação pendente);
Sentinel-2 e CBERS-4A abertos. O código do repositório é MIT; os dados não
herdam essa licença. Detalhe em `03-dataset.md` §5.

## 4. O que não reproduz hoje

1. **Base Hídrica:** sem o cache, a Etapa 1 depende de `--fetch-bh` e da
   disponibilidade do serviço da SEMA.
2. **Cenas Sentinel-2:** a busca é refeita na Planetary Computer; a cena
   escolhida pode mudar se o catálogo mudar (as cenas usadas estão registradas
   em `s2_scene`).
3. **Janelas PAN 2 m** do PoC não são versionadas; o teste do worker exige
   `--pan-dir` e não foi reexecutado nesta auditoria.
4. **Container:** não existe. O lockfile de pacotes é o que temos; um
   `Dockerfile` reprodutível está na lista de pendências (Q13).

## 5. Hashes e verificação

Os hashes dos artefatos que sustentam os números estão em
[`numeros.json`](numeros.json) (`arquivos`) e em [`evidencia.json`](evidencia.json)
(`artefatos[].sha256`). O hash da lista congelada é
`dd5411847ed9ffa71bfb66895b65118617973f7c266b440d24346bb6339e57de` e é
recalculado pelo `verify_fase1.py`.

## 6. Registro de evidência (Atesto)

- Prova: `docs/atesto/fase1-500/proof.json` (comando + `tree_sha256`).
- Revisão: `docs/atesto/fase1-500/review.json`.
- Gate: `.github/workflows/atesto-gate.yml` (exige prova em PR que toca o
  domínio de `atesto-gate-paths.txt`).
- Limite: a evidência é **tree-bound** — qualquer commit muda a árvore e exige
  reemissão (`atesto proof` + `atesto review`).

## 7. Checklist para quem vai reproduzir

- [ ] Instalar o ambiente da prova (só pandas) e rodar `verify_fase1.py`.
- [ ] Conferir o hash da lista congelada contra `numeros.json`.
- [ ] Rodar `build_numeros.py` e comparar com `numeros.json` (deve ser idêntico,
      exceto `gerado_em`).
- [ ] Para regenerar: baixar a Base Hídrica com `--fetch-bh` para cache durável.
- [ ] Conferir a licença da Base Hídrica antes de redistribuir qualquer derivado.
