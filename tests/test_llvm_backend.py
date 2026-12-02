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

    def test_gpu_multidimensional_multi_input_map_uses_general_dispatch_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "map2d.jpl"
            source.write_text(
                "let a = array [i : 2, j : 3] i * 10 + j\n"
                "let b = array [i : 2, j : 3] i + j\n"
                "let c = array [i : 2, j : 3] if a[i, j] > b[i, j] then a[i, j] else b[i, j]\n"
                "show c\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("@jpl_gpu_dispatch_i64_multi_file", ir)

    def test_gpu_sum_preserves_the_cpu_fold_as_a_runtime_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sum.jpl"
            source.write_text("show sum [i : 32] i * 3\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("sumgpu", ir)
            self.assertIn("@jpl_gpu_release", ir)

    def test_rgba_loop_uses_the_gpu_layout_dispatch_abi(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "rgba.jpl"
            source.write_text(
                "let pixels = array [i : 2] rgba {to_float(i), 0.0, 0.0, 1.0}\n"
                "show pixels[1].r\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", "-g", "-k", str(source)], cwd=ROOT, check=True)
            self.assertIn("@jpl_gpu_dispatch_rgba_multi_dims_file",
                          source.with_suffix(".ll").read_text(encoding="utf-8"))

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

    def test_struct_arrays_nested_arrays_and_padded_aggregate_layout(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "aggregate.jpl"
            source.write_text(
                "struct entry {\n"
                "  enabled : bool\n"
                "  value : int\n"
                "  payload : int[]\n"
                "}\n"
                "let entries = array[i : 3] entry{i % 2 == 0, i * 10, [i, i + 1]}\n"
                "let matrix = [[1, 2], [3, 4]]\n"
                "show entries\n"
                "show entries[1].value\n"
                "show entries[2].payload\n"
                "show matrix\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                                     "-c", "-k", str(source)], cwd=ROOT, text=True,
                                    capture_output=True, check=True)
            self.assertIn("Compilation succeeded", result.stdout)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("%struct.entry = type {i1, i64, {i64, ptr}}", ir)
            self.assertIn("ptrtoint ptr", ir)
            output = subprocess.run(["arch", "-x86_64", str(source.with_suffix(""))],
                                    text=True, capture_output=True, check=True)
            self.assertEqual(output.stdout,
                             "[{true, 0, [0, 1]}, {false, 10, [1, 2]}, {true, 20, [2, 3]}]\n"
                             "10\n[2, 3]\n[[1, 2], [3, 4]]\n")

    def test_void_function_calls_and_void_show(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "void.jpl"
            source.write_text(
                "fn note() : void {\n"
                "}\n"
                "show note()\n"
                "show if true then void else void\n", encoding="utf-8")
            subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                            "-c", str(source)], cwd=ROOT, check=True)
            output = subprocess.run(["arch", "-x86_64", str(source.with_suffix(""))],
                                    text=True, capture_output=True, check=True)
            self.assertEqual(output.stdout, "void\nvoid\n")

    def test_image_write_uses_the_scalar_runtime_abi(self):
        """Link the image writer, which is intentionally not struct-by-value."""
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "image.jpl"
            source.write_text(
                "read image \"input.png\" to input[h, w]\n"
                "write image input to \"output.png\"\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                                     "-c", "-k", str(source)], cwd=ROOT, text=True,
                                    capture_output=True, check=True)
            self.assertIn("Compilation succeeded", result.stdout)
            ir = source.with_suffix(".ll").read_text(encoding="utf-8")
            self.assertIn("@read_image_parts", ir)
            self.assertIn("@write_image_parts", ir)
            self.assertIn("define void @jpl_main(i64 %count, ptr %data)", ir)


if __name__ == "__main__":
    unittest.main()
