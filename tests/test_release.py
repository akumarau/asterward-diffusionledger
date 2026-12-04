import importlib.util
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
import tempfile
import tomllib
import unittest
from urllib.parse import unquote, urlsplit
import zipfile


ROOT = Path(__file__).resolve().parents[1]


class ReleaseArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "release_builder", ROOT / "tools" / "build_release.py",
        )
        if spec is None or spec.loader is None:
            self.fail("The local release builder could not be loaded.")
        self.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.builder)
        self.project = tomllib.loads(
            (ROOT / "pyproject.toml").read_text(encoding="utf-8"),
        )["project"]
        self.mode, self.namespace = self.builder.PRODUCTS[self.project["name"]]

    def _assert_local_links_present(self, archive: zipfile.ZipFile) -> None:
        names = set(archive.namelist())
        for name in sorted(names):
            if not name.endswith(".md"):
                continue
            text = archive.read(name).decode("utf-8")
            for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                url = urlsplit(target)
                if url.scheme or target.startswith("#") or not url.path:
                    continue
                resolved = posixpath.normpath(posixpath.join(
                    posixpath.dirname(name), unquote(url.path),
                ))
                present = resolved in names or any(
                    candidate.startswith(resolved.rstrip("/") + "/")
                    for candidate in names
                )
                self.assertTrue(present, (name, target))

    def test_host_archive_contains_its_local_dependencies(self) -> None:
        namespace = self.namespace
        required = {
            "README.md", "LICENSE", "CHANGELOG.md", "pyproject.toml",
            "MANIFEST.in", "docs/INSTALLATION.md", "tools/build_release.py",
            "launchers/Start-Demo.ps1", "tests/test_release.py",
            namespace + "/__init__.py",
            namespace + "/resources/baseline_plan.json",
        }
        if namespace == "diffusionledger_core":
            required.update({
                "AGENTS.md", "diffusionledger.py", "requirements.txt",
                "data/baseline_plan.json", "data/usage_aggregates.csv",
                "data/cycle_time_aggregates.csv",
                "data/refusal/usage_undersized.csv",
                "golden/expected_evidence_pack.json",
                "tools/mock_narrator.py",
            })
        else:
            required.update({
                "SKILL.md", "AUDIT.md", "ORCHESTRATION.md", "CONTEXT.md",
                "MODELS.md", "BENCHMARKS.md",
            })
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "host.zip"
            self.builder.skill_archive(ROOT, namespace, output)
            with zipfile.ZipFile(output) as archive:
                names = set(archive.namelist())
                self.assertTrue(required <= names, sorted(required - names))
                for name in sorted(required):
                    source = ROOT.joinpath(*PurePosixPath(name).parts)
                    self.assertEqual(source.read_bytes(), archive.read(name), name)
                for name in names:
                    self.assertNotIn("__pycache__", PurePosixPath(name).parts)
                    self.assertFalse(name.endswith((".pyc", ".pyo")), name)
                self._assert_local_links_present(archive)

    def test_demo_archive_keeps_local_documentation_links(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            wheel = Path(directory) / "fixture.whl"
            with zipfile.ZipFile(wheel, "w") as fixture:
                fixture.writestr(
                    "fixture-0.1.0.dist-info/METADATA",
                    "Metadata-Version: 2.4\n"
                    f"Name: {self.project['name']}\nVersion: 0.1.0\n\n",
                )
                for name in (
                    "cohort_usage.csv", "cycle_time.csv",
                    "baseline_plan.json", "fixture_catalog.json",
                ):
                    fixture.write(
                        ROOT / self.namespace / "resources" / name,
                        self.namespace + "/resources/" + name,
                    )
            output = Path(directory) / "demo.zip"
            self.builder.demo_archive(ROOT, [wheel], output, self.mode)
            with zipfile.ZipFile(output) as archive:
                manifest = json.loads(archive.read("release-manifest.json"))
                self.assertEqual(self.mode, manifest["demo_mode"])
                self.assertFalse(manifest["model_required"])
                self.assertEqual(wheel.read_bytes(), archive.read(wheel.name))
                if self.namespace == "diffusionledger_core":
                    self.assertEqual(
                        (ROOT / "data" / "baseline_plan.json").read_bytes(),
                        archive.read("data/baseline_plan.json"),
                    )
                self._assert_local_links_present(archive)


if __name__ == "__main__":
    unittest.main()
