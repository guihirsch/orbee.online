# Créditos e licenças

A OrBee.Online é uma organização sem fins lucrativos e o uso dos dados é não
comercial. Esta página reúne o crédito obrigatório, a licença das bases e a
regra de uso. A base BCRS25 bruta não é redistribuída; os produtos derivados
(polígono do canal, largura, classe de APP e tabelas de atributos) são
publicados com crédito.

## BCRS25 — crédito

Formato curto, para mapas, figuras, README e rodapé do produto:

> Fonte: SEMA-RS/FEPAM. Base Cartográfica do Estado do Rio Grande do Sul,
> escala 1:25.000 – BCRS25, versão 1.0, 2018. Licença CC BY-NC 4.0 BR.

Formato completo, para a seção de fontes e o JSON de metadados:

> SEMARS. BASE CARTOGRÁFICA DO ESTADO DO RIO GRANDE DO SUL, ESCALA 1:25.000 –
> BCRS25. VERSÃO 1.0 – 2018. Disponível em:
> http://ww2.fepam.rs.gov.br/bcrs25/

Formato do Termo de Compromisso de Uso (para o ZIP da BCRS25):

> Fonte: SEMA-RS. Base Cartográfica do Estado do Rio Grande do Sul,
> escala 1:25.000 – BCRS25: versão 1.0. Porto Alegre, 2018.

## BCRS25 — licença

- **IEDE/RS (catálogo geoespacial do Estado):** as camadas de hidrografia da
  SEMA declaram **CC BY-NC 4.0 BR** — uso não comercial, com crédito;
  permitem remixar, adaptar e criar derivados; os derivados não precisam da
  mesma licença, mas não podem ter uso comercial.
  - https://creativecommons.org/licenses/by-nc/4.0/deed.pt
  - Exemplos: "Hidrografia ordem atlas hidro" (item
    0dfb923f6a784cee9948206b0ecbbbb0) e "Enquadramento dos Trechos de
    drenagem" (item a7cbfc76a6f345e093f48673a8807860).
- **Termo de Compromisso de Uso (ZIP da BCRS25):** uso "no apoio a projetos
  de trabalho"; vedada locação ou comercialização sem autorização expressa
  por escrito da SEMA-RS; crédito obrigatório.
- **Página do Dados RS:** declara "License not specified" e `isopen: false`.
  É o metadado menos específico; prevalece o IEDE para os serviços e o Termo
  para o ZIP.

## Base Hídrica (campo `Regime`)

> Fonte: SEMA-RS/DRHS. Base Hídrica — Trecho de Drenagem sem canais
> artificiais (IN SEMA 06/2026), consultada em 2026-12-08.

- O serviço não declara `licenseInfo`. Usar com crédito, sem uso comercial, e
  não redistribuir a camada bruta.
- Só a tabela derivada de atributos (regime por trecho) entra no repo.
- **Pendente:** confirmação oficial da SEMA sobre o licenciamento da camada.
  Não há declaração CC para esta camada. Reverificado em 2026-12-08: a
  metadata do serviço continua sem `licenseInfo` (ver
  `docs/v6/teste-2m-pequenos.md`).

## Imagens

- **Sentinel-2:** Copernicus Sentinel Data Terms; crédito "Copernicus" ou
  "ESA/Copernicus".
- **CBERS-4A:** dados do INPE; crédito "INPE"; verificar a licença da cena
  usada (a PAN CBERS é CC BY 4.0).

## Regra de uso

- **Permitido:** usar, adaptar, publicar derivados e mapas com o crédito,
  enquanto o produto for gratuito e não comercial.
- **Proibido sem autorização:** vender, alugar ou licenciar os dados; usar em
  serviço pago; redistribuir a base bruta como produto.
- **Se a OrBee passar a cobrar:** pedir autorização expressa por escrito à
  SEMA-RS antes.

## Onde este crédito aparece

- `README.md` (formato curto e link para este arquivo).
- `docs/v6/README.md`, `docs/v6/00-spec.md` e
  `docs/v6/poc-geometria-bcrs25.md` (fontes e limitações).
- `v2_validation/poc-geometria-bcrs25/README.md` e o campo `license` do
  `poc_geometria_bcrs25.json`.

## Links

- Catálogo IEDE/RS: https://iede.rs.gov.br/
- BCRS25 (SEMA/FEPAM): http://ww2.fepam.rs.gov.br/bcrs25/
- Dados RS: https://dados.rs.gov.br/
- Creative Commons BY-NC 4.0: https://creativecommons.org/licenses/by-nc/4.0/deed.pt
