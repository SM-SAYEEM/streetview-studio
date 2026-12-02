import os, unittest
import helpers, jobs
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
class LiveModules(unittest.TestCase):
    def test_modules_come_from_repo_root(self):
        for module in (helpers, jobs):
            self.assertEqual(os.path.dirname(os.path.abspath(module.__file__)), ROOT, module.__file__)
