"""Contrato do bin/atesto-gate-required.

O workflow roda o check em todo PR (para o check required não ficar
pendente); este helper decide se o diff toca o domínio de aprovação. Um
falso negativo desliga o gate; um falso positivo só pede evidência a mais.
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "bin" / "atesto-gate-required"


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=root, text=True, capture_output=True
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)
    return proc.stdout.strip()


class RepoFixture:
    def __init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _git(self.root, "init", "-q", "-b", "main")
        _git(self.root, "config", "user.email", "test@example.com")
        _git(self.root, "config", "user.name", "test")
        _git(self.root, "config", "commit.gpgsign", "false")
        self.paths = self.root / "atesto-gate-paths.txt"
        self.paths.write_text(
            "# domínio de teste\n"
            "backend/jobs/\n"
            "frontend/src/components/basin/\n"
            "frontend/src/pages/Bacias.jsx\n"
            "docs/atesto/\n"
            "atesto.json\n",
            encoding="utf-8",
        )
        self.write("app.py", "x = 1\n")
        self.write("frontend/src/pages/Bacias.jsx", "base\n")
        self.write("backend/jobs/build_basin.py", "base\n")
        self.commit("base")
        self.base = _git(self.root, "rev-parse", "HEAD")

    def close(self) -> None:
        self._tmp.cleanup()

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, message: str = "commit") -> None:
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-qm", message)

    def required(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                str(HELPER),
                "--base",
                self.base,
                "--paths",
                str(self.paths),
                *extra,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )


class GateRequiredTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = RepoFixture()
        self.addCleanup(self.fixture.close)

    def test_arquivo_em_diretorio_do_dominio(self) -> None:
        self.fixture.write("backend/jobs/build_basin.py", "x = 1\n")
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_componente_basin_do_dominio(self) -> None:
        self.fixture.write(
            "frontend/src/components/basin/BasinMap.jsx", "base\n"
        )
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_arquivo_exato_do_dominio(self) -> None:
        self.fixture.write("frontend/src/pages/Bacias.jsx", "mudou\n")
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_rename_para_fora_do_dominio(self) -> None:
        (self.fixture.root / "backend" / "other").mkdir(
            parents=True, exist_ok=True
        )
        _git(
            self.fixture.root,
            "mv",
            "backend/jobs/build_basin.py",
            "backend/other/build_basin.py",
        )
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_artefato_de_evidencia(self) -> None:
        self.fixture.write("docs/atesto/demo/proof.json", "{}\n")
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_config_do_gate(self) -> None:
        self.fixture.write("atesto.json", "{}\n")
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 0)

    def test_fora_do_dominio(self) -> None:
        self.fixture.write("README.md", "docs\n")
        self.fixture.commit()
        self.assertEqual(self.fixture.required().returncode, 1)

    def test_sem_mudanca(self) -> None:
        self.assertEqual(self.fixture.required().returncode, 1)

    def test_base_invalida_falha(self) -> None:
        proc = subprocess.run(
            [str(HELPER), "--base", "deadbeef", "--paths", str(self.fixture.paths)],
            cwd=self.fixture.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("não resolve", proc.stderr)

    def test_paths_ausente_falha(self) -> None:
        proc = subprocess.run(
            [str(HELPER), "--base", self.fixture.base, "--paths", "nope.txt"],
            cwd=self.fixture.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("domínio ausente", proc.stderr)

    def test_head_anterior(self) -> None:
        self.fixture.write("backend/jobs/build_basin.py", "x = 1\n")
        self.fixture.commit()
        self.fixture.write("README.md", "docs\n")
        self.fixture.commit()
        older = _git(self.fixture.root, "rev-parse", "HEAD~1")
        proc = self.fixture.required("--head", older)
        self.assertEqual(proc.returncode, 0, proc.stderr)


if __name__ == "__main__":
    unittest.main()
