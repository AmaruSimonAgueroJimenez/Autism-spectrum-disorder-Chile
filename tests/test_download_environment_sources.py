"""Perfil ambiental del descargador: catálogo, resolución sin red, auditoría y punto de entrada."""
import contextlib
import csv
import io
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import unquote, urlsplit
import zipfile


REPO_ROOT = Path(__file__).resolve().parents[1]
DOWNLOAD_DIR = REPO_ROOT / "scripts" / "downloads"
sys.path.insert(0, str(DOWNLOAD_DIR))

from download_chile_sources import (  # noqa: E402
    _normalise_url,
    audit_shared_data,
    build_parser,
    load_catalog,
    main,
    resolve_source,
    select_sources,
)


# id -> (archivos, primer año, último año); las fuentes sin serie anual llevan None.
AUTOMATIC = {
    "retc_water_emissions": (20, 2005, 2024),
    "retc_sewer_transfers": (16, 2005, 2020),
    "retc_hazwaste_generation": (20, 2006, 2025),
    "retc_hazwaste_recipients": (20, 2006, 2025),
    "retc_sewage_sludge": (12, 2014, 2025),
    "retc_establishments": (1, None, None),
    "ine_agro_census_2021_tables": (21, None, None),
    "ine_agro_census_2021_microdata": (18, None, None),
    "ine_agro_census_2021_docs": (6, None, None),
    "ine_agro_census_2007_tables": (18, None, None),
    "censo2024_housing_services": (1, None, None),
    "censo2017_water_origin": (6, None, None),
    "dga_water_quality_stations": (1, None, None),
}
NOT_AUTOMATIC = {
    "dga_water_quality_measurements": "manual",
    "bcn_water_origin_communal": "manual",
    "sma_snifa_open_data": "manual",
    "mma_contaminated_soil_register": "restricted",
}
HOSTS = {"datosretc.mma.gob.cl", "www.ine.gob.cl", "censo2024.ine.gob.cl", "dga.mop.gob.cl"}
RETC_URL = re.compile(
    r"https://datosretc\.mma\.gob\.cl/dataset/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"
    r"/resource/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})/download/([A-Za-z0-9._-]+)"
)
MICRODATA_BYTES = 331_658_529


def _zip_bytes() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("contenido.txt", "prueba")
    return buffer.getvalue()


def _placeholder(name: str) -> bytes:
    """Contenido mínimo que supera la validación de formato de cada extensión."""
    suffix = name.rsplit(".", 1)[-1].lower()
    if suffix in {"zip", "xlsx"}:
        return _zip_bytes()
    if suffix == "xls":
        return bytes.fromhex("d0cf11e0a1b11ae1") + b"\0" * 8
    if suffix == "rar":
        return b"Rar!\x1a\x07\x00" + b"\0" * 8
    if suffix == "pdf":
        return b"%PDF-1.4\n"
    return "año;comuna\n2019;Colina\n".encode("latin-1")


class EnvironmentCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(DOWNLOAD_DIR / "source_catalog.json")
        cls.by_id = {source["id"]: source for source in cls.catalog["sources"]}
        cls.artifacts = {
            source_id: resolve_source(cls.by_id[source_id], None, None) for source_id in AUTOMATIC
        }

    def test_environment_profile_selects_exactly_the_environment_sources(self):
        selected = select_sources(self.catalog, "environment", None)
        self.assertEqual(
            [source["id"] for source in selected], list(AUTOMATIC) + list(NOT_AUTOMATIC)
        )
        for source in selected:
            self.assertIn("environment", source["groups"], source["id"])
            expected = NOT_AUTOMATIC.get(source["id"], "automatic")
            self.assertEqual(source["access"], expected, source["id"])
            self.assertEqual(source["storage"], "project", source["id"])

    def test_earlier_profiles_keep_their_sources(self):
        profiles = self.catalog["profiles"]
        self.assertEqual(profiles["hospital"], ["hospital"])
        self.assertEqual(
            profiles["context"], ["coverage", "population", "surveys", "education", "territory"]
        )
        self.assertEqual(profiles["core"], ["hospital"] + profiles["context"])
        environment = set(AUTOMATIC) | set(NOT_AUTOMATIC)
        for profile in ("hospital", "context", "core"):
            ids = {source["id"] for source in select_sources(self.catalog, profile, None)}
            self.assertFalse(ids & environment, profile)
        everything = {source["id"] for source in select_sources(self.catalog, "all", None)}
        self.assertLessEqual(environment, everything)

    def test_automatic_sources_resolve_offline_to_unique_https_files(self):
        seen: dict[Path, str] = {}
        for source_id, (count, _, _) in AUTOMATIC.items():
            source = self.by_id[source_id]
            self.assertEqual(source["kind"], "direct", source_id)
            artifacts = self.artifacts[source_id]
            self.assertEqual(len(artifacts), count, source_id)
            destination = Path(source["destination"])
            for artifact in artifacts:
                parts = urlsplit(artifact.url)
                self.assertEqual(parts.scheme, "https", artifact.url)
                self.assertIn(parts.hostname, HOSTS, artifact.url)
                # La URL del catálogo es exactamente la que se solicita: ASCII y ya codificada.
                self.assertTrue(artifact.url.isascii(), artifact.url)
                self.assertEqual(_normalise_url(artifact.url), artifact.url)
                self.assertEqual(artifact.storage, "project")
                self.assertFalse(artifact.large)
                self.assertIn(destination, artifact.relative_path.parents, artifact.relative_path)
                remote_suffix = PurePosixPath(unquote(parts.path)).suffix.lower()
                self.assertEqual(artifact.relative_path.suffix, remote_suffix, artifact.url)
                self.assertNotIn(artifact.relative_path, seen, artifact.relative_path)
                seen[artifact.relative_path] = source_id
        self.assertEqual(len(seen), sum(count for count, _, _ in AUTOMATIC.values()))

    def test_retc_series_pair_each_year_with_its_own_resource(self):
        resource_ids: set[str] = set()
        for source_id, (count, first, last) in AUTOMATIC.items():
            if not source_id.startswith("retc_"):
                continue
            artifacts = self.artifacts[source_id]
            matches = [RETC_URL.fullmatch(artifact.url) for artifact in artifacts]
            self.assertTrue(all(matches), source_id)
            self.assertEqual(len({match.group(1) for match in matches}), 1, source_id)
            for match in matches:
                self.assertNotIn(match.group(2), resource_ids, match.group(0))
                resource_ids.add(match.group(2))
            if first is None:
                self.assertEqual([artifact.year for artifact in artifacts], [None])
                continue
            self.assertEqual(
                [artifact.year for artifact in artifacts], list(range(first, last + 1)), source_id
            )
            for artifact, match in zip(artifacts, matches):
                published = re.findall(r"(?<!\d)(20\d{2})(?!\d)", match.group(3))
                self.assertEqual(published, [str(artifact.year)], match.group(3))
                self.assertIn(f"_{artifact.year}.", artifact.relative_path.name)
        self.assertEqual(len(resource_ids), 20 + 16 + 20 + 20 + 12 + 1)

    def test_year_filter_limits_only_the_annual_series(self):
        water = resolve_source(self.by_id["retc_water_emissions"], None, (2019, 2021))
        self.assertEqual(
            [artifact.relative_path.name for artifact in water],
            ["emisiones_agua_2019.csv", "emisiones_agua_2020.csv", "emisiones_agua_2021.csv"],
        )
        self.assertEqual(resolve_source(self.by_id["retc_sewer_transfers"], None, (2021, 2024)), [])
        microdata = resolve_source(self.by_id["ine_agro_census_2021_microdata"], None, (2019, 2021))
        self.assertEqual(len(microdata), 18)

    def test_ine_sizes_are_pinned_and_the_documented_total_holds(self):
        for source_id in AUTOMATIC:
            if not source_id.startswith(("ine_agro_census", "censo2017")):
                continue
            for artifact in self.artifacts[source_id]:
                self.assertIsInstance(artifact.remote_size, int, artifact.url)
                self.assertGreater(artifact.remote_size, 0, artifact.url)
        microdata = self.artifacts["ine_agro_census_2021_microdata"]
        self.assertEqual(sum(artifact.remote_size for artifact in microdata), MICRODATA_BYTES)
        self.assertIn("331.658.529", self.by_id["ine_agro_census_2021_microdata"]["notes"])
        names = {artifact.relative_path.name for artifact in microdata}
        self.assertLessEqual({"seccion_8.csv", "seccion_11.csv", "seccion_9_frutales.csv"}, names)

    def test_audit_checks_count_the_files_each_source_delivers(self):
        checks = [
            check for check in self.catalog["audit_checks"] if check["source_id"] in AUTOMATIC
        ]
        self.assertEqual({check["source_id"] for check in checks}, set(AUTOMATIC))
        for check in checks:
            self.assertEqual(check.get("storage"), "project", check["id"])
            self.assertTrue(check.get("required"), check["id"])
            paths = [
                PurePosixPath(artifact.relative_path.as_posix())
                for artifact in self.artifacts[check["source_id"]]
            ]
            if "glob" in check:
                pattern = PurePosixPath(check["glob"])
                matched = [
                    path
                    for path in paths
                    if len(path.parts) == len(pattern.parts) and path.match(check["glob"])
                ]
                self.assertEqual(len(matched), check["min_count"], check["id"])
                self.assertGreater(len(matched), 0, check["id"])
            else:
                self.assertIn(PurePosixPath(check["path"]), paths, check["id"])

    def test_audit_passes_on_a_complete_layout_and_reports_a_missing_year(self):
        selected = {"retc_sewage_sludge", "retc_establishments", "dga_water_quality_stations",
                    "censo2017_water_origin"}
        with tempfile.TemporaryDirectory() as temporary:
            data_root = Path(temporary) / "datos"
            project_root = data_root / "Autism"
            for source_id in selected:
                for artifact in self.artifacts[source_id]:
                    target = project_root / artifact.relative_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(_placeholder(target.name))
            with contextlib.redirect_stdout(io.StringIO()):
                complete = audit_shared_data(self.catalog, data_root, None, selected, project_root)
            self.assertEqual(complete, 0)
            # Nada de lo ambiental se busca en el almacén compartido.
            self.assertEqual([item.name for item in data_root.iterdir()], ["Autism"])
            (project_root / "Ambiente/RETC/Lodos_PTAS/lodos_ptas_2019.csv").write_bytes(b"")
            log = io.StringIO()
            with contextlib.redirect_stdout(log):
                missing = audit_shared_data(self.catalog, data_root, None, selected, project_root)
            self.assertEqual(missing, 1)
            self.assertIn("mínimo esperado=12", log.getvalue())

    def test_registry_rows_agree_with_the_catalog(self):
        with (DOWNLOAD_DIR / "source_registry.csv").open(newline="", encoding="utf-8") as handle:
            registry = {row["id"]: row for row in csv.DictReader(handle)}
        for source_id in list(AUTOMATIC) + list(NOT_AUTOMATIC):
            source, row = self.by_id[source_id], registry[source_id]
            self.assertEqual(row["access"], source["access"], source_id)
            self.assertEqual(row["large"], "false", source_id)
            self.assertEqual(row["landing_url"], source["landing_url"], source_id)
            for field in ("organism", "coverage", "geography", "unit", "purpose", "main_limitation"):
                self.assertTrue(row[field].strip(), (source_id, field))


class EnvironmentEntryPointTests(unittest.TestCase):
    def test_parser_accepts_the_environment_profile(self):
        args = build_parser("core").parse_args(["--profile", "environment", "--dry-run"])
        self.assertEqual(args.profile, "environment")
        self.assertEqual(build_parser("environment").parse_args([]).profile, "environment")

    def test_list_mode_names_every_environment_source_without_network(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--list"], default_profile="environment")
        self.assertEqual(code, 0)
        listed = output.getvalue()
        for source_id in list(AUTOMATIC) + list(NOT_AUTOMATIC):
            self.assertIn(source_id, listed)
        self.assertNotIn("grd_publico", listed)

    def test_wrapper_script_runs_with_the_environment_default(self):
        script = REPO_ROOT / "scripts" / "download_environment_data.py"
        environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
        completed = subprocess.run(
            [sys.executable, str(script), "--list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=environment,
            timeout=120,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("retc_water_emissions", completed.stdout)
        self.assertIn("mma_contaminated_soil_register", completed.stdout)
        self.assertNotIn("deis_egresos", completed.stdout)


if __name__ == "__main__":
    unittest.main()
