# PoC — geometria do canal e classe de APP (BCRS25)

Artefatos do PoC descrito em
[`docs/v6/poc-geometria-bcrs25.md`](../../docs/v6/poc-geometria-bcrs25.md), na
spec v6 [`docs/v6/00-spec.md`](../../docs/v6/00-spec.md) e na decisão
[`docs/v6/geometria.md`](../../docs/v6/geometria.md).

**Decisão aplicada:** 5 rios principais com **classe 100 m**; 5 cursos
pequenos **sem classe APP**, com buffer **25 m exploratório** (não legal).
Nenhum 30 m ou 50 m legal. R10 (Estrela) não teve água detectada.

**Filtro de regime (IN SEMA 06/2026):** aplicado aos **144 trechos da v4**
antes da classe. Resultado: **140 Permanente/Temporário, 4 desconhecidos,
0 efêmeros**; APP devida **2534,95 ha** vs potencial **80,00 ha** sobre a
base APP da v4 (2614,95 ha, buffer de 200 m). A classe dos 10 trechos do PoC
não mudou.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `reaches_input.gpkg` | 10 linhas de entrada (BCRS25), EPSG:31982; camada `reaches_input` |
| `poc_geometria_bcrs25.gpkg` | `reaches`, `channel`, `buffer`, `buffer_left`, `buffer_right`, `validation_points`, `validation_profiles` |
| `poc_geometria_bcrs25.csv` | 10 trechos: largura, classe (100 m ou vazio), buffer, status, validação do dono |
| `poc_geometria_bcrs25_validacao_dono.csv` | teste 2 m independente: Taquari 2,0/20; Antas 2,0/35; Castelhano 107/123 |
| `poc_geometria_bcrs25.json` | método, fontes, cenas, resultados, `validation_owner`, limitações |
| `figura_poc_geometria_bcrs25.png` | 10 painéis; verde = 100 m legal, laranja tracejado = 25 m exploratório |
| `poc_regime_144.csv` | 144 trechos da v4 com regime, fonte/data/confiança, APP devida/potencial |
| `poc_regime_144.json` | método, consulta à Base Hídrica, resumo, lacunas de cobertura e 144 linhas |
| `build_poc.py` | pipeline S2 → canal → largura → classe/buffer → validação PAN |
| `fetch_bcrs.py` | gera `reaches_input.gpkg` a partir do shapefile BCRS25 |
| `compute_regime.py` | consulta o campo `Regime` da Base Hídrica e grava os 144 trechos |
| `verify_poc.py` | verificação read-only usada como prova Atesto |

## Dados externos (não versionados)

- **BCRS25 v1.0 (2018)** — `Trecho_Drenagem`, 1:25.000, SEMA/FEPAM.
  `http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip`.
  Licença: CC BY-NC 4.0 BR (IEDE/RS) + Termo de Compromisso de Uso SEMA-RS
  (crédito obrigatório; vedada comercialização sem autorização); base bruta
  não redistribuída. O shapefile tem ~1,7 GB comprimido.
- **Base Hídrica SEMA — regime (2026-08)** — camada
  `Trecho_drenagem_IN_SEMA_06_2026`, campo `regime`
  (`Permanente ou Temporário` / `Desconhecido`), no FeatureServer
  `https://geoportal.sema.rs.gov.br/server/rest/services/DRHS/Trecho_drenagem_IN_SEMA_06_2026/FeatureServer/0`.
  Consulta de 2026-12-08; a camada bruta não é versionada. O serviço não
  declara `licenseInfo`: uso não comercial com crédito, sem redistribuir a
  camada bruta, licenciamento pendente de confirmação da SEMA.
- **Sentinel-2 L2A** — 2026-08-01, Planetary Computer STAC (Copernicus).
- **CBERS-4A/WPM PAN 2 m** — 2026-07-19, cena
  `CBERS_4A_WPM_20260719_207_150_L4`, INPE BDC STAC (CC BY 4.0).
  As janelas PAN de 2 m usadas na validação do worker são `pan_lajeado.npy` e
  `pan_forqueta.npy` (não versionadas; ~2–3 MB cada).

## Rodar

```bash
# 1) ambiente (fora do repo)
uv venv /tmp/opencode/poc-venv --python 3.13
uv pip install --python /tmp/opencode/poc-venv/bin/python \
  numpy rasterio geopandas shapely pyproj pyogrio pystac-client \
  planetary-computer stackstac rioxarray xarray dask scipy scikit-image \
  matplotlib pandas requests tqdm remotezip

# 2) BCRS25 -> reaches_input.gpkg
python fetch_bcrs.py --raw-dir /caminho/para/poc-geometria-bcrs25

# 3) PoC (S2 via STAC; PAN local em --pan-dir)
python build_poc.py \
  --raw-dir /caminho/para/poc-geometria-bcrs25 \
  --pan-dir /caminho/para/poc-geometria-bcrs25/work

# 3) regime (consulta a Base Hídrica; cache fora do repo)
python compute_regime.py

# 4) verificação e gate
python verify_poc.py
atesto check --slug poc-geometria-bcrs25
```

Sem as janelas PAN, rode `--skip-validation` para gerar só as camadas e a
figura; os números de validação do worker não serão recalculados. O teste 2 m
do dono é incorporado como números fornecidos em `poc_geometria_bcrs25_validacao_dono.csv`.

## Leitura dos resultados

- 5 principais: largura medida 72–189 m → **classe 100 m**.
- 5 pequenos: 4 máscaras fragmentadas (0,23–1,23 ha) + 1 sem água → **sem
  classe APP**; buffer 25 m exploratório.
- **Nenhum 30 m ou 50 m legal**; `larguraMed` não foi usado para classe.
- Teste do dono: Taquari 2,0/20 e Antas 2,0/35 aprovados; Castelhano
  107/123 falhou.
- Validação do worker: Taquari 6,0/15,1 m; Forqueta 9,1/17,0 m (mediana/máximo).
- Regime (144 trechos da v4): 140 Permanente/Temporário, 4 desconhecidos,
  0 efêmeros; APP devida 2534,95 ha vs potencial 80,00 ha (base 2614,95 ha).
  Os 4 desconhecidos são trechos que cruzam segmento `Desconhecido`; ficam
  pendentes por inteiro. A cobertura deixa 25 segmentos nomeados Rio Taquari
  (11,02 km) fora dos 144.

## Atesto

`docs/v6/` e `v2_validation/` estão fora do domínio de
`atesto-gate-paths.txt`, mas `docs/atesto/` está dentro. A evidência do PoC
fica em `docs/atesto/poc-geometria-bcrs25/` (proof + review) e é gerada por:

```bash
atesto proof poc-geometria-bcrs25 -- \
  /tmp/opencode/poc-venv/bin/python v2_validation/poc-geometria-bcrs25/verify_poc.py
atesto review poc-geometria-bcrs25 --head HEAD --verdict APPROVED \
  --reviewer "DeepSeek V4.1 Flash (worker)" \
  --intent "PoC BCRS25: 5x100 m, 5 pequenos sem classe, buffer 25 m exploratório"
atesto check --slug poc-geometria-bcrs25
```

`verify_poc.py` é read-only: confere 5×100 m + 5 sem classe, buffers 100/25 m,
ausência de 30/50 m legais, 2 validações do worker, os 3 números do teste do
dono e o regime dos 144 (140/4/0, áreas, fonte/data/confiança, cobertura e
10 trechos do PoC inalterados). Não refaz a aquisição S2/PAN nem a consulta
à Base Hídrica.

## Privacidade / licença

Não há credencial, token ou dado sensível nos artefatos. A BCRS25 tem
CC BY-NC 4.0 BR (IEDE/RS) + Termo de Compromisso de Uso SEMA-RS: uso não
comercial com crédito e base bruta não redistribuída. Os derivados
versionados são pequenos (10 linhas e polígonos) e mantêm o crédito à
SEMA-RS. A PAN CBERS é CC BY 4.0 e o Sentinel-2 é Copernicus; a figura é
derivada e cita a fonte no relatório. A Base Hídrica da SEMA não é
versionada: o repo guarda só a tabela derivada de atributos dos 144 trechos;
o serviço não declara `licenseInfo`, o uso é não comercial com crédito e o
licenciamento está pendente. Textos, links e regra de uso em
[`CREDITOS.md`](../../CREDITOS.md).
