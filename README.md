# OrBee.Online

Portal de monitoramento ambiental com dados satelitais e validação
comunitária. O foco atual é a bacia do Taquari e a análise de mata ciliar.

## Estrutura

- `frontend/` — React + Vite, MapLibre/Mapbox, Tailwind e Supabase.
- `backend/` — FastAPI, API v1/v2, schema SQL, jobs NDVI e endpoints HLS.
- `v2_validation/` — notebooks, crosschecks e evidências dos gates da v2.
- `backend/data/` — artefatos versionados por bacia/versão, quando presentes.

## Frontend

O `node_modules` está versionado neste repo; `npm ci` pode alterar milhares de
arquivos rastreados. Se possível, use o ambiente já presente.

```bash
cd frontend
npm run dev
```

Se precisar reinstalar as dependências:

```bash
npm ci
```

As variáveis usadas pelo frontend são `VITE_API_URL`, `VITE_API_V2_URL`,
`VITE_V2_STATIC` e `VITE_V2_DATA` (veja `frontend/src/lib/apiV2.js`). Os
arquivos `frontend/.env.example` e `frontend/env.example` estão desatualizados;
não use como referência. Não commite segredos.

Verificação:

```bash
npm run build
```

O build estático do portal usa `VITE_V2_STATIC=1`.

## Metodologia v4 (Taquari, `latest`)

A v4 é a versão publicada por padrão em
`frontend/public/data/basins/basins.json` (`latest: v4`). Ela mede o NDVI
dentro do **buffer ripário de 200 m** (não no quadrado do centroide),
compara `risk` e o déficit do `no_regen` com a **baseline jun–ago/2023**,
usa a janela **jun–ago/2026** como `regen` atual (2025 fica em
`regen_2025`), publica confiança/intervalo por trecho e usa **bandas
relativas** (p90/p65/p25) em vez dos cortes absolutos 0.66/0.40/0.20, que
continuam em `band_cutoffs_absolute`. O texto consolidado fica no
`methods.json` de cada versão e no modal “Metodologia aberta” do portal.

- Relatório de impacto v3→v4 (score, rank, banda e top-20):
  [`v2_validation/relatorio_v3_v4.md`](v2_validation/relatorio_v3_v4.md).
- Validação final V1–V12:
  [`v2_validation/evidencias/taquari_v4_validacao.json`](v2_validation/evidencias/taquari_v4_validacao.json).
  O veredito global é FAIL porque o V7 (CBERS 2026) tem 0 PASS / 1 WARN /
  143 FAIL absolutos e Spearman 0.226; a consistência V1–V6 + V8–V12 fecha
  0 FAIL. Sem verdade de campo o escore é prospecção, não diagnóstico.
- Comandos e regras dos jobs:
  [`backend/jobs/README.md`](backend/jobs/README.md).

## Metodologia v5 (candidata congelada, pré-campo)

A v5 está congelada como **candidata** em `docs/v5/`; a v4 continua
`latest`. O relatório técnico/preprint consolidado (ticket #26) está em
[`docs/v5/10-relatorio-tecnico-v5.md`](docs/v5/10-relatorio-tecnico-v5.md),
com o pacote de reprodutibilidade em
[`v2_validation/repro_v5/`](v2_validation/repro_v5/). Sem campo, a v5 alega
validade convergente, reprodutibilidade e robustez — não acurácia.

A Fase 0 do programa v5 está documentada em [`docs/v5/`](docs/v5/README.md):
inventário de dados e licenças, harness de convergência com blocos espaciais,
protocolo de campo pré-registrado, template de kit e nota de congelamento da
v4. A v4 permanece publicada como `latest` e não é recalculada; a v5 nasce em
pasta nova. O harness fica em `backend/app/services/convergence.py` e
`backend/jobs/convergence_harness.py`, com testes em
`backend/tests/test_convergence.py`.

### Geometria ripária (prefactor #19)

O prefactor da Fase 2 fica em `backend/app/services/riparian_geometry.py`
(funções puras, sem rede/I/O), com testes em
`backend/tests/test_riparian_geometry.py`. As fórmulas e limiares publicados:

- **Faixa marginal** (Lei 12.651/2012, art. 4º, I), medida da margem do leito
  regular: leito `< 10 m` → 30 m; `10 a < 50 m` → 50 m; `50 a < 200 m` →
  100 m; `200 a < 600 m` → 200 m; `>= 600 m` → 500 m. Nos limites em que o
  texto legal se sobrepõe (50/200/600 m) prevalece a faixa maior.
- **Buffer aplicado à linha central** do rio (convenção OSM
  `waterway=river`): `largura/2 + faixa`. Sem largura declarada/legível, cai
  no **fallback fixo de 200 m** da linha (baseline da v4) — fallback de
  método, não faixa legal.
- **HAND**: `HAND(p) = z(p) - z(drenagem mais próxima)`, por distância
  euclidiana na grade (sem roteamento de fluxo). A máscara usa
  `HAND <= limiar`, com limiar obrigatório e declarado pelo método. DEM não
  finito vira NaN; sem drenagem válida, máscara vazia.
- **Máscaras**: buffer/máscara exigem grade em CRS projetado (metros); linha
  fora da grade contribui zero e linha parcial é recortada antes do buffer.

Detalhes, casos de borda e limitações:
[`docs/v5/05-geometria-riparia.md`](docs/v5/05-geometria-riparia.md). Teste:

```bash
python -m pytest backend/tests/test_riparian_geometry.py -q
```

### Geometria v5 (ticket #20, preview)

A v5-geometria integra HAND, buffer variável pela largura do leito, ANA/BHO
1:250.000 como base e OSM como fallback/largura/máscaras. O build fica em
`backend/jobs/build_v5_geometry.py`, o serviço em
`backend/app/services/v5_geometry.py`, os testes em
`backend/tests/test_v5_geometry.py` e
`backend/tests/test_build_v5_contract.py`, e o gate **V14** em
`backend/jobs/validate_basin.py`. O artefato publicado é
`backend/data/basins/taquari/v5-geometria/` (com `coverage.json` e
`ablation.json`) e o preview no seletor está em
`frontend/public/data/basins/taquari/v5-geometria/`.

A v4 continua `latest` no `basins.json`; a v5-geometria aparece como
`v5-geometria (preview)`. O relatório de cobertura/ablação fica em
[`v2_validation/relatorio_v4_v5_geometria.md`](v2_validation/relatorio_v4_v5_geometria.md)
e o método em [`docs/v5/06-geometria-v5.md`](docs/v5/06-geometria-v5.md).

### Sinal v5 (ticket #22, preview)

A v5-sinal integra Sentinel-1 RTC (VV/VH), NDMI/EVI/SAVI, série anual
2019–2026, gap-fill S2 → Landsat → interpolação curta e ablação
v5-geometria×v5-sinal. O build fica em
`backend/jobs/build_v5_signal.py`, o serviço em
`backend/app/services/v5_signal.py`, os testes em
`backend/tests/test_v5_signal.py` e
`backend/tests/test_build_v5_signal_contract.py`, e o gate **V15** em
`backend/jobs/validate_basin.py`. O artefato publicado é
`backend/data/basins/taquari/v5-sinal/` (com `coverage.json`,
`ablation.json` e `signal_series.json`) e o preview no seletor está em
`frontend/public/data/basins/taquari/v5-sinal/`.

A v4 continua `latest`; `v5-geometria` e `v5-sinal` aparecem com
`(preview)`. O relatório fica em
[`v2_validation/relatorio_v4_v5_sinal.md`](v2_validation/relatorio_v4_v5_sinal.md)
e o método em [`docs/v5/06-sinal-v5.md`](docs/v5/06-sinal-v5.md).

### Conectividade v5 (ticket #23, preview)

A v5-conectividade troca apenas o componente `connectivity`: entra floresta
MapBiomas em 1/5 km, distância ao fragmento mais próximo (mancha >= 1 ha) e
grafo de manchas com arestas <= 500 m; sai o vizinho-de-rio. Os pesos v4 e
os outros componentes ficam iguais. O build fica em
`backend/jobs/build_v5_connectivity.py`, o serviço em
`backend/app/services/v5_connectivity.py`, os testes em
`backend/tests/test_v5_connectivity.py` e
`backend/tests/test_build_v5_connectivity_contract.py`, e o gate **V16** em
`backend/jobs/validate_basin.py`. O artefato publicado é
`backend/data/basins/taquari/v5-conectividade/` (com `coverage.json`,
`ablation.json` e `connectivity_graph.json`) e o preview no seletor está em
`frontend/public/data/basins/taquari/v5-conectividade/`.

A v4 continua `latest`; `v5-geometria`, `v5-sinal` e `v5-conectividade`
aparecem com `(preview)`. O relatório fica em
[`v2_validation/relatorio_v4_v5_conectividade.md`](v2_validation/relatorio_v4_v5_conectividade.md)
e o método em [`docs/v5/07-conectividade-v5.md`](docs/v5/07-conectividade-v5.md).

### Portfólio e v5 final (tickets #24–#25)

A v5-portfolio troca só o componente `cost` pela heurística transparente de
acesso OSM + declive DEM + área restaurável e publica um portfólio top-20 sob
o orçamento do top-20 individual. A v5 final congela essa base, acrescenta o
Monte Carlo de pesos/insumos/geometria (seed 42), intervalos p5–p95 e rank
stability por trecho, e publica `freeze.json` com os hashes dos artefatos. A
v4 continua `latest`; a v5 é uma **candidata congelada** e nenhum peso/corte
muda sem v6. Build: `backend/jobs/build_v5_freeze.py`; serviço:
`backend/app/services/v5_freeze.py`; gate **V18** em
`backend/jobs/validate_basin.py`; relatório:
[`v2_validation/relatorio_v5_final.md`](v2_validation/relatorio_v5_final.md);
nota de congelamento:
[`docs/v5/09-congelamento-v5.md`](docs/v5/09-congelamento-v5.md).

### Modo campo (ticket #18)

O modo campo (ticket #18) é aditivo: `field.json` guarda acesso, `place`,
áreas protegidas e declive por trecho, e o portal ganhou as bases HOT/Topo,
export GPX/GeoJSON e kit imprimível. O build fica em
`backend/jobs/build_field.py`, o contrato em
[`docs/v5/05-modo-campo.md`](docs/v5/05-modo-campo.md) e os hashes congelados
da v4 não mudam.


## Backend

Requer Python 3.12 (o pin de `pydantic-core` não compila em 3.14).

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install pytest
pytest tests -q
```

Esse fluxo cobre os testes da API v2. O comando de entrada é `python main.py`
(ou `uvicorn main:app --reload --port 8000`), mas o `main.py` importa também
dependências opcionais (por exemplo, SQLAlchemy) e o pin atual de `supabase`
pode precisar de ajuste para o boot completo; trate isso como um trabalho
separado. Quando a API está no ar, ela expõe `/health` e `/docs`.

A configuração local usa `backend/.env`. O arquivo atual está versionado e
contém credenciais; não adicione novas chaves. A limpeza e a rotação do
conteúdo atual são um incidente separado.

## Dados e jobs

Os jobs batch ficam em `backend/jobs/` e não rodam no processo web. Eles geram
`reaches.geojson`, `summary.json`, `methods.json`, `manifest.json` e tiles SR
por bacia/versão. O detalhamento e os comandos estão em
[`backend/jobs/README.md`](backend/jobs/README.md).

## Créditos e licenças

> Fonte: SEMA-RS/FEPAM. Base Cartográfica do Estado do Rio Grande do Sul,
> escala 1:25.000 – BCRS25, versão 1.0, 2018. Licença CC BY-NC 4.0 BR.

A BCRS25 é usada com crédito, sem uso comercial; a base bruta não é
redistribuída. A Base Hídrica da SEMA (campo `Regime`) não declara
`licenseInfo` e está pendente de confirmação; só a tabela derivada de
atributos entra no repo. Detalhes, Termo de Compromisso, links, imagens e
regra de uso: [`CREDITOS.md`](CREDITOS.md).

## Deploy

O portal estático é publicado no GitHub Pages pelo workflow
`.github/workflows/deploy-pages.yml` em push para `main` que toque
`frontend/**` ou o próprio workflow (ou via `workflow_dispatch`):

- instala o frontend com `npm ci`;
- faz o build com `VITE_V2_STATIC=1 npm run build -- --base=/orbee.online/`;
- publica `frontend/dist` com fallback SPA para `/bacias`.

## Validação

`v2_validation/` guarda notebooks, crosschecks e evidências dos gates da v2.
Veja [`v2_validation/README.md`](v2_validation/README.md).
