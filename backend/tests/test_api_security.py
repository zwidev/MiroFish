"""HTTP-level tests for path confinement and fail-closed destructive auth."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.models.project import ProjectManager
from app.services.report_agent import ReportManager
from app.services.simulation_manager import SimulationManager
from app.services.simulation_runner import SimulationRunner


class ApiSecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.uploads = self.root / "uploads"
        self.projects = self.uploads / "projects"
        self.sims = self.uploads / "simulations"
        self.reports = self.uploads / "reports"
        self.projects.mkdir(parents=True)
        self.sims.mkdir()
        self.reports.mkdir()
        self.secret = self.uploads / "secret.txt"
        self.secret.write_text("do-not-delete", encoding="utf-8")

        self._orig = {
            "projects": ProjectManager.PROJECTS_DIR,
            "sims": SimulationManager.SIMULATION_DATA_DIR,
            "runner": SimulationRunner.RUN_STATE_DIR,
            "reports": ReportManager.REPORTS_DIR,
        }
        ProjectManager.PROJECTS_DIR = str(self.projects)
        SimulationManager.SIMULATION_DATA_DIR = str(self.sims)
        SimulationRunner.RUN_STATE_DIR = str(self.sims)
        ReportManager.REPORTS_DIR = str(self.reports)

        self.project = ProjectManager.create_project(name="api-safe")

        from app import create_app
        self.app = create_app()
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def tearDown(self):
        ProjectManager.PROJECTS_DIR = self._orig["projects"]
        SimulationManager.SIMULATION_DATA_DIR = self._orig["sims"]
        SimulationRunner.RUN_STATE_DIR = self._orig["runner"]
        ReportManager.REPORTS_DIR = self._orig["reports"]
        self.tmp.cleanup()

    def _auth(self, token="test-token"):
        return {"Authorization": f"Bearer {token}"}

    def test_health_stays_open(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_delete_fails_closed_when_token_not_configured(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": ""}, clear=False):
            os.environ.pop("MIROFISH_API_TOKEN", None)
            response = self.client.delete(f"/api/graph/project/{self.project.project_id}")
        self.assertEqual(response.status_code, 503)
        self.assertTrue((self.projects / self.project.project_id).exists())
        self.assertTrue(self.secret.exists())

    def test_encoded_dotdot_delete_cannot_wipe_uploads(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            unauth = self.client.delete("/api/graph/project/%2e%2e")
            self.assertEqual(unauth.status_code, 401)

            response = self.client.delete("/api/graph/project/%2e%2e", headers=self._auth())
            self.assertEqual(response.status_code, 400)
            raw = self.client.delete("/api/graph/project/..", headers=self._auth())
            self.assertEqual(raw.status_code, 400)

        self.assertTrue(self.secret.exists())
        self.assertTrue(self.projects.exists())
        self.assertTrue((self.projects / self.project.project_id).exists())

    def test_authenticated_delete_of_real_project_works(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            denied = self.client.delete(
                f"/api/graph/project/{self.project.project_id}",
                headers=self._auth("wrong-token"),
            )
            self.assertEqual(denied.status_code, 401)

            response = self.client.delete(
                f"/api/graph/project/{self.project.project_id}",
                headers=self._auth(),
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_json()["success"])

        self.assertFalse((self.projects / self.project.project_id).exists())
        self.assertTrue(self.secret.exists())

    def test_build_rejects_absolute_and_traversal_project_id(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            for project_id in ["../outside", str(self.root), "..", "%2e%2e"]:
                response = self.client.post(
                    "/api/graph/build",
                    headers=self._auth(),
                    data=json.dumps({"project_id": project_id}),
                    content_type="application/json",
                )
                self.assertEqual(response.status_code, 400, project_id)

    def test_posts_rejects_platform_traversal(self):
        sim_id = "sim_0123456789ab"
        (self.sims / sim_id).mkdir()
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            response = self.client.get(
                f"/api/simulation/{sim_id}/posts?platform=../../other/reddit",
                headers=self._auth(),
            )
            self.assertEqual(response.status_code, 400)

    def test_interview_history_rejects_traversal_simulation_id(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            response = self.client.post(
                "/api/simulation/interview/history",
                headers=self._auth(),
                data=json.dumps({"simulation_id": "../../other"}),
                content_type="application/json",
            )
            self.assertEqual(response.status_code, 400)

    def test_report_delete_rejects_dotdot(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            response = self.client.delete("/api/report/%2e%2e", headers=self._auth())
            self.assertEqual(response.status_code, 400)
        self.assertTrue(self.reports.exists())
        self.assertTrue(self.secret.exists())

    def test_reads_still_work_when_token_unset(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MIROFISH_API_TOKEN", None)
            response = self.client.get("/api/graph/project/list")
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.get_json()["success"])

    def test_reads_require_token_once_configured(self):
        with patch.dict(os.environ, {"MIROFISH_API_TOKEN": "test-token"}, clear=False):
            denied = self.client.get("/api/graph/project/list")
            self.assertEqual(denied.status_code, 401)
            allowed = self.client.get("/api/graph/project/list", headers=self._auth())
            self.assertEqual(allowed.status_code, 200)
            self.assertTrue(allowed.get_json()["success"])


if __name__ == "__main__":
    unittest.main()
