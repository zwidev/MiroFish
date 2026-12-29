"""Path-escape and auth tests for project/simulation/report filesystem access."""

import json
import os
import tempfile
import unittest
from pathlib import Path

from app.models.project import ProjectManager
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager
from app.services.simulation_runner import SimulationRunner
from app.utils.safe_paths import (
    PROJECT_ID_RE,
    REPORT_ID_RE,
    SIMULATION_ID_RE,
    UnsafePathError,
    confined_project_dir,
    confined_report_dir,
    confined_simulation_dir,
    validate_platform,
    validate_resource_id,
)


ESCAPE_IDS = [
    "..",
    "../",
    "../..",
    "%2e%2e",
    "%2e%2e%2f",
    "%252e%252e",
    "/tmp/evil",
    "\\..\\..",
    "proj_aaaaaaaaaaaa/../..",
    "....",
    "..\\",
    "proj_AAAAAAAAAAAA",  # minted IDs are lowercase hex
    "proj_short",
    "",
]


class SafePathUnitTests(unittest.TestCase):
    def test_minted_ids_are_accepted(self):
        self.assertEqual(validate_resource_id("proj_0123456789ab", PROJECT_ID_RE), "proj_0123456789ab")
        self.assertEqual(validate_resource_id("sim_0123456789ab", SIMULATION_ID_RE), "sim_0123456789ab")
        self.assertEqual(validate_resource_id("report_0123456789ab", REPORT_ID_RE), "report_0123456789ab")

    def test_escape_ids_are_rejected(self):
        for value in ESCAPE_IDS:
            with self.subTest(value=value):
                with self.assertRaises(UnsafePathError):
                    validate_resource_id(value, PROJECT_ID_RE)

    def test_platform_allowlist(self):
        self.assertEqual(validate_platform("twitter"), "twitter")
        self.assertEqual(validate_platform("reddit"), "reddit")
        with self.assertRaises(UnsafePathError):
            validate_platform("../../etc/passwd")
        with self.assertRaises(UnsafePathError):
            validate_platform("twitter/../../x")


class ProjectPathEscapeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.uploads = self.root / "uploads"
        self.projects = self.uploads / "projects"
        self.projects.mkdir(parents=True)
        self.secret = self.uploads / "secret.txt"
        self.secret.write_text("do-not-delete", encoding="utf-8")
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "project.json").write_text(
            json.dumps({"project_id": "proj_ffffffffffff", "name": "outside"}),
            encoding="utf-8",
        )

        self._orig_projects = ProjectManager.PROJECTS_DIR
        ProjectManager.PROJECTS_DIR = str(self.projects)

        self.project = ProjectManager.create_project(name="safe")
        self.project_dir = self.projects / self.project.project_id

    def tearDown(self):
        ProjectManager.PROJECTS_DIR = self._orig_projects
        self.tmp.cleanup()

    def test_delete_dotdot_does_not_remove_uploads_tree(self):
        self.assertFalse(ProjectManager.delete_project(".."))
        self.assertTrue(self.secret.exists())
        self.assertTrue(self.project_dir.exists())
        self.assertTrue(self.projects.exists())

    def test_delete_encoded_and_absolute_ids_are_rejected(self):
        for value in ["%2e%2e", str(self.outside), "../outside", "proj_0123456789ab/../../uploads"]:
            with self.subTest(value=value):
                self.assertFalse(ProjectManager.delete_project(value))
        self.assertTrue(self.secret.exists())
        self.assertTrue((self.outside / "project.json").exists())

    def test_get_project_cannot_read_outside_project_json(self):
        self.assertIsNone(ProjectManager.get_project(".."))
        self.assertIsNone(ProjectManager.get_project(str(self.outside)))
        self.assertIsNone(ProjectManager.get_project("../outside"))
        self.assertIsNone(ProjectManager.get_extracted_text(".."))

    def test_symlink_escape_is_rejected_for_read_and_delete(self):
        link_id = "proj_abcdefabcdef"
        link_path = self.projects / link_id
        os.symlink(self.outside, link_path)
        self.assertIsNone(ProjectManager.get_project(link_id))
        self.assertFalse(ProjectManager.delete_project(link_id))
        self.assertTrue((self.outside / "project.json").exists())
        self.assertTrue(link_path.is_symlink())

    def test_legitimate_create_read_delete_still_works(self):
        loaded = ProjectManager.get_project(self.project.project_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded.name, "safe")
        self.assertTrue(ProjectManager.delete_project(self.project.project_id))
        self.assertFalse(self.project_dir.exists())
        self.assertTrue(self.secret.exists())

    def test_confined_project_dir_stays_inside_root(self):
        resolved = confined_project_dir(str(self.projects), self.project.project_id)
        self.assertTrue(resolved.startswith(os.path.realpath(self.projects)))
        with self.assertRaises(UnsafePathError):
            confined_project_dir(str(self.projects), "..")


class SimulationAndReportPathEscapeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.sims = self.root / "simulations"
        self.reports = self.root / "reports"
        self.sims.mkdir()
        self.reports.mkdir()
        self.secret_db_dir = self.root / "other"
        self.secret_db_dir.mkdir()
        (self.secret_db_dir / "reddit_simulation.db").write_bytes(b"not-a-real-db")

        self._orig_sim_mgr = SimulationManager.SIMULATION_DATA_DIR
        self._orig_runner = SimulationRunner.RUN_STATE_DIR
        self._orig_reports = ReportManager.REPORTS_DIR
        SimulationManager.SIMULATION_DATA_DIR = str(self.sims)
        SimulationRunner.RUN_STATE_DIR = str(self.sims)
        ReportManager.REPORTS_DIR = str(self.reports)

    def tearDown(self):
        SimulationManager.SIMULATION_DATA_DIR = self._orig_sim_mgr
        SimulationRunner.RUN_STATE_DIR = self._orig_runner
        ReportManager.REPORTS_DIR = self._orig_reports
        self.tmp.cleanup()

    def test_simulation_manager_rejects_traversal_and_does_not_create_outside_dirs(self):
        manager = SimulationManager()
        self.assertIsNone(manager.get_simulation(".."))
        self.assertIsNone(manager.get_simulation("../other"))
        self.assertIsNone(manager.get_simulation(str(self.secret_db_dir)))
        self.assertFalse((self.root / "state.json").exists())
        with self.assertRaises(UnsafePathError):
            confined_simulation_dir(str(self.sims), "..")

    def test_interview_history_rejects_traversal(self):
        history = SimulationRunner.get_interview_history("../../other")
        self.assertEqual(history, [])
        history = SimulationRunner.get_interview_history("..")
        self.assertEqual(history, [])

    def test_cleanup_rejects_traversal(self):
        result = SimulationRunner.cleanup_simulation_logs("..")
        self.assertFalse(result["success"])
        self.assertTrue(self.sims.exists())

    def test_report_delete_and_read_reject_traversal(self):
        marker = self.root / "keep.txt"
        marker.write_text("keep", encoding="utf-8")
        self.assertIsNone(ReportManager.get_report(".."))
        self.assertFalse(ReportManager.delete_report(".."))
        self.assertFalse(ReportManager.delete_report("../"))
        self.assertTrue(marker.exists())
        self.assertTrue(self.reports.exists())
        with self.assertRaises(UnsafePathError):
            confined_report_dir(str(self.reports), str(self.root))

    def test_symlink_simulation_dir_is_rejected(self):
        link_id = "sim_abcdefabcdef"
        os.symlink(self.secret_db_dir, self.sims / link_id)
        manager = SimulationManager()
        self.assertIsNone(manager.get_simulation(link_id))
        self.assertTrue((self.secret_db_dir / "reddit_simulation.db").exists())


if __name__ == "__main__":
    unittest.main()
