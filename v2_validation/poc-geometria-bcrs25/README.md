# PoC — geometria do canal e classe de APP (BCRS25)

Artefatos do PoC descrito em
[`docs/v6/poc-geometria-bcrs25.md`](../../docs/v6/poc-geometria-bcrs25.md) e na
spec v6 [`docs/v6/00-spec.md`](../../docs/v6/00-spec.md).

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `reaches_input.gpkg` | 10 linhas de entrada (BCRS25), EPSG:31982; camada `reaches_input` |
| `poc_geometria_bcrs25.gpkg` | saída: `reaches`, `channel`, `buffer`, `buffer_left`, `buffer_right`, `validation_points`, `validation_profiles` |
| `poc_geometria_bcrs25.csv` | 10 trechos: largura medida, classe, datas, erro e status |
| `poc_geometria_bcrs25.json` | método, fontes, cenas S2, resultados e limitações |
| `figura_poc_geometria_bcrs25.png` | 10 painéis + 3 pontos de validação |
| `build_poc.py` | pipeline S2 → canal → largura → classe → buffer → validação PAN |
| `fetch_bcrs.py` | gera `reaches_input.gpkg` a partir do shapefile BCRS25 |

## Dados externos (não versionados)

- **BCRS25 v1.0 (2018)** — `Trecho_Drenagem`, 1:25.000, SEMA/FEPAM.
  `http://ww2.fepam.rs.gov.br/bcrs25/Secao_1_Hidrografia.zip`.
  Licença: Termo de Compromisso de Uso SEMA-RS (crédito obrigatório; vedada
  comercialização sem autorização). O shapefile tem ~1,7 GB comprimido.
- **Sentinel-2 L2A** — 2026-08-01, Planetary Computer STAC (Copernicus).
- **CBERS-4A/WPM PAN 2 m** — 2026-07-19, cena
  `CBERS_4A_WPM_20260719_207_150_L4`, INPE BDC STAC (CC BY 4.0).
  As janelas PAN de 2 m usadas na validação são `pan_lajeado.npy`,
  `pan_forqueta.npy`, `pan_jacare.npy` (não versionadas; ~2–3 MB cada).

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
```

Sem as janelas PAN, rode `--skip-validation` para gerar só as camadas e a
figura; os números de validação do JSON/CSV não serão recalculados.

## Leitura dos resultados

- 5 principais: largura medida 72–189 m → classe **100 m**.
- 5 pequenos: largura medida 28–40 m → classe **50 m**; R10 é parcial.
- **Nenhum 30 m**; `larguraMed` não foi usado para classe.
- Validação PAN 2 m: mediana 6,0 m (R01), 9,1 m (R04) e 15,1 m (R06); máximo
  15,1 / 17,0 / 41,4 m. O aceite estrito no máximo não foi cumprido; ver a
  decisão de fallback no relatório.

## Atesto

`docs/v6/` e `v2_validation/` estão fora do domínio de
`atesto-gate-paths.txt`, mas `docs/atesto/` está dentro. A evidência do PoC
fica em `docs/atesto/poc-geometria-bcrs25/` (proof + review) e é gerada por:

```bash
atesto proof poc-geometria-bcrs25 -- \
  /tmp/opencode/poc-venv/bin/python v2_validation/poc-geometria-bcrs25/verify_poc.py
atesto review poc-geometria-bcrs25 --head HEAD --verdict APPROVED \
  --reviewer "DeepSeek V4.1 Flash (worker)" \
  --intent "PoC BCRS25: 10 trechos, 3+1 validações PAN, fallback conservador"
atesto check --slug poc-geometria-bcrs25
```

`verify_poc.py` é read-only: confere 10 reaches/channel/buffer/left/right,
classes 5×100 m e 5×50 m (nenhum 30 m), 4 pontos de validação (3 primários +
R09) e os números de erro. Não refaz a aquisição S2/PAN.

## Privacidade / licença

Não há credencial, token ou dado sensível nos artefatos. A BCRS25 não é CC;
os derivados versionados são pequenos (10 linhas e polígonos) e mantêm o
crédito à SEMA-RS. A PAN CBERS é CC BY 4.0; a figura é derivada e cita a
fonte no relatório.
