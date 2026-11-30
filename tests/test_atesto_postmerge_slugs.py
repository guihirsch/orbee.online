"""Contrato do helper de slugs do job pós-merge do Atesto.

O job pós-merge precisa saber quais artefatos mudaram no push para rodar
`atesto check --slug <slug> --allow-squash`. O helper só devolve diretórios
de artefato existentes: arquivo direto no artifacts_root (ex.: advisory.md),
diretório apagado e path fora de docs/atesto/<slug>/ não entram.
"""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "bin" / "atesto-postmerge-slugs"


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
        _git(self.root, "init", "-q", "-b", "testing")
        _git(self.root, "config", "user.email", "test@example.com")
        _git(self.root, "config", "user.name", "test")
        _git(self.root, "config", "commit.gpgsign", "false")
        self.write("app.py", "x = 1\n")
        self.write("docs/atesto/old/proof.json", "{}\n")
        self.write("docs/atesto/old/review.json", "{}\n")
        self.write("docs/atesto/advisory.md", "nota\n")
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

    def slugs(self, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(HELPER), "--base", self.base, *extra],
            cwd=self.root,
            text=True,
            capture_output=True,
        )


class PostmergeSlugsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = RepoFixture()
        self.addCleanup(self.fixture.close)

    def _out(self) -> set[str]:
        proc = self.fixture.slugs()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return set(proc.stdout.split())

    def test_artefato_adicionado(self) -> None:
        self.fixture.write("docs/atesto/new/proof.json", "{}\n")
        self.fixture.commit()
        self.assertEqual(self._out(), {"new"})

    def test_artefato_modificado(self) -> None:
        self.fixture.write("docs/atesto/old/review.json", '{"x": 1}\n')
        self.fixture.commit()
        self.assertEqual(self._out(), {"old"})

    def test_artefato_apagado_nao_entra(self) -> None:
        _git(self.fixture.root, "rm", "-rq", "docs/atesto/old")
        self.fixture.commit()
        self.assertEqual(self._out(), set())

    def test_delecao_parcial_entra(self) -> None:
        _git(self.fixture.root, "rm", "-q", "docs/atesto/old/review.json")
        self.fixture.commit()
        self.assertEqual(self._out(), {"old"})

    def test_arquivo_direto_no_root_nao_entra(self) -> None:
        self.fixture.write("docs/atesto/advisory.md", "outra nota\n")
        self.fixture.commit()
        self.assertEqual(self._out(), set())

    def test_rename_entra_com_o_slug_novo(self) -> None:
        _git(
            self.fixture.root,
            "mv",
            "docs/atesto/old",
            "docs/atesto/renomeado",
        )
        self.fixture.commit()
        self.assertEqual(self._out(), {"renomeado"})

    def test_sem_artefato_nao_imprime_nada(self) -> None:
        self.fixture.write("app.py", "x = 2\n")
        self.fixture.commit()
        proc = self.fixture.slugs()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_base_invalida_falha(self) -> None:
        proc = subprocess.run(
            [str(HELPER), "--base", "deadbeef"],
            cwd=self.fixture.root,
            text=True,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("não resolve", proc.stderr)

    def test_head_diferente_de_head(self) -> None:
        self.fixture.write("docs/atesto/new/proof.json", "{}\n")
        self.fixture.commit()
        self.fixture.write("app.py", "x = 3\n")
        self.fixture.commit()
        older = _git(self.fixture.root, "rev-parse", "HEAD~1")
        proc = self.fixture.slugs("--head", older)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(set(proc.stdout.split()), {"new"})


if __name__ == "__main__":
    unittest.main()
