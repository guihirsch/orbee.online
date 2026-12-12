# Fase 1 conservadora — 500 trechos (BCRS25)

Artefatos da Fase 1 descrita em [`docs/v6/fase1-500.md`](../../docs/v6/fase1-500.md)
e na spec v6 [`docs/v6/00-spec.md`](../../docs/v6/00-spec.md) §10.
Plano: item Orca 82 · reconferência: item 89 · teste D7: item 90 ·
decisões D1–D12 aprovadas pelo dono em 2026-12-10 (item 92).

**Resultado:** lista congelada de **500** trechos (Tier 0 = 80, Tier 1 = 420;
515,814 km) processada com máscara Sentinel-2 adaptada do PoC.
**284 com classe legal** (227×100 m, 56×200 m, 1×500 m) sob os gates
conservadores (nunca abaixo de 50 m de mediana, nunca com regime
desconhecido, nunca com cobertura < 0,5 ou n < 30); **216 sem classe**
(165 mediana < 50 m, 36 sem água/sem perfis, 8 regime desconhecido,
7 suporte insuficiente). Os 144 mergeados permanecem intactos
(140/4/0; área ripária de referência 2.534,95 ha / potencial 80,00 ha).

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `select_reaches.py` | Etapa 1 congelante: universo, corte 1 km, Tier 0 fundido, Tier 1, regime herdado/verificado por trecho, cadastro de exclusões ordem 1–2 |
| `build_fase1.py` | Etapa 2/3: melhor cena seca por tile S2 (fallback mediana 2026-08-01 nas bordas), máscara, largura mediana/p10/p90/n, classe conservadora com gates |
| `verify_fase1.py` | Verificação read-only (prova Atesto): gates de classe, ids/hash vs lista congelada, margem/estabilidade a 1 px, 144 intactos |
| `prova.sh` | Prova offline em venv durável (cria/usa `~/.cache/orbee-fase1/venv`) |
| `make_map.py` | Figura de conferência (mapa dos 500 por tier/ordem) |
| `fase1_lista_congelada.csv` | **Lista dos 500 congelada na Etapa 1** (antes de máscara): reach_id, tier, fid pai, subidx, ordem, nome, comprimento, regimes, SHA-1 do WKT. SHA-256 `dd5411847ed9ffa71bfb66895b65118617973f7c266b440d24346bb6339e57de` |
| `fase1_500.csv` | 500 trechos: largura medida, classe estimada (`classe_app_m`/`app_devida`), `margem_classe_m`, `classe_estavel_1px`, buffer nominal, regime/fonte/data/confiança, incerteza por trecho |
| `fase1_500.json` | Resumo do lote: cenas por tile, contagens, sensibilidade só-100 (mediana ≥200: 58; ≥600: 1) |
| `cadastro_exclusoes_ordem12.csv` | 9.047 pais ordem 1–2 ≥1 km **fora** dos 500 (D12), com `motivo_exclusao` |
| `reaches_input.gpkg` | Linhas dos 500 congelados (EPSG:31982), camada `reaches` — pequeno (624 KB), derivado da BCRS25; versionado como no PoC |
| `figura_mapa_500.png` | Mapa dos 500 por tier/ordem sobre o contorno da bacia |

O GPKG de canal/buffers do PoC **não** é gerado nem versionado neste lote:
a entrega da Fase 1 é tabular (CSV/JSON); o polígono do canal é usado
internamente para a largura e descartado. Rationale registrada no
relatório (500 polígonos não aumentam a conferência tabular).

## Prova (offline, só pandas)

`verify_fase1.py` lê apenas os artefatos versionados (as CSVs da pasta e as
CSVs do PoC), sem rede e sem stack geoespacial. Reproduzir a prova:

```bash
bash v2_validation/fase1-500/prova.sh   # cria/usa venv e roda o verify; OK
```

É o comando portátil que o Atesto executa como prova (`docs/atesto/fase1-500/`).

## Regenerar (Etapas 1–3)

Precisa de rede e de cache externo — não roda apenas com o repositório:

```bash
uv venv ~/.cache/orbee-fase1/venv-full --python 3.13
uv pip install --python ~/.cache/orbee-fase1/venv-full/bin/python \
  numpy rasterio geopandas shapely pyproj pyogrio pystac-client \
  planetary-computer stackstac rioxarray xarray dask scipy scikit-image \
  matplotlib pandas requests
```

Use cache durável fora de `/tmp` (os diretórios de trabalho de 10/12 já
sumiram; a regeneração falha sem eles):

- **BCRS25** (padrão de `--raw-dir`): `~/.cache/orbee-poc-bcrs25/raw/Secao_1_Hidrografia/`.
- **Base Hídrica SEMA:** `--bh-tiles-dir ~/.cache/orbee-fase1/bh_tiles --fetch-bh`
  rebaixa os 96 ladrilhos (o padrão do script aponta para `/tmp`). O geoportal
  da SEMA-RS entrega cadeia TLS incompleta (falha de `local issuer
  certificate`); por isso o script baixa com contexto sem verificação —
  risco aceito só para esse download público, registrado aqui.
- **Sentinel-2:** Planetary Computer (Copernicus), consultado a cada execução.

Entradas externas (não versionadas):

- **BCRS25** shapefiles locais (cache de 2026-12-07):
  `~/.cache/orbee-poc-bcrs25/raw/Secao_1_Hidrografia/` (`Trecho_Drenagem_Ordem`,
  `Bacia_Hidrografica`). Licença no relatório/§Licença abaixo.
- **Base Hídrica SEMA** (campo `regime`): 96 ladrilhos (baixados em
  2026-12-08, reconferidos byte-idênticos em 2026-12-10). O cache de trabalho
  em `/tmp` já não existe; rebaixe com `--fetch-bh` para um diretório durável
  (`~/.cache/orbee-fase1/bh_tiles`).
- **Sentinel-2 L2A**: Planetary Computer STAC (Copernicus), estação seca
  2026-06-01/2026-08-31, melhor cena (menor nuvem) por tile MGRS;
  fallback de borda = mediana de 2026-08-01/02 (caminho do PoC).

```bash
# 1) ETAPA 1 — congela a lista ANTES de qualquer mascara
python select_reaches.py --out-dir ~/.cache/orbee-fase1/fase1-impl

# 2) ETAPA 2 — amostra de conferencia (10 trechos)
python build_fase1.py --frozen-dir ~/.cache/orbee-fase1/fase1-impl \
  --out-dir ~/.cache/orbee-fase1/fase1-impl/amostra --out-prefix amostra \
  --only-ids F1T0-6-10,F1T0-1-0,F1T0-16-0,F1T0-4-0,F1-669556-0,F1-676896-0,F1-674233-0,F1-4555-0,F1-39629-0,F1-671507-0

# 3) ETAPA 3 — lote dos 500 congelados (mesmos ids/hash)
python build_fase1.py --frozen-dir ~/.cache/orbee-fase1/fase1-impl --out-prefix lote500

# 4) figura + verificacao
python make_map.py
python verify_fase1.py            # lote versionado (padrao)
python verify_fase1.py --sample --results <amostra.csv>   # modo amostra
```

## Licença / privacidade

BCRS25: CC BY-NC 4.0 BR (IEDE/RS) + Termo de Compromisso SEMA-RS —
uso não comercial com crédito, base bruta não redistribuída (só derivados
pequenos versionados). Base Hídrica SEMA e polígono ANA: licenças
**pendentes de confirmação para publicação** (D11) — não trava o
processamento interno nem este PR draft; nenhum dado de comunidade,
localização de propriedade, credencial ou segredo nos artefatos.
Sentinel-2: Copernicus. Detalhes em [`CREDITOS.md`](../../CREDITOS.md)
(sem mudança neste PR) e no relatório da Fase 1.
