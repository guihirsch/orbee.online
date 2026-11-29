# Inventário de dados e licenças — metodologia v5

**Ticket:** #16 (Fase 0) · **Spec:** #15 · **Status:** versionado; versões
efetivamente baixadas devem ser registradas no `manifest.json` da v5.

Este inventário responde, para cada dataset do programa v5: **fonte**,
**licença**, **cobertura**, **limitação** e **onde entra no plano**. Ele não
baixa nem redistribui dado bruto; define o que pode ser usado, como citar e
onde cada camada toca o índice.

Regra de ouro: **mapa independente é referência, não verdade**. A v5 pode
alegar validade convergente, reprodutibilidade e robustez; acurácia só depois
do protocolo de campo (`01-protocolo-campo.md`).

## Resumo

| Dataset | Produto/versão | Licença | Cobertura | Papel na v5 | Limitação principal |
|---|---|---|---|---|---|
| MapBiomas | Coleção mais recente no início da Fase 1 (Coleção 10 em 2025; registrar a baixada) | CC BY 4.0 | Brasil, 1985–ano mais recente, 30 m, anual | Referência de cobertura/transição (Fase 1); máscaras e conectividade (Fases 2 e 4) | Anual, classes generalizadas, pastagem/nativa confundem; não é verdade de campo |
| MapBiomas Alerta | Alertas validados, atualização semanal | Creative Commons (a FAQ oficial cita CC; o guia cita CC BY-SA — **confirmar versão antes de publicar derivado**) | Brasil, todos os biomas, série recente (confirmar primeiro ano) | Precisão de Urgente/Alta contra alerta (Fase 1) | Alerta é positivo enviesado a eventos visíveis; não mede recall; laudo/licença por versão |
| GLAD Alerts | UMD/GLAD via Global Forest Watch | CC BY 4.0 | Trópicos úmidos, semanal, 30 m | Complemento de alerta onde houver cobertura (Fase 1) | Pode não cobrir a Mata Atlântica gaúcha; perda de dossel, não degradação |
| RADD | WUR via Global Forest Watch | CC BY 4.0 | ~31 países tropicais, 10 m, Sentinel-1, 2020+ | Complemento de alerta all-weather (Fase 1) | Cobertura regional a confirmar; detecta distúrbio de dossel, não degradação fina |
| Hansen/GFW | Global Forest Change, versão anual mais recente | CC BY 4.0 | Global, 2001–ano mais recente, 30 m, anual | Rank/sobreposição com perda florestal (Fase 1); série longa (Fase 3) | Define "tree cover" próprio; anual; não separa degradação de corte raso |
| SOS Mata Atlântica | Atlas dos Remanescentes Florestais + SAD Mata Atlântica | **Sem licença aberta explícita no site**; uso com citação e autorização para redistribuir | Mata Atlântica, 1985–edição mais recente (2024–2025), 30 m | Rank/sobreposição com perda/ganho (Fase 1) | Licença/redistribuição pendente; unidade mínima de mapeamento; foco no bioma |
| CAR/SICAR | Consulta pública por município/UF | Dado público com **restrições de privacidade (LGPD)**; sem licença aberta para redistribuir imóveis | Brasil, imóveis rurais autodeclarados | Sobreposição agregada com APP legal (Fase 1); contexto (Fase 2) | Autodeclarado, incompleto/desatualizado; nunca publicar limite ou dado de propriedade |
| ANA/BHO | BHO 2017 multiescalas (5k/50k/250k) + limite de bacia | Dados abertos ANA (sem restrição de licença declarada; citar a fonte) | Brasil, rede unifilar topologicamente consistente | Hidrografia primária e buffer variável (Fase 2); comparação com OSM | Unifilar (sem largura); escala/posição variam; pode estar defasada |
| Copernicus DEM | GLO-30 Public (2024_1 ou mais recente) | Licença COPERNICUS DEM GLO-30 (livre, aberta, inclusive comercial, com atribuição) | Global, ~30 m | HAND e declive (Fases 1b e 2) | DSM: inclui dossel/edificações; erro vertical e em vale estreito |
| FABDEM | V1-2 | CC BY-NC-SA 4.0 | Global, ~30 m | Alternativa DTM para HAND (Fase 2) | **Não comercial**; produção exige licença Fathom; ShareAlike |
| Sentinel-1 | GRD IW VV/VH | Termos Copernicus Sentinel (livre, total e aberto; atribuição) | Global, 2014+, 6–12 dias, 10 m | Sinal SAR e preenchimento de lacunas (Fase 3) | Speckle, distorção de terreno, saturação em mata densa |
| Sentinel-2 | L2A | Termos Copernicus Sentinel (livre, total e aberto; atribuição) | Global, 2015+, ~5 dias, 10/20/60 m | Baseline da v4 e sinal óptico (Fases 1 e 3) | Nuvem/sombra, saturação de NDVI, mistura de pixels |
| Landsat | 5/7/8/9 Collection 2 | Domínio público (USGS/NASA) | Global, 1984+, 16 dias, 30 m | Série longa e gap-fill (Fase 3) | Resolução grosseira para APP; nuvens; harmonização entre sensores |
| OSM | Extrato Overpass/osmxn + tiles HOT/Topo | ODbL 1.0 (dados); tiles com licença do provedor | Global, completude variável, edição contínua | Contexto/acesso/hidrografia/máscaras (Fases 1, 1b e 2) | Não é verdade ecológica nem APP legal; rural esparso; política de tiles |

## Fichas

### MapBiomas (cobertura e uso da terra)

- **Fonte:** Projeto MapBiomas, `brasil.mapbiomas.org` e
  `data.mapbiomas.org`; Coleção mais recente disponível no início da Fase 1
  (Coleção 10 no fechamento deste inventário). Registrar coleção, ano e
  checksum no manifest.
- **Licença:** Creative Commons CC BY 4.0, com atribuição. Formato de citação
  do projeto: “Projeto MapBiomas – Coleção X do Mapeamento Anual de Cobertura
  e Uso da Terra do Brasil, acessado em [data]”.
- **Cobertura:** Brasil, 1985 até o ano mais recente da coleção, 30 m, anual.
- **Limitação:** classificação anual (não é janela sazonal); pastagem,
  silvicultura e vegetação secundária podem se confundir; a legenda não é
  verdade de campo e a acurácia varia por classe/região. Comparar com as
  janelas jun–ago da v4 exige alinhar o ano e declarar a defasagem; não fazer
  pixel-a-pixel fora do ano.
- **Onde entra:** Fase 1 (IoU/matriz de confusão banda × classe/transição;
  % de Urgente sobre pastagem/desmatamento; % de Baixa sobre floresta
  estável); Fase 2 (máscaras de água/urbano e classes não restauráveis);
  Fase 4 (conectividade de paisagem e % de floresta em 1/5 km).
- **Regra:** usar como referência independente e contexto; divergência com
  OSM é resultado, não erro a corrigir.

### Alertas (MapBiomas Alerta, GLAD e RADD)

- **Fontes:** MapBiomas Alerta (`alerta.mapbiomas.org`); GLAD Alerts
  (Universidade de Maryland) e RADD (Wageningen University) via Global Forest
  Watch (`data.globalforestwatch.org`).
- **Licenças:** MapBiomas Alerta sob Creative Commons (a FAQ oficial cita CC;
  o guia de boas práticas cita CC BY-SA — confirmar a versão no download e
  tratar como **ShareAlike** até decisão jurídica). GLAD e RADD: CC BY 4.0.
- **Cobertura:** MapBiomas Alerta cobre o Brasil e todos os biomas, com
  validação em imagens de alta resolução e atualização semanal. GLAD é
  desenhado para trópicos úmidos (30 m, semanal) e pode não cobrir a Mata
  Atlântica gaúcha. RADD usa Sentinel-1 (10 m) em ~31 países tropicais; a
  cobertura para o RS deve ser confirmada no footprint antes de entrar no
  relatório.
- **Limitação:** alerta é **positivo**, não verdade completa. Sistemas
  diferentes têm limiares, atrasos e vieses (eventos grandes/visíveis são
  mais detectados). Por isso a Fase 1 mede **precisão** de Urgente/Alta
  contra alerta, não recall. A série é curta e a data do alerta precisa ser
  compatível com a janela (baseline 2023, regen 2026).
- **Onde entra:** Fase 1, precisão de alerta por banda e por bloco; GLAD/RADD
  entram só onde o footprint cobre e como complemento, nunca substituindo
  MapBiomas Alerta/SAD Mata Atlântica.
- **Regra:** reportar a fonte e a data de cada alerta; não somar alertas de
  sistemas diferentes como se fossem independentes sem declarar a
  sobreposição.

### Hansen/GFW (perda florestal)

- **Fonte:** Hansen et al., Global Forest Change, via Global Forest Watch
  (`data.globalforestwatch.org`); usar a versão anual mais recente e registrar
  o número da versão.
- **Licença:** CC BY 4.0.
- **Cobertura:** global, 2001 até o ano mais recente, 30 m, anual.
- **Limitação:** “tree cover” é definido pelo produto (limiar de dossel), não
  é a mesma classe do MapBiomas; é perda anual, não degradação; erros em
  floresta seca, borda e pequenas clareiras. Não serve para medir ganho.
- **Onde entra:** Fase 1, rank/sobreposição com perda (Spearman, tau-b,
  top-k); Fase 3, série longa e contexto de tendência.
- **Regra:** alinhar o ano da perda à janela; não comparar 2026 (parcial) com
  ano fechado sem declarar.

### SOS Mata Atlântica (Atlas e SAD)

- **Fonte:** Fundação SOS Mata Atlântica/INPE, Atlas dos Remanescentes
  Florestais da Mata Atlântica; SAD Mata Atlântica (SOS/MapBiomas/Arcplan).
- **Licença:** **não há licença aberta explícita** no portal. Usar com citação
  da fonte para análise interna e **pedir autorização antes de redistribuir**
  camadas ou derivados públicos. Registrar a resposta no processo.
- **Cobertura:** Mata Atlântica, 1985 até a edição mais recente (2024–2025 no
  fechamento); 30 m; SAD com alertas recentes. Unidade mínima de mapeamento
  declarada no relatório (confirmar na edição usada).
- **Limitação:** foco no bioma e no que o método do Atlas detecta; não cobre
  o Brasil inteiro; a série e a unidade mínima não são idênticas às do
  MapBiomas/Hansen. A licença impede assumir publicação de derivado.
- **Onde entra:** Fase 1, rank/sobreposição com perda/ganho na Mata Atlântica;
  complemento ao Hansen. SAD pode complementar alertas onde a cobertura for
  adequada.
- **Regra:** usar métricas agregadas (rank, sobreposição) e não redistribuir a
  camada sem autorização.

### CAR/SICAR (APP legal e contexto fundiário)

- **Fonte:** SICAR/Consulta Pública (`consulta.car.gov.br`), por município/UF;
  bases estaduais podem complementar.
- **Licença:** dado público para consulta, mas contém informação de imóvel e
  titular; **não é licença aberta para redistribuir**. Tratar sob LGPD.
- **Cobertura:** imóveis rurais autodeclarados no Brasil; cobertura e
  atualização desiguais; APP e Reserva Legal declaradas podem estar ausentes,
  erradas ou desatualizadas.
- **Limitação:** autodeclaração não é validação; sobreposição com APP legal é
  aproximação, não diagnóstico fundiário; nunca publicar limite, código ou
  atributo de propriedade no payload.
- **Onde entra:** Fase 1, sobreposição **agregada** com APP declarada (por
  bloco ou recorte com k mínimo); Fase 2, contexto de APP legal para máscaras
  e comparação de geometria.
- **Regra:** processar localmente, publicar só agregados (sem geometria de
  imóvel); definir k mínimo (pendência abaixo) e suprimir células pequenas.

### ANA/BHO e limite de bacia

- **Fonte:** ANA, Base Hidrográfica Ottocodificada 2017 multiescalas
  (`dadosabertos.ana.gov.br`, GeoNetwork/SNIRH); limite de bacia IBGE/ANA.
- **Licença:** dados abertos ANA, sem restrição de licença declarada; citar a
  fonte. Metadados de algumas bases estaduais derivadas indicam domínio
  público; confirmar no conjunto efetivamente baixado.
- **Cobertura:** Brasil, rede unifilar topologicamente consistente, escalas
  1:5.000/1:50.000/1:250.000 conforme a base; Taquari deve usar a escala mais
  detalhada disponível.
- **Limitação:** representação unifilar (sem largura), posição e generalização
  dependem da escala; pode estar defasada em relação a imagens recentes. Não
  substitui levantamento de campo para largura/banco.
- **Onde entra:** Fase 2, hidrografia primária, buffer variável por largura e
  bacia + afluentes; OSM como fallback/comparação; Fase 1b, contexto de
  acesso e navigação.
- **Regra:** comparar deslocamento ANA × OSM; declarar a escala e o erro
  posicional esperado; não misturar as duas sem indicar a fonte por trecho.

### Copernicus DEM e FABDEM

- **Fontes:** Copernicus DEM GLO-30 Public (ESA/DLR/Airbus) e FABDEM V1-2
  (University of Bristol).
- **Licenças:** Copernicus DEM sob a licença COPERNICUS DEM GLO-30 (livre,
  aberta, inclusive comercial, com atribuição “© DLR e.V. 2010-2014 and
  © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the
  European Union and ESA; all rights reserved”). FABDEM sob CC BY-NC-SA 4.0
  (**não comercial**; licença comercial separada com a Fathom).
- **Cobertura:** global, ~30 m; Copernicus GLO-30 é DSM; FABDEM é DTM com
  floresta/edificações removidas.
- **Limitação:** GLO-30 inclui dossel e edificações — HAND sobre mata pode
  ficar enviesado; erro vertical e em vale estreito. FABDEM reduz esse viés,
  mas a licença NC impede uso comercial sem contrato. Nenhum dos dois resolve
  batimetria ou margem vertical.
- **Onde entra:** Fase 2, HAND e faixa ripária; Fase 1b/4, declive e
  custo/acesso.
- **Regra:** Copernicus GLO-30 é o padrão de produção; FABDEM só em análise
  não comercial ou após licença. Comparar limiares de HAND e reportar
  sensibilidade.

### Sentinel-1 (SAR)

- **Fonte:** Copernicus Sentinel-1, GRD IW VV/VH, via Copernicus Data Space
  ou Planetary Computer.
- **Licença:** Termos e condições Copernicus Sentinel: acesso livre, total e
  aberto, inclusive comercial, com atribuição (“Contains modified Copernicus
  Sentinel data [ano]”).
- **Cobertura:** global, 2014+, revisita 6–12 dias, 10 m (GRD).
- **Limitação:** speckle, distorção geométrica/radiométrica por terreno,
  sombra/layover em relevo; C-band satura em mata muito densa; não mede
  umidade de dossel diretamente sem correção. Exige correção de terreno e
  normalização de ângulo.
- **Onde entra:** Fase 3, sinal VV/VH, RVI e preenchimento de lacunas de
  nuvem; ablação geometria × sinal.
- **Regra:** processar em COG por bacia, registrar órbita/ângulo e não
  comparar cenas sem correção; SAR é complemento ao óptico, não substituto
  cego.

### Sentinel-2 (óptico)

- **Fonte:** Copernicus Sentinel-2 L2A, via Copernicus/Planetary Computer.
- **Licença:** Termos Copernicus Sentinel (livre, aberto, com atribuição).
- **Cobertura:** global, 2015+, ~5 dias com S2A/B/C, 10/20/60 m; a v4 usa
  10 m e janelas jun–ago.
- **Limitação:** nuvem/sombra (especialmente no sul do Brasil), saturação de
  NDVI em mata densa, mistura de pixels na faixa ripária, correção atmosférica
  e geoalinhamento. A série 2019–2026 tem falhas de cena.
- **Onde entra:** baseline e janelas da v4 (Fase 1); NDVI/NDMI/EVI/SAVI e
  cobertura fracionária (Fase 3).
- **Regra:** manter `cloud_max`, composição e janelas publicados; reportar
  `valid_fraction`; não esconder cena ausente com zero.

### Landsat

- **Fonte:** USGS/NASA, Landsat 5 TM, 7 ETM+, 8/9 OLI, Collection 2.
- **Licença:** domínio público (USGS); atribuição recomendada.
- **Cobertura:** global, 1984+, revisita 16 dias, 30 m (térmico 100 m).
- **Limitação:** 30 m é grosseiro para APP de 30 m; nuvens e sombras;
  diferenças de banda/calibração entre sensores exigem harmonização; não
  substitui Sentinel-2 em detalhe.
- **Onde entra:** Fase 3, série longa 2019–2026, tendência/quebra e gap-fill
  quando S2/S1 faltam.
- **Regra:** harmonizar reflectância e declarar sensor/Collection; usar como
  contexto temporal, não como verdade de borda.

### OpenStreetMap (OSM)

- **Fonte:** dados OSM via Overpass/osmxn, extrato por bacia com data; estilos
  HOT e OpenTopoMap para campo; tiles de provedor ou self-host.
- **Licença:** dados sob ODbL 1.0, atribuição “© OpenStreetMap contributors”;
  bases derivadas podem herdar ShareAlike. Tiles têm licença do estilo e
  política de uso do provedor (HOT/OpenTopoMap/provedor comercial); não usar
  `tile.openstreetmap.org` em escala nem raspar o seletor de camadas.
- **Cobertura:** global, completude muito variável; rural gaúcho tende a ser
  esparso e desatualizado; edição contínua.
- **Limitação:** OSM **não é verdade ecológica nem APP legal**. `landuse`
  pode estar ausente/errado; hidrografia pode ter deslocamento; `width` é
  incomum. Comparar com MapBiomas/ANA e reportar completude.
- **Onde entra:** Fase 1, `landuse` só como contexto; Fase 1b, acesso
  (`highway=track/unclassified/service`, `bridge`), `place` e
  `protected_area`; Fase 2, hidrografia fallback e máscaras de infraestrutura;
  Fase 4, custo/acesso. Tiles HOT/Topo no modo campo.
- **Regra:** cachear Overpass por bacia com data; atribuir ODbL; não publicar
  derivado OSM sem compatibilidade; separar camada OSM das camadas
  ecológicas.

## Licenças — implicações operacionais

| Família | O que permite | O que exige | Risco para o portal |
|---|---|---|---|
| CC BY 4.0 (MapBiomas, Hansen, GLAD, RADD) | Uso, adaptação e redistribuição, inclusive comercial | Atribuição e indicação de modificações | Baixo, desde que a atribuição apareça no método/relatório |
| CC BY-SA (MapBiomas Alerta, se confirmado) | Uso e adaptação | Atribuição + compartilhar derivado sob a mesma licença | Médio: derivado público pode contaminar a licença; isolar ou publicar só agregados |
| ODbL 1.0 (OSM) | Uso e adaptação | Atribuição + ShareAlike de base derivada | Médio: camada de acesso derivada pode precisar de ODbL; manter separável |
| CC BY-NC-SA 4.0 (FABDEM) | Uso não comercial | Atribuição + ShareAlike + não comercial | Alto para produto comercial; usar Copernicus DEM ou licenciar |
| Domínio público (Landsat; ANA conforme metadados) | Uso livre | Atribuição recomendada | Baixo |
| Dado público com privacidade (CAR) | Consulta e análise | LGPD; não publicar imóvel/titular | Alto se geometria ou atributo vazar; só agregado |
| Sem licença aberta (SOS) | Consulta/análise com citação | Autorização para redistribuir | Médio: pedir autorização antes de publicar camada/figura derivada |
| Termos Copernicus (S1/S2) | Uso livre, total e aberto | Atribuição e cumprimento dos termos | Baixo |

**Atribuições mínimas no relatório/UI:** MapBiomas (coleção e ano), MapBiomas
Alerta (data), Hansen/GFW (versão), GLAD/RADD (fonte e data), SOS (edição),
ANA (base/escala), Copernicus DEM, “Contains modified Copernicus Sentinel
data [ano]”, USGS/NASA Landsat, “© OpenStreetMap contributors” e o provedor
dos tiles.

## Governança, cache e reprodutibilidade

- **Pinagem:** cada build v5 registra no `manifest.json` o dataset, a
  versão/coleção, a data de download, o checksum SHA-256 e a licença/
  atribuição. Versão não pinada não entra em artefato publicado.
- **Cache:** dados brutos e COG ficam fora do git (ver
  `backend/data/.gitignore`); Overpass/OSM é cacheado por bacia com data e
  caixa; derivados agregados e relatórios versionados entram no repo.
- **Privacidade:** CAR e qualquer dado de imóvel são processados localmente;
  o payload público só recebe agregados por bloco/recorte com k mínimo. Fotos
  e fichas de campo não contêm nome de proprietário, placa ou rosto.
- **Licença de saída:** métricas e relatórios produzidos pelo projeto podem
  ser publicados pelo projeto; camadas derivadas de terceiros mantêm a
  licença de origem e a atribuição. Antes de publicar figura que sobrepõe
  camadas, revisar a tabela acima.

## Decisões pendentes

1. **MapBiomas Alerta:** confirmar a versão da licença (CC BY vs CC BY-SA) e
   se o derivado publicado (métricas por trecho) é obra derivada. Até lá,
   publicar apenas agregados e manter a camada separada.
2. **SOS Mata Atlântica:** solicitar autorização formal para usar e publicar
   métricas/figuras derivadas; registrar a resposta.
3. **CAR:** definir o k mínimo de agregação e o recorte (bloco de 5 km? bacia?
   município?) para sobreposição com APP sem reidentificação.
4. **FABDEM:** decidir se o projeto é não comercial; se não for, comprar
   licença ou usar somente Copernicus DEM.
5. **Tiles:** escolher provedor (MapTiler/Thunderforest/Stadia/self-host) e
   registrar atribuição/política; HOT é base, OpenTopoMap é alternative de
   relevo.
6. **Escala ANA/BHO:** confirmar a escala disponível para a bacia do Taquari
   e o erro posicional esperado antes de usá-la como primária.
7. **GLAD/RADD:** confirmar o footprint para a Mata Atlântica/RS; se não
   cobrir, registrar a ausência e não reportar zero.
8. **Versões:** fixar as versões de MapBiomas, Hansen, SOS e SAD no primeiro
   build v5 e não trocar no meio da Fase 1.

## Verificação

O inventário é documental; a checagem automática do harness é a dos testes
`backend/tests/test_convergence.py`. O congelamento dos artefatos v4 está em
`03-congelamento-v4.md`.
