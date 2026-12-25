import pathlib
import subprocess
import tempfile
import unittest
import os

SCRIPT = pathlib.Path(__file__).with_name("nepse-download.sh").read_text()

class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = pathlib.Path(self.temp.name).resolve()
        self.root = self.base / "Evidence proof " / "Desktop"
        self.root.mkdir(parents=True)
        self.script = self.base / "download.sh"
        self.test_source = SCRIPT.replace("/Volumes/Untitled 2", str(self.base))
        # Synthetic mount substitution only; exercise the real exclusive rename.
        self.script.write_text(self.test_source.replace("os.path.ismount(volume)", "volume.is_dir()"))
        self.bin = self.base / "bin"
        self.bin.mkdir()
        self.curl = self.bin / "curl"
        self.curl.write_text("""#!/bin/bash
while [[ $# -gt 0 ]]; do
  if [[ "$1" = --output ]]; then out="$2"; shift 2; else shift; fi
done
printf "synthetic evidence" > "$out"
printf '%s' "${HTTP_STATUS:-200}"
""")
        self.curl.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"])

    def run_download(self, name="archive.zip", url="https://example.invalid/source", **env):
        return subprocess.run([ "bash", str(self.script), url, name],
                              env=dict(self.env, **env), capture_output=True, text=True)

    def test_valid(self):
        result = self.run_download()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "archive.zip").read_text(), "synthetic evidence")
        self.assertIn("SHA256:", result.stdout)
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def configure_darwin_volume_guard(self, actual_uuid):
        source = self.test_source.replace(
            "os.path.ismount(volume)", "volume.is_dir()"
        ).replace('if sys.platform == "darwin":', "if True:", 1)
        self.script.write_text(source)
        diskutil = self.bin / "diskutil"
        diskutil.write_text(
            "#!/bin/bash\ncat <<'PLIST'\n"
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n"
            "<!DOCTYPE plist PUBLIC \"-//Apple//DTD PLIST 1.0//EN\" "
            "\"http://www.apple.com/DTDs/PropertyList-1.0.dtd\">\n"
            "<plist version=\"1.0\"><dict><key>VolumeUUID</key><string>"
            + actual_uuid +
            "</string></dict></plist>\nPLIST\n"
        )
        diskutil.chmod(0o755)

    def test_darwin_guard_requires_owner_volume_uuid(self):
        self.configure_darwin_volume_guard("OWNER-UUID")
        result = self.run_download()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NEPSE_EVIDENCE_VOLUME_UUID", result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_darwin_guard_rejects_wrong_volume_uuid(self):
        self.configure_darwin_volume_guard("OTHER-UUID")
        result = self.run_download(NEPSE_EVIDENCE_VOLUME_UUID="OWNER-UUID")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match owner-approved identity", result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_darwin_guard_accepts_exact_owner_volume_uuid(self):
        self.configure_darwin_volume_guard("OWNER-UUID")
        result = self.run_download(NEPSE_EVIDENCE_VOLUME_UUID="owner-uuid")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "archive.zip").read_text(), "synthetic evidence")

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

    def test_terminal_3xx_with_body_rejected(self):
        result = self.run_download(HTTP_STATUS="302")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unexpected HTTP status 302", result.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_failed_transfer(self):
        self.curl.write_text("#!/bin/bash\nexit 22\n")
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(list(self.root.iterdir()), [])

    def simulate_collision(self, command):
        with self.curl.open("a") as f:
            f.write(command + "\n")

    def test_unmounted_volume_rejected(self):
        self.script.write_text(self.test_source)
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_directory_collision_during_transfer(self):
        self.simulate_collision('mkdir "$(dirname "$(dirname "$out")")/archive.zip"')
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(list((self.root / "archive.zip").iterdir()), [])

    def test_symlink_collision_during_transfer(self):
        elsewhere = self.base / "outside"
        elsewhere.mkdir()
        self.simulate_collision('ln -s "' + str(elsewhere) + '" "$(dirname "$(dirname "$out")")/archive.zip"')
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual(list(elsewhere.iterdir()), [])
        self.assertTrue((self.root / "archive.zip").is_symlink())

    def test_file_collision_during_transfer(self):
        self.simulate_collision('printf original > "$(dirname "$(dirname "$out")")/archive.zip"')
        self.assertNotEqual(self.run_download().returncode, 0)
        self.assertEqual((self.root / "archive.zip").read_text(), "original")

if __name__ == "__main__":
    unittest.main()
