# Modo campo — bases HOT/Topo, acesso, export e kit

**Ticket:** #18 · **Spec pai:** #15 · **Fase:** 1b · **Base:** v4 congelada
(`feat/metodologia-v5`) · **Status:** implementado; não altera score nem dados.

O modo campo é uma camada **aditiva** sobre a v4. Ele lê o `reaches.geojson`
publicado e produz `field.json` ao lado, indexado pelo `id` do trecho. Nenhum
score, banda, componente, estatística, geometria ou método da v4 é recalculado
ou editado; os hashes congelados em [`03-congelamento-v4.md`](03-congelamento-v4.md)
continuam válidos.

## 1. O que o portal entrega

- **Bases**: satélite (padrão), **HOT** e **Topo** no mapa, com attribution
  por fonte. Tiles comunitários são aceitos nesta fase (ver §6).
- **Acesso por trecho**: distância até a via mais próxima entre
  `highway=track|unclassified|service|residential`, tipo/nome da via, ponto de
  acesso e caminhada até o trecho.
- **Declive**: perfil ao longo do trecho e no acesso, a partir de DEM ~30 m;
  quando o DEM não está disponível, o campo fica `status=unavailable` e o
  pendente é registrado para o **#24**.
- **`place`**: localidade nomeada mais próxima (`city/town/village/hamlet/
  locality/isolated_dwelling`) e município de referência (`city/town`).
- **Áreas protegidas**: `boundary=protected_area` e `leisure=nature_reserve`
  que contêm o trecho ou estão a até 2 km, com nome (quando houver), categoria
  e distância.
- **Export**: GPX 1.1 e GeoJSON de campo por trecho, com coordenadas, acesso,
  localidade, áreas protegidas e declive. **Sem banda, score, rank ou stats.**
- **Kit**: ficha imprimível por trecho (coordenadas, acesso, o que medir,
  segurança e privacidade), com link para o protocolo e o template completos.

A UI não muda o painel de score; a seção “Modo campo” aparece só quando a
versão tem `field.json` (hoje, a v4). v1–v3 continuam renderizando o payload
antigo.

## 2. Contrato de `field.json`

Arquivo: `backend/data/basins/<bacia>/<versão>/field.json`, espelhado byte a
byte em `frontend/public/data/basins/<bacia>/<versão>/field.json`.

```jsonc
{
  "schema_version": 1,
  "kind": "orbee-field-mode",
  "basin": "taquari",
  "version": "v4",
  "methods_version": "f2-2026-11",
  "generated_at": "2026-11-29T…+00:00",
  "sources": {
    "osm": {
      "url": "https://www.openstreetmap.org",
      "timestamp_osm_base": "2026-11-29T…Z",
      "license": "ODbL 1.0",
      "attribution": "© OpenStreetMap contributors (ODbL 1.0)",
      "classes": ["track", "unclassified", "service", "residential"]
    },
    "dem": {
      "name": "Mapzen Terrain Tiles (Terrarium)",
      "attribution": "Mapzen Terrain Tiles / SRTM (~30 m) — CC-BY 4.0",
      "status": "ok",              // ou "unavailable"
      "pending_ticket": null       // 24 quando não há DEM
    }
  },
  "methods": { "access": {…}, "place": {…}, "protected_areas": {…},
               "slope": {…}, "exports": {…} },
  "counts": {
    "reaches": 144,
    "with_access": 144,
    "with_place": 144,
    "with_protected_area": 10,
    "with_slope": 144
  },
  "attribution": "© OpenStreetMap contributors (ODbL 1.0); DEM: …",
  "reaches": {
    "reach_…": {
      "coords": { "start": [lon, lat], "middle": […], "end": […],
                  "centroid": […] },
      "access": {
        "distance_m": 101.6,          // menor distância trecho↔via
        "centroid_distance_m": 181.9, // distância do centroide à via
        "min_distance_m": 101.6,
        "highway": "unclassified",
        "highway_label": "estrada não classificada",
        "name": null,
        "osm_id": 1284261536,
        "point": [lon, lat],          // ponto na via
        "snap": [lon, lat],           // ponto no trecho
        "walk_geometry": [[lon,lat],[lon,lat]],
        "slope": { "status": "ok", "median_pct": 2.5, "mean_pct": 2.6,
                   "max_pct": 4.9, "class": "plano", … }
      },
      "place": { "name": "Cascalheira", "type": "hamlet",
                 "type_label": "povoado", "distance_m": 524.1,
                 "point": [lon, lat], "osm_id": … },
      "municipality": { "name": "Bom Retiro do Sul", "type": "town", … },
      "protected_areas": [
        { "osm_type": "way", "osm_id": …, "name": null,
          "label": "Reserva natural", "category": "nature_reserve",
          "inside": false, "distance_m": 1016.3 }
      ],
      "slope": { "status": "ok", "median_pct": 1.1, "mean_pct": 1.2,
                 "max_pct": 7.3, "class": "plano",
                 "elevation_start_m": 11.3, "elevation_end_m": 6.1,
                 "n_samples": 24, "step_m": 25.0, "source": "dem_30m" }
    }
  }
}
```

Campos por trecho são **fechados** (`coords`, `access`, `place`,
`municipality`, `protected_areas`, `slope`); não há score/banda dentro do
artefato. A API expõe `GET /api/v2/field?basin=&version=`; em versões sem o
arquivo, 404 e o portal segue com o payload antigo.

## 3. Método de acesso

- Fonte: OSM via Overpass (`out geom`), consulta por bbox dos trechos com
  margem de 3 km (vias/localidades) e 5 km (áreas protegidas).
- Classes: `track`, `unclassified`, `service`, `residential`. `footway`,
  `path` e `cycleway` não entram — não são acesso veicular.
- `distance_m`: menor distância entre a linha do trecho e a linha da via
  (projeção equiretangular local, erro desprezível em ~500 m). `snap` é o
  ponto no trecho e `point` o ponto na via; `walk_geometry` é a reta entre
  eles.
- `centroid_distance_m`: distância do centroide do trecho à via escolhida,
  para leitura de aproximação. Não substitui `distance_m`.
- A busca é conservadora: se nenhuma via da classe estiver a até 20 km, o
  acesso fica `null`; o job registra `with_access` menor que o total.

Limitações: OSM é colaborativo e esparso no rural; `service` pode ser via
interna/estacionamento; a reta de caminhada não é rota navegável. O kit pede
confirmação de porteira, estacionamento e autorização em campo.

## 4. Localidades e áreas protegidas

- `place` usa nós `place=city/town/village/hamlet/locality/isolated_dwelling`
  com nome, distância haversine do centroide. `municipality` restringe a
  `city/town` e serve de referência, não de limite oficial.
- Áreas protegidas usam `boundary=protected_area` e
  `leisure=nature_reserve` (ways e relations). `inside=true` quando o
  centroide/algum vértice do trecho cai no anel; caso contrário,
  `distance_m` é a distância à borda. O raio de publicação é 2 km.
- O OSM não é a base oficial de unidades de conservação (CNUC/ICMBio); a
  camada é contexto de campo, não substitui o ato legal.

## 5. Declive (DEM)

- Fonte: **Mapzen Terrain Tiles (Terrarium)**, zoom 13 (~20–30 m),
  `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png`;
  elevação `(R*256 + G + B/256) - 32768`. Dados SRTM e outras fontes públicas,
  attribution CC-BY 4.0.
- Amostragem a cada 25 m ao longo do trecho. O declive dominante é a
  **mediana** de `|Δz|/Δd`; `mean_pct` e `max_pct` (pico bruto) ficam
  publicados para transparência. A mediana evita que uma descontinuidade de
  tile/edificação classifique um trecho plano como íngreme.
- Classes: `plano` < 3%, `suave` 3–<8%, `ingreme` ≥ 8%.
- `slope.status=unavailable` quando não há DEM ou amostras suficientes;
  nesse caso `pending_ticket=24` e a UI mostra “DEM indisponível — pendente
  #24”. Nada é inventado.

## 6. Bases, tiles e attribution

| Base | Fonte | Attribution publicada |
|---|---|---|
| Satélite (padrão) | Esri World Imagery | Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics |
| HOT | `tile.openstreetmap.fr/hot` | © OpenStreetMap contributors · Tiles style: HOT |
| Topo | OpenTopoMap | © OpenStreetMap contributors, SRTM · © OpenTopoMap (CC-BY-SA) |

Os tiles comunitários são aceitos nesta fase (ODbL/CC-BY-SA, uso leve). Para
produção de alto tráfego, o provedor deve ser trocado por self-host ou
provedor contratado, conforme o inventário (`00-inventario-dados.md`, OSM).

## 7. Export e kit

- **GPX 1.1**: waypoints `Início`, `Meio`, `Fim`, `Centroide` e `Acesso`;
  track com a geometria do trecho; `desc` com acesso, localidade e declive.
- **GeoJSON**: `FeatureCollection` com uma feature do trecho e as propriedades
  de campo. Sem score/banda/rank/stats.
- O download é gerado no cliente (`frontend/src/lib/fieldExport.js`) a partir
  do `reaches.geojson` + `field.json`; o export de contrato também existe em
  `backend/app/services/field_mode.py` (`field_gpx`, `field_geojson`) e é
  coberto por teste.
- O **kit de campo** é uma ficha imprimível (botão “Imprimir / salvar PDF”);
  o CSS de impressão esconde o resto da página. Ele não mostra banda/score/
  rank e lembra que contatos e acesso privado ficam na via confidencial.
- Protocolo e template completos: [`01-protocolo-campo.md`](01-protocolo-campo.md)
  e [`02-kit-campo.md`](02-kit-campo.md).

## 8. Como regenerar

```bash
# v4 já publicada; consulta OSM + DEM, grava e espelha o field.json
/tmp/orbee-jobs/bin/python backend/jobs/build_field.py \
  --basin taquari --version v4 --publish

# sem DEM (declive fica pendente para o #24)
python backend/jobs/build_field.py --basin taquari --version v4 \
  --no-dem --out /tmp/field_sem_dem.json

# offline, com fixture OSM (sem rede)
python backend/jobs/build_field.py --basin taquari --version v4 \
  --osm-fixture /tmp/osm.json --no-dem --out /tmp/field.json

# testes do contrato e das funções puras
cd backend
python -m pytest tests/test_field_mode.py -q
```

Cache padrão (fora do repo): `/tmp/orbee-jobs/field/osm_<bacia>_<versão>.json`
e `/tmp/orbee-jobs/field/dem/<z>/<x>/<y>.png`. `--refresh` refaz a consulta
OSM.

## 9. Verificação

```bash
# 1) a v4 não mudou (hashes de 03-congelamento-v4.md)
sha256sum backend/data/basins/taquari/v4/reaches.geojson \
          frontend/public/data/basins/taquari/v4/reaches.geojson

# 2) o artefato cobre os 144 trechos e é idêntico nos dois lados
cmp backend/data/basins/taquari/v4/field.json \
    frontend/public/data/basins/taquari/v4/field.json

# 3) build estático
cd frontend
VITE_V2_STATIC=1 npm run build
```

Critério de aceite: bases HOT/Topo com attribution, acesso por trecho,
declive (ou pendente #24), `place` e áreas protegidas no detalhe, GPX/GeoJSON
válidos, kit de campo, mobile/desktop e **nenhum score/dado alterado**.
