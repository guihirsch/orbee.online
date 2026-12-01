"""Registro ``basins.json`` do portal, compartilhado pelos builds v5.

Uma única função (:func:`register_version`) evita o drift em que cada job
recomputava ``previews``/``preview``/``frozen`` de um jeito. Regras:

- ``versions`` é ordenado naturalmente (``v5`` antes de ``v5-*``);
- ``previews`` = versões ``v5-*`` que não estão congeladas;
- ``frozen`` preserva o que já existia e recebe a versão quando
  ``kind="frozen"``; ``candidate`` é a congelada mais recente;
- ``preview`` é sempre a última preview, nunca uma congelada;
- ``latest`` continua ``v4`` até promoção explícita.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List

_VERSION_RE = re.compile(r"^v(\d+)(?:-(.+))?$")
# Ordem cronológica das fases v5 (não é alfabética: portfolio < sinal).
V5_PREVIEW_ORDER = (
    "v5-geometria", "v5-sinal", "v5-conectividade", "v5-portfolio")


def _version_key(name: str):
    name = str(name)
    if name == "v5":
        return (5, -1, "")
    if name in V5_PREVIEW_ORDER:
        return (5, V5_PREVIEW_ORDER.index(name), name)
    match = _VERSION_RE.match(name)
    if not match:
        return (10**9, 10**9, name)
    return (int(match.group(1)), 10**8, match.group(2) or "")


def register_version(
    path: Path | str,
    basin: str,
    version: str,
    *,
    kind: str = "preview",
    latest: str = "v4",
) -> List[Dict[str, Any]]:
    """Insere/atualiza ``basin`` em ``basins.json`` e devolve o documento.

    ``kind`` é ``"preview"`` (v5-geometria/sinal/conectividade/portfolio) ou
    ``"frozen"`` (v5 final). Um valor inválido falha alto em vez de publicar
    um seletor ambíguo.
    """
    if kind not in ("preview", "frozen"):
        raise ValueError(f"kind inválido: {kind!r}")
    path = Path(path)
    doc: List[Dict[str, Any]] = (
        json.loads(path.read_text()) if path.is_file() else [])
    entry = next((b for b in doc if b.get("basin") == basin), None)
    if entry is None:
        entry = {"basin": basin, "versions": ["v1", "v2", "v3", "v4"]}
        doc.append(entry)
    versions = set(entry.get("versions") or []) | {
        "v1", "v2", "v3", "v4", version}
    frozen = set(entry.get("frozen") or [])
    if kind == "frozen":
        frozen.add(version)
    previews = sorted(
        (v for v in versions
         if v.startswith("v5-") and v not in frozen),
        key=_version_key,
    )
    frozen_list = sorted(frozen, key=_version_key)
    entry.update({
        "versions": sorted(versions, key=_version_key),
        "previews": previews,
        "frozen": frozen_list,
        "candidate": frozen_list[-1] if frozen_list else None,
        "preview": previews[-1] if previews else None,
    })
    if not entry.get("latest") or entry.get("latest") == version:
        entry["latest"] = latest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    return doc
