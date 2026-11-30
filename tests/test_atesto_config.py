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
            "--require-hashes",
            "--no-deps",
        ):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)
        self.assertIn(
            "cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
            text,
        )

    def test_pstack_nao_volta(self) -> None:
        self.assertFalse(PSTACK_CONFIG.exists())
        self.assertFalse(PSTACK_WORKFLOW.exists())
        self.assertFalse((ROOT / "tools" / "check-consumer.py").exists())
        self.assertFalse((ROOT / "tests" / "test_check_consumer.py").exists())


if __name__ == "__main__":
    unittest.main()
