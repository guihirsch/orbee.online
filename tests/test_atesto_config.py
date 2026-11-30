"""Contrato do gate Atesto do Orbee.Online.

Fixa o que o workflow e o config precisam manter: Atesto 0.3.1 pinado por
hash, proof+review em docs/atesto, gate de PR com `--ci --base` e job
pós-merge tree-bound (`--allow-squash`). O pstack advisory não pode voltar
como segundo gate.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "atesto.json"
REQUIREMENTS = ROOT / ".github" / "atesto-requirements.txt"
WORKFLOW = ROOT / ".github" / "workflows" / "atesto-gate.yml"
PSTACK_CONFIG = ROOT / "pstack-advisory.json"
PSTACK_WORKFLOW = ROOT / ".github" / "workflows" / "pstack-gate-advisory.yml"


def _config() -> dict:
    return json.loads(CONFIG.read_text(encoding="utf-8"))


class AtestoConfigTest(unittest.TestCase):
    def test_config_v2(self) -> None:
        data = _config()
        self.assertEqual(data.get("version"), 2)
        self.assertEqual(data.get("artifacts_root"), "docs/atesto")
        self.assertEqual(
            data.get("review_artifacts_paths"), ["docs/atesto/"]
        )
        self.assertEqual(data.get("require"), ["proof", "review"])
        self.assertGreaterEqual(int(data.get("min_reviewers", 0)), 1)

    def test_wheel_pinado(self) -> None:
        requirements = REQUIREMENTS.read_text(encoding="utf-8")
        self.assertIn("atesto==0.3.1", requirements)
        hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", requirements)
        self.assertEqual(len(hashes), 1, requirements)
        self.assertNotIn("0" * 64, hashes[0])

    def test_workflow_gate_e_pos_merge(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        for needle in (
            "pull_request:",
            "push:",
            "post-merge",
            "atesto check --ci --base",
            "--allow-squash",
            "atesto-postmerge-slugs",
            "atesto-gate-required",
            "--require-hashes",
            "--no-deps",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertIn(
            "cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
            text,
        )

    def test_sem_paths_no_trigger(self) -> None:
        # Check required não pode depender de filtro de paths: PR fora do
        # filtro não roda o workflow e o check fica pendente.
        text = WORKFLOW.read_text(encoding="utf-8")
        on_block = text.split("on:", 1)[1].split("permissions:", 1)[0]
        on_block = "\n".join(
            line for line in on_block.splitlines()
            if not line.strip().startswith("#")
        )
        self.assertNotIn("paths:", on_block)
        self.assertIn("atesto-gate-required", text)
        self.assertIn("$BASE_REF:atesto-gate-paths.txt", text)

    def test_dominio_de_risco(self) -> None:
        paths = (ROOT / "atesto-gate-paths.txt").read_text(encoding="utf-8")
        actual = {
            line.strip()
            for line in paths.splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        expected = {
            "backend/app/api/v2/",
            "backend/app/services/",
            "backend/app/core/",
            "backend/jobs/",
            "frontend/src/lib/",
            "frontend/src/pages/Bacias.jsx",
            "frontend/src/components/basin/",
            "frontend/public/data/",
            ".github/workflows/deploy-pages.yml",
            "docs/atesto/",
            "atesto.json",
            "atesto-gate-paths.txt",
            "bin/atesto-gate-required",
            "bin/atesto-postmerge-slugs",
            "tests/test_atesto_config.py",
            "tests/test_atesto_gate_required.py",
            "tests/test_atesto_postmerge_slugs.py",
            ".github/atesto-requirements.txt",
            ".github/workflows/atesto-gate.yml",
        }
        self.assertEqual(actual, expected)
        # A lista se protege: editar só o domínio também exige evidência.
        self.assertIn("atesto-gate-paths.txt", actual)

    def test_workflow_nao_fail_open(self) -> None:
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('case "$rc" in', text)
        self.assertIn('1) echo "required=false"', text)
        self.assertIn(
            '*) echo "ERRO: atesto-gate-required falhou (exit $rc)" >&2; exit 1',
            text,
        )
        self.assertIn("atesto-gate-paths-no-docs.txt", text)

    def test_pstack_nao_volta(self) -> None:
        self.assertFalse(PSTACK_CONFIG.exists())
        self.assertFalse(PSTACK_WORKFLOW.exists())
        self.assertFalse((ROOT / "tools" / "check-consumer.py").exists())
        self.assertFalse((ROOT / "tests" / "test_check_consumer.py").exists())


if __name__ == "__main__":
    unittest.main()
