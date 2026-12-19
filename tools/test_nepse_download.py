import pathlib
import shutil
import subprocess
import tempfile
import unittest
import os

SCRIPT = pathlib.Path(__file__).with_name("nepse-download.sh").read_text()

class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name)
        self.root = self.base / "Evidence proof " / "Desktop"
        self.root.mkdir(parents=True)
        self.script = self.base / "download.sh"
        self.script.write_text(SCRIPT.replace("/Volumes/Untitled 2/Evidence proof /Desktop/", str(self.root) + "/"))
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.curl = self.bin / "curl"
        self.curl.write_text("""#!/bin/bash
while [[ $# -gt 0 ]]; do
  if [[ "$1" = --output ]]; then out="$2"; shift 2; else shift; fi
done
printf "synthetic evidence" > "$out"
""")
        self.curl.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"])

    def run_download(self, name="archive.zip", url="https://example.invalid/source"):
        return subprocess.run(["bash", str(self.script), url, name], env=self.env, capture_output=True, text=True)

    def test_valid(self):
        result = self.run_download()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "archive.zip").read_text(), "synthetic evidence")
        self.assertIn("SHA256:", result.stdout)
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_existing(self):
        dest = self.root / "archive.zip"
        dest.write_text("original")
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(dest.read_text(), "original")

    def test_unavailable(self):
        self.root.rmdir()
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertFalse(self.root.exists())

    def test_traversal(self):
        self.assertNotEqual(self.run_download("../outside.zip").returncode, 0)
        self.assertFalse((self.root.parent / "outside.zip").exists())

    def test_http_rejected(self):
        self.assertNotEqual(self.run_download(url="http://example.invalid/").returncode, 0)

    def test_failed_transfer(self):
        self.curl.write_text("#!/bin/bash\nexit 22\n")
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(list(self.root.iterdir()), [])

if __name__ == "__main__":
    unittest.main()
