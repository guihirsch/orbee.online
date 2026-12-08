# Spec v6 — geometria do canal e classe de APP

Status: decisão técnica fechada para a Fase 1. Medições feitas em 10 trechos, com Sentinel-2 (10 m), CBERS-4A (8 m) e pancromático CBERS-4A (2 m).

## Decisões

1. **Base de hidrografia: BCRS25 (1:25.000, SEMA/FEPAM)**, extraída de imagens RapidEye de 5 m (2011–2014). Substitui a 1:50.000 vetorizada. É aberta e cobre o Estado.
2. **A linha não é o eixo do buffer.** Em alguns trechos ela segue a margem (ex.: Antas, ~30 m do centro). O buffer deve sair do **polígono do canal** obtido por máscara de água, aplicado às **duas margens**.
3. **Classe de APP pela largura medida**, não pelo atributo `larguraMed` (no Taquari ele marca 623 m, que é planície/espelho d'água, não calha).
4. **Escopo conservador com 10 m:** só a classe de **100 m** (canais de 50–200 m) é sustentável. Cursos abaixo de 50 m exigem 2 m ou campo. Gargalos só são reportados acima de **50 m**.
5. **Incerteza declarada por trecho**, com a origem (máscara de 10 m, 8 m ou 2 m).

## Evidência de posição

172 perfis no Sentinel-2 e 46 no CBERS-4A, em Taquari (Lajeado e médio), Antas e Forqueta:

| Fonte | Mediana | p90 | Máx. |
|---|---|---|---|
| Sentinel-2 (10 m) | 10–15 m | 30 m | 75 m |
| CBERS-4A (8 m) | 25–32 m | 80–96 m | 160 m |

O registro CBERS↔Sentinel-2 nos três sítios é de **7–9 m**: a diferença entre as fontes não é erro de geolocalização do CBERS, e sim a linha na margem e a extração da água.

## PoC de 10 trechos

- **5 trechos de rio principal:** máscara e polígono fecham. Larguras de 72–235 m → classe **100 m**. O máximo local de 368 m em Lajeado é curva/espelho, não calha; a classe usa a mediana do perfil.
- **5 cursos pequenos:** 4 produziram máscara fragmentada (~0,3 ha) e 1 não teve água detectada. A classe de 30/50 m **não é mensurável em 10 m**.

## Verificação contra o 2 m

Comparação da borda do polígono de 10 m com o pancromático CBERS-4A de 2 m, em datas próximas:

| Trecho | Erro de borda (mediana) | p90 | Resultado |
|---|---|---|---|
| Taquari (canal ~200 m) | 2,0 m | 20 m | aprovado |
| Antas (canal ~140 m) | 2,0 m | 35 m | aprovado |
| Castelhano (canal ~36 m) | 107 m | 123 m | **falhou** |

O teste de 2 m confirma: a máscara de 10 m reproduz a margem nos rios largos e **perde o canal** nos pequenos.

**Teste 2 m nos cursos pequenos (2026-12-08):** a pendência de testar o PAN 2 m como fonte de máscara em 10 cursos pequenos foi executada e **falhou — 0 de 10 trechos passaram** no critério pré-registrado (cobertura ≥ 80%, erro mediano de margem < 10 m, p90 < 15 m; ≥ 8/10 para passar). A cena de 2026-07-19 está nublada sobre o Castelhano/Estrela/Coqueiro, os cinco adicionais (cabeceiras de ordem 1–2 sob dossel fechado) não têm fio d'água legível no PAN, e a máscara Otsu no corredor de 150 m classifica floresta/sombra como água no mosaico florestal/urbano. Detalhes em [`teste-2m-pequenos.md`](teste-2m-pequenos.md).

## Consequências para o produto

- A área de APP do rio principal usa **100 m por margem**; é cerca de 3× a área do buffer de 30 m.
- Cursos pequenos não entram com classe de 30/50 m sem 2 m ou verificação de campo.
- O ranking de gargalos usa apenas vãos acima de 50 m; abaixo disso o erro de geometria domina.
- A largura efetiva e a área de APP são calculadas sobre o polígono do canal, não sobre a linha.

## Em aberto

- ~~Testar 2 m em uma amostra de 10 cursos pequenos~~ — testado em 2026-12-08 e **falhou (0 de 10)**; ver [`teste-2m-pequenos.md`](teste-2m-pequenos.md). O escopo conservador (pequenos sem classe, buffer 25 m exploratório, gargalos só > ~50 m) continua valendo.
- Calibrar o limiar da máscara por cena (água turva e sombra).
- Resolver a classe de canais entre 40 e 60 m, onde 50↔100 m muda a área em 2×.

---

Ver também: [`00-spec.md`](00-spec.md) e [`poc-geometria-bcrs25.md`](poc-geometria-bcrs25.md). O PoC aplica esta decisão: 5×100 m nos grandes, 5 pequenos sem classe APP e buffer 25 m exploratório.
