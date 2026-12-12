# 03 — Descriptor do conjunto de dados (v6)

**Base:** `main` @ `67fa03dc` (v6.1) · **Versão do conjunto:** 6.1 (candidata) · **Data:** 12/12/2026
**Escopo:** bacia Taquari-Antas (RS) · **Unidade:** sub-trecho de 1 km (Tier 1) ou componente fundido (Tier 0)

Este documento descreve o que existe, o que significa cada variável, de onde
veio, sob que licença e como citar. Ele é a ponte entre o dado e quem quer
reusá-lo.

---

## 1. Arquivos

| Arquivo | Conteúdo | Linhas / tamanho |
|---|---|---:|
| `v2_validation/fase1-500/fase1_500.csv` | lote final: 500 trechos com largura, classe e incerteza | 500 linhas × 43 colunas |
| `v2_validation/fase1-500/fase1_500.json` | resumo do lote: cenas por tile, contagens, sensibilidade | — |
| `v2_validation/fase1-500/fase1_lista_congelada.csv` | lista congelada **antes** de qualquer máscara (ids, tier, ordem, regime, SHA-1 do WKT) | 500 linhas |
| `v2_validation/fase1-500/cadastro_exclusoes_ordem12.csv` | pais de ordem 1–2 ≥ 1 km fora dos 500, com motivo | 9.047 linhas |
| `v2_validation/fase1-500/reaches_input.gpkg` | linhas dos 500 (EPSG:31982), camada `reaches` | 624 KB |
| `v2_validation/fase1-500/figura_mapa_500.png` | mapa dos 500 por tier/ordem | — |
| `v2_validation/fase1-500/select_reaches.py` | Etapa 1: seleção e congelamento | 532 linhas |
| `v2_validation/fase1-500/build_fase1.py` | Etapas 2–3: máscara, largura, classe | 553 linhas |
| `v2_validation/fase1-500/verify_fase1.py` | verificação read-only dos gates e dos 144 | 155 linhas |
| `v2_validation/fase1-500/prova.sh` | prova offline em venv durável (cria/usa `~/.cache/orbee-fase1/venv`) | 14 linhas |
| `v2_validation/fase1-500/build_numeros.py` | gera `numeros.json` | — |
| `v2_validation/fase1-500/build_evidencia.py` | gera `evidencia.json` | — |
| `v2_validation/fase1-500/make_map.py` | figura de conferência | 88 linhas |
| `v2_validation/poc-geometria-bcrs25/*` | PoC: 10 trechos, GPKG com canal/buffers, validação 2 m, regime dos 144 | vários |

**Não versionados** (e por quê): base BCRS25 bruta (licença NC + tamanho), Base
Hídrica SEMA (sem licença declarada), cenas Sentinel-2/CBERS (grandes), janelas
PAN 2 m e caches de trabalho. A proveniência delas está na seção 2.

## 2. Proveniência

| Fonte | Versão / data | Papel no conjunto | Licença |
|---|---|---|---|
| BCRS25 — `Trecho_Drenagem_Ordem`, `Bacia_Hidrografica` | v1.0 (2018), SEMA/FEPAM, 1:25.000; PEC-PCD Classe C1 (erro médio 20 m) | linha, nome do rio, seleção e bacia | CC BY-NC 4.0 BR + Termo de Compromisso SEMA-RS |
| Base Hídrica SEMA — `Trecho_drenagem_IN_SEMA_06_2026` | camada 2026-08; consulta 2026-12-08 | campo `regime` por trecho | **sem `licenseInfo`** — licenciamento pendente |
| Sentinel-2 L2A | cenas jun–ago/2026 (ver colunas `s2_scene`, `data_largura`) | máscara de água, polígono, largura | Copernicus, acesso livre |
| CBERS-4A/WPM PAN 2 m | 2026-07-19, cena `207_150` | validação da margem | CC BY 4.0 (INPE BDC) |
| Polígono ANA | — | **não adotado**; só contraste no teste D7 | não usado no produto |

**Possível upgrade posicional (v6.1):** o IEDE publica a camada
"Hidrografia: Trecho de Drenagem RF1" com **PEC Classe A** (ortoimagens de
35 cm, 2019). Se a bacia Taquari-Antas se sobrepuser à RF1, é uma fonte melhor
que a BCRS25 (PEC-PCD C1, 20 m) — **sobreposição não verificada**.

## 3. Dicionário de variáveis (`fase1_500.csv`)

### Identificação e geometria de seleção

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `reach_id` | texto | id estável: `F1-<fid>-<subidx>` (Tier 1) ou `F1T0-<comp>-<subidx>` (Tier 0) |
| `tier` | texto | `Tier0` (linha do Taquari na janela dos 144) ou `Tier1` (ordem ≥ 3) |
| `fid_pai` | inteiro | fid do segmento BCRS25 de origem (vazio no Tier 0) |
| `subidx` | inteiro | índice do sub-trecho de 1 km dentro do segmento pai |
| `ordem` | inteiro | ordem de Strahler (Tier 0: ordem predominante por interseção) |
| `nome` | texto | nome do curso d'água na BCRS25 |
| `length_m` | metros | comprimento do trecho (cheio, projetado em EPSG:31982) |

### Regime (Base Hídrica SEMA, IN 06/2026)

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `regime_status` | texto | `permanente_ou_temporario` ou `desconhecido` (valor combinado da base) |
| `regime_source` | texto | `base_hidrica_sema` |
| `regime_date` | data | data da consulta (2026-12-08) |
| `regime_confidence` | texto | `alta`, `media`, `baixa` (cobertura das amostras + distância) |
| `regime_herdado_raw` | texto | regime do segmento pai (maioria de 5 amostras) |
| `regime_verificado_raw` | texto | regime medido no próprio sub-trecho (amostragem a cada 10 m) |
| `regime_divergencia` | texto | `sim`/`nao` — herdado difere do verificado |
| `regime_share_perm` | fração | proporção de amostras em permanente/temporário |
| `regime_share_desconhecido` | fração | proporção de amostras em desconhecido |

### Largura (máscara Sentinel-2)

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `largura_mediana_m` | metros | mediana de 2 × distância medial no esqueleto (estatística principal) |
| `largura_media_m` | metros | média dos perfis |
| `largura_p10_m` | metros | percentil 10 |
| `largura_p90_m` | metros | percentil 90 |
| `largura_min_m` | metros | mínimo dos perfis |
| `largura_max_m` | metros | máximo dos perfis |
| `n_perfis` | contagem | número de perfis no esqueleto após excluir 60 m nas pontas |

### Geometria do polígono

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `area_canal_ha` | hectares | área do polígono de água recortado ao corredor |
| `area_sobre_comprimento_m` | metros | área / comprimento — conferência independente da mediana |
| `cobertura_poligono` | fração | fração do comprimento do trecho coberta pelo polígono (buffer 50 m) |

### Classe e buffer

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `classe_app_m` | metros | 100, 200 ou 500 (tabela legal) ou vazio (sem classe) |
| `classe_regra` | texto | regra aplicada (código legível: `classe_100m_legal_largura_medida`, `sem_classe_*`) |
| `margem_classe_m` | metros | distância da mediana à fronteira legal mais próxima (50, 200 ou 600 m); vazio sem mediana |
| `classe_estavel_1px` | booleano | `TRUE` se a classe sobrevive a ±10 m; `FALSE` se muda; vazio sem classe |
| `buffer_m` | metros | largura do buffer (igual à classe quando há classe; 25 m exploratório quando não) |
| `buffer_tipo` | texto | `classe_<n>m_legal` ou `exploratorio_25m_nao_legal` / `sem_agua` |
| `app_devida` | texto | `sim` (regime conhecido + classe) ou `pendente` |

### Qualidade e flags

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `status_geom` | texto | flags combinadas: `estavel`, `parcial`, `baixo_suporte`, `cauda_longa`, `nuvem_corredor`, `area_divergente_mediana`, `espelho_possivel`, `fora_do_escopo_100m`, `sem_agua`, `sem_perfis` |
| `largura_confianca` | texto | `alta`, `media`, `baixa` (suporte, cobertura, SCL e divergência área/comprimento) |
| `incerteza` | texto | resumo textual dos fatores (SCL inválida no corredor, cobertura, n, PEC da base) |

### Proveniência da imagem

| Coluna | Tipo / unidade | Descrição |
|---|---|---|
| `fonte_largura` | texto | sensor e método (`Sentinel-2 L2A 10m, mascara MNDWI/NDWI`) |
| `data_largura` | data | data da cena usada (ou 2026-08-01 no fallback) |
| `s2_scene` | texto | id da cena (ou lista de cenas do fallback) |
| `s2_tile_mgrs` | texto | tile processado ou `fallback_poc_mediana_2026-08-01` |
| `s2_cloud_cover_pct` | % | nuvem da cena (média no fallback) |
| `scl_invalida_frac_corredor` | fração | fração do corredor com SCL inválida (nuvem/sombra) |
| `sha1_wkt` | hash | SHA-1 do WKT do trecho, para conferir contra a lista congelada |

## 4. Controle de qualidade

- `verify_fase1.py` recalcula os gates, confere ids/hashes contra a lista
  congelada, lê os 144 e confere `margem_classe_m`/`classe_estavel_1px`
  (prova `E1–E3` e `E7`).
- `verify_poc.py` confere o PoC e os 144 (provas `E4–E5`).
- `build_numeros.py` recalcula todos os agregados a partir dos CSVs; qualquer
  divergência entre documento e `numeros.json` é erro de documento.
- `build_evidencia.py` registra comando + hash por afirmação.

Limite do QA: é verificação de **consistência interna**. Não substitui
validação contra verdade independente (2 m, LiDAR ou campo).

## 5. Licenças e termos

| Artefato | Situação | O que permite |
|---|---|---|
| BCRS25 (bruta) | CC BY-NC 4.0 BR (IEDE/RS, metadado `C07544A4-098A-483B-8684-2CF752E5D068`) + Termo SEMA-RS | uso não comercial com crédito; base bruta **não** redistribuída |
| Derivados da BCRS25 (tabelas, mapa) | derivados de CC BY-NC | publicar com crédito, sem uso comercial |
| Base Hídrica SEMA (tabela de regime derivada) | **pendente** — serviço sem `licenseInfo` (consultado em 12/12/2026) | usar com crédito, sem redistribuir a camada bruta, até autorização escrita |
| Sentinel-2 | Copernicus | livre, com crédito "Copernicus" |
| CBERS-4A | CC BY 4.0 (INPE) | livre, com crédito |
| Código do repositório | **MIT** (a partir de 12/12/2026) | reuso livre com crédito e sem garantia; dados têm licença própria |
| Conjunto de dados derivado | CC BY-NC 4.0 para o que deriva da BCRS25; colunas de regime dependem da SEMA | depósito restrito até a resposta da SEMA (ver §7) |

## 6. Como citar

Arquivo preparado: [`CITATION.cff`](../../CITATION.cff). Enquanto o DOI não for
emitido, cite como:

> OrBee (2026). *OrBee v6 — geometria do canal, regime e classe de APP na bacia
> Taquari-Antas (RS), Brasil* (versão 6.1, candidata). Repositório
> `github.com/guihirsch/orbee.online`, commit `67fa03dc` (v6.1). Acesso em DD/MM/AAAA.

## 7. Preparação do DOI (dois estágios)

`.zenodo.json` está preparado com título, criadores, tipo (`dataset`), versão,
licença (`other-nc`) e identificadores relacionados. A estratégia é em dois
estágios:

1. **Agora — depósito restrito.** Metadados públicos, dado sob solicitação, DOI
   emitido. O trabalho fica citável sem redistribuir a tabela derivada da Base
   Hídrica, cuja licença não está declarada (D11).
2. **Depois da autorização da SEMA — acesso aberto.** Com resposta escrita,
   trocar `access_right` para `open` e manter a licença não comercial.

Pendências que não são técnicas: autorização da SEMA para as colunas de regime
(ofício preparado em 12/12/2026, fora do repositório) e definição do escopo do
depósito (só derivados pequenos ou também o GPKG do PoC). O código já está sob
MIT.

## 8. Limitações do conjunto

- **Amostra intencional:** 500 trechos escolhidos por ordem e janela, não
  aleatórios; não é estimativa para a bacia.
- **Proxy óptico:** a largura é a superfície d'água em cena seca, não o leito
  regular (ver `02-validacao.md` §1).
- **Sem classe ≠ sem APP:** 33 trechos sem água na cena seca podem ser cursos
  intermitentes, que têm APP; o método não mediu, não absolveu.
- **Canais artificiais:** o lote foi selecionado na BCRS25, que não exclui
  canal artificial; o cruzamento com a camada "sem canais artificiais" da SEMA
  está pendente (Art. 9º, §2º da IN).
- **Sem validação de campo** e sem 2 m em toda a faixa de largura.
- **216 trechos sem classe** por limite de resolução/conservadorismo.
- **Classe instável a 1 px:** 60/284 (21,1%) mudam de classe com ±10 m; 188
  estão a ±10 m do piso de 50 m. Use `margem_classe_m` e `classe_estavel_1px`.
- **Dois estimadores:** 301 trechos pela cena do tile e 199 pelo fallback;
  a taxa agregada é composição, não viés (estratificado em `02-validacao.md`).
- **Área nominal de APP:** 7.083,0 ha em 2 margens (classe × comprimento × 2);
  não é a base v4 dos 144.
- **Validação 2 m:** 3 trechos do dono + 2 do worker, protocolos distintos.
- **Não integrado** ao build publicado, mapa, frontend ou deploy.
