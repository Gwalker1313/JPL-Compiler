import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LLVMBackendTests(unittest.TestCase):
    def test_compiles_and_runs_through_llvm_object_pipeline(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "answer.jpl"
            source.write_text("show 40 + 2\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                                     "-c", "-k", str(source)], cwd=ROOT, text=True,
                                    capture_output=True, check=True)
            self.assertIn("Compilation succeeded", result.stdout)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("define void @jpl_main", ir)
            self.assertNotIn("#include", ir)
            output = subprocess.run(["arch", "-x86_64", str(source.with_suffix(""))],
                                    text=True, capture_output=True, check=True)
            self.assertEqual(output.stdout, "42\n")


if __name__ == "__main__":
    unittest.main()
