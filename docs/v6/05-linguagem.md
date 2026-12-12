# 05 — Linguagem para divulgação

Este é o guia de escrita pública (site, post, release, entrevista). Ele existe
porque a diferença entre "medimos" e "determinamos" é o que separa credibilidade
de overclaim.

## Regra de ouro

**Diga o que foi medido, com que instrumento, contra qual referência e com qual
limite.** Se faltar um desses quatro, a frase não sai.

## Pode / não pode

| Não escreva | Escreva | Por quê |
|---|---|---|
| "determinamos a APP devida" | "estimamos a classe de APP pela largura medida" | a lei manda medir o leito regular; medimos a superfície d'água |
| "o rio tem 100 m" | "a largura medida da superfície d'água foi de X m (mediana), classe estimada 100 m" | largura varia ao longo do trecho e com o nível |
| "provamos que o método funciona" | "o método foi verificado nos gates e validado em 3 trechos do dono + 2 do worker contra 2 m" | prova é de consistência; validade é empírica e amostral |
| "a classe é 100 m" | "classe estimada 100 m; ela muda com 1 pixel em 21% dos trechos classificados" | a mediana tem incerteza de fronteira |
| "APP de 7.083 ha" | "área nominal de 7.083 ha em duas margens, pela convenção classe × comprimento × 2" | não é a faixa legal medida nem a base v4 |
| "cobrimos 56,8% da rede" | "284 dos 500; a taxa é 100% na ordem 9, 61% na 8, 37% na 7 e 0% na 6" | o total esconde o gradiente |
| "0/10 é uma falha do projeto" | "0/10 é o resultado pré-registrado: 10 m não resolve canais < 50 m" | resultado negativo é achado, não fracasso |
| "cobrimos a bacia" | "cobrimos 500 trechos selecionados na bacia" | amostra intencional, não censo |
| "APP devida de 2.534,95 ha" | "2.534,95 ha de área ripária de referência (buffer de 200 m da v4), separadas por regime" | essa área não é a faixa legal do art. 4º |
| "esses trechos não têm APP" | "esses trechos ficaram sem classe — o método não mediu; cursos intermitentes têm APP" | 33 trechos sem água na cena seca não são "sem APP"; o Anexo I da IN proíbe tratar ausência pontual como efêmero |
| "parecer técnico" | "análise preliminar subsidiária, que não vincula decisão" | Art. 20 exige ART/CREA para parecer; Art. 21 dá caráter subsidiário |
| "seguimos a IN 06/2026" | "consultamos a base que a IN manda consultar e fazemos análise preliminar; não executamos o estudo de caracterização" | a IN regula estudo de campo/piezômetro, não medição de largura |
| "dado aberto" | "dado derivado disponível sob CC BY-NC, com restrição da Base Hídrica" | licença da camada SEMA pendente |
| "IA que decide onde restaurar" | "método que estima classe de APP para apoiar priorização" | priorização não está validada |

## Escada de afirmações

| Nível | O que se pode dizer hoje | Base |
|---|---|---|
| 1. Método | "existe um método aberto e reproduzível para estimar classe de APP por largura" | spec + código + prova |
| 2. Resultado local | "nos 500 trechos, 284 têm classe estimável (100% na ordem 9, 61% na 8, 37% na 7, 0% na 6); 216 não" | artefatos |
| 3. Validação limitada | "contra 2 m, o erro mediano foi 2,0–9,1 m nos canais largos e 107 m no canal de 36 m" | PoC |
| 4. Alegação ampla (não disponível) | "o método é acurado para a bacia" | exige amostra probabilística e referência |

Toda comunicação pública deve dizer em qual nível está.

## Fórmulas curtas

- "Medimos a largura da superfície d'água no período seco; a lei pede a calha do
  leito regular, então tratamos o resultado como estimativa, não como
  determinação."
- "Onde o canal tem menos de 50 m, a imagem de 10 m não fecha a máscara — por
  isso esses trechos ficam sem classe, em vez de receberem um número inventado."
- "A validação foi feita contra imagem de 2 m em 3 trechos do teste do dono e 2
  do worker; são protocolos distintos e não é validação de campo."
- "A classe é uma estimativa: em 21% dos trechos classificados, um erro de um
  pixel muda a faixa legal."
- "Os 144 trechos da base anterior permaneceram intactos; o que mudou foi a
  classe dos 500 novos."
