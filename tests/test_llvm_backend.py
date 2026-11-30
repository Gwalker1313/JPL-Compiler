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

    def test_combined_cpu_and_gpu_artifacts(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "kernel.jpl"
            source.write_text("let values = array [i : 4] i * 2\nshow values\n",
                              encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            self.assertTrue(source.with_suffix("").exists())
            self.assertTrue(source.with_suffix("").with_name("kernel.gpu").joinpath(
                "jpl_kernel_0.spv").exists())
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("@jpl_gpu_dispatch_i64_file", ir)
            self.assertIn("phi ptr", ir)
            self.assertNotIn("@jpl_gpu_launch_i64_file", ir)

    def test_gpu_input_loop_uses_the_unary_dispatch_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "chain.jpl"
            source.write_text(
                "let source = array [i : 4] i * 2\n"
                "let result = array [i : 4] source[i] * 3 + 1\n"
                "show result[3]\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("@jpl_gpu_dispatch_i64_unary_file", ir)

    def test_float_loop_has_gpu_dispatch_with_cpu_fallback_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "float.jpl"
            source.write_text(
                "let source = array [i : 4] to_float(i) * 1.5\n"
                "let result = array [i : 4] source[i] * 3.0 + 1.0\n"
                "show result[3]\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("@jpl_gpu_dispatch_f64_unary_file", ir)


if __name__ == "__main__":
    unittest.main()
