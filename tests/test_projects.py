import os
import tempfile
import unittest
from agentfreex.core.models import ProjectMetadata
from agentfreex.adapters.storage.json_project_storage import JsonProjectStorageAdapter


class TestJsonProjectStorage(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage_file = os.path.join(self.temp_dir.name, "projects.json")
        self.adapter = JsonProjectStorageAdapter(storage_path=self.storage_file)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_empty_initially(self):
        projects = self.adapter.list_projects()
        self.assertEqual(projects, [])

    def test_register_and_list(self):
        meta = self.adapter.register_project("modeltest", "/home/roberto/projects/modeltest")
        self.assertEqual(meta.name, "modeltest")
        self.assertEqual(meta.path, "/home/roberto/projects/modeltest")
        self.assertIsNotNone(meta.registered_at)

        projects = self.adapter.list_projects()
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].name, "modeltest")

    def test_get_project(self):
        self.adapter.register_project("my-app", "/home/roberto/projects/my-app")
        found = self.adapter.get_project("my-app")
        self.assertIsNotNone(found)
        self.assertEqual(found.path, "/home/roberto/projects/my-app")

        # Case-insensitive
        found_case = self.adapter.get_project("MY-APP")
        self.assertIsNotNone(found_case)
        self.assertEqual(found_case.name, "my-app")

        # Not found
        self.assertIsNone(self.adapter.get_project("nonexistent"))

    def test_update_existing_project(self):
        self.adapter.register_project("demo", "/tmp/demo1")
        self.adapter.register_project("demo", "/tmp/demo2")
        projects = self.adapter.list_projects()
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].path, "/tmp/demo2")

    def test_remove_project(self):
        self.adapter.register_project("proj1", "/tmp/proj1")
        self.adapter.register_project("proj2", "/tmp/proj2")
        self.assertEqual(len(self.adapter.list_projects()), 2)

        removed = self.adapter.remove_project("proj1")
        self.assertTrue(removed)
        projects = self.adapter.list_projects()
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].name, "proj2")

        # Remove nonexistent
        self.assertFalse(self.adapter.remove_project("proj1"))


if __name__ == "__main__":
    unittest.main()
