import unittest

from dependency_upgrade_advisor import parse_dependencies


def versions(text):
    return {dep.name: dep.version for dep in parse_dependencies(text)}


class RequirementsTests(unittest.TestCase):
    def test_packages_starting_with_http_are_kept_and_urls_skipped(self):
        text = """\
httpx==0.27.0
httptools>=0.6
http-ece
http://example.com/a.whl
https://example.com/b.whl
git+https://github.com/psf/requests
"""
        self.assertEqual(versions(text), {"httpx": "0.27.0", "httptools": "0.6", "http-ece": ""})

    def test_environment_markers_are_not_versions(self):
        text = """\
pywin32; sys_platform == "win32"
tomli<3; python_version >= "3.8"
requests>=2.31.0; python_version >= "3.12"
"""
        self.assertEqual(versions(text), {"pywin32": "", "tomli": "", "requests": "2.31.0"})


if __name__ == "__main__":
    unittest.main()
