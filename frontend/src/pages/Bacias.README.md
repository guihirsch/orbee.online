# Página /bacias — smoke manual (F3-5)

Sem harness JS no repo para páginas com mapa; este roteiro é a verificação.

Pré-requisito: backend rodando com artefatos F1
(`backend/jobs/build_basin.py --basin pardo --synthetic 8 --out backend/data/basins/pardo/v1`
gera fixture válida) e `VITE_API_V2_URL=http://localhost:8000/api/v2`.

1. Abra `/bacias` **deslogado** → mapa carrega, trechos coloridos por banda,
   sem tela branca; com API fora → banner de erro legível.
2. Troque bacia/versão e filtre "Alta ou maior" → só trechos Alta/Urgente.
   Com `basins.json` da v4, a versão `v4` abre por padrão (`latest: v4`) e o
   seletor não mostra mais o sufixo `(preview)` na v4; `v5-geometria`,
   `v5-sinal`, `v5-conectividade` e `v5-portfolio` aparecem com `(preview)`
   e a v4 continua `latest`. Em v1–v3, a legenda não diz "relativas" e o
   painel não mostra baseline/confiança v4.
3. Clique num trecho → painel com score, badge de confiança (baixa/média/
   alta) com `n_cenas_min`, cobertura válida e `score_ci` [p05, p95], barras
   dos 5 componentes, série baseline/pré/pós/regen 2026, técnica sugerida e
   versão da metodologia. Em `v5-sinal`, aparece também o bloco "Sinal
   2019–2026" com NDMI/EVI/SAVI, SAR RVI, tendência Theil–Sen, gap-fill e a
   série anual NDVI. Em `v5-conectividade`, aparece o bloco "Conectividade
   da paisagem" com floresta em 1/5 km, distância ao fragmento, manchas/
   componentes e o valor do componente (maior = mais isolado). Em
   `v5-portfolio`, aparecem também "Acesso e custo" (distância à via OSM,
   declive DEM, custo relativo e componente) e o selo "Portfólio #n".
4. Com build SR: toggle "SR 2,5 m" habilita após selecionar trecho com SR;
   opacidade ajusta o overlay; sem SR → toggle desabilitado com tooltip.
5. "Baixar GeoJSON do trecho" → arquivo `<reach_id>.geojson` válido.
6. "Adotar este trecho" deslogado → abre login; após login, registra
   observation e mostra aviso verde.
7. "Metodologia" → modal com texto e pesos somando 100%; baseline, janelas e
   confiança só aparecem quando a versão os declara (v1–v3 mantêm o texto
   antigo, sem janelas hard-coded 2023/2026).
8. Em `v5-portfolio`, o painel "Portfólio top-20" mostra orçamento, custo,
   área, ganho vs top-20 individual, pares adjacentes e a lista de trechos;
   clicar num item seleciona o trecho no mapa/painel e o toggle "Portfólio"
   destaca os selecionados em âmbar.
9. `npm run build` verde (chunk >500 kB é aviso pré-existente do bundle).
