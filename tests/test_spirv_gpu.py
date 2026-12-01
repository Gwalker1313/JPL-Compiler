import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class SpirvGpuTests(unittest.TestCase):
    def run_gpu_dump(self, source):
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / "kernel.jpl"
            program.write_text(source, encoding="utf-8")
            result = subprocess.run([sys.executable, str(ROOT / "src" / "compiler.py"),
                                     "-g", str(program)], cwd=ROOT,
                                    text=True, capture_output=True, check=True)
            artifact_dir = program.with_suffix("").with_name("kernel.gpu")
            manifest = json.loads((artifact_dir / "manifest.json").read_text())
            modules = {name: (artifact_dir / name).read_bytes()
                       for name in manifest["modules"]}
            return result, manifest, modules

    def test_scalar_loop_produces_shader_spirv(self):
        _, manifest, modules = self.run_gpu_dump("let x = array [i : 20] i * 2\n")
        kernel = manifest["kernels"][0]
        self.assertTrue(kernel["eligible"])
        self.assertEqual(kernel["interface"]["push_constants"][0]["name"],
                         "element_count")
        binary = modules["jpl_kernel_0.spv"]
        self.assertEqual(struct.unpack_from("<I", binary)[0], 0x07230203)
        self.assertEqual(len(binary) % 4, 0)

    def test_checked_integer_division_emits_an_error_buffer_kernel(self):
        _, manifest, modules = self.run_gpu_dump("let x = array [i : 20] i / 2\n")
        self.assertTrue(manifest["kernels"][0]["eligible"])
        self.assertIn("jpl_kernel_0.spv", modules)

    def test_rank_one_int_input_can_chain_gpu_array_loops(self):
        _, manifest, modules = self.run_gpu_dump(
            "let source = array [i : 20] i * 2\n"
            "let result = array [i : 20] source[i] * 3 + 1\n")
        self.assertEqual(len(manifest["kernels"]), 2)
        chained = manifest["kernels"][1]
        self.assertTrue(chained["eligible"])
        self.assertEqual(chained["interface"]["input"], {
            "set": 0, "binding": 1, "element": "int", "name": "source",
        })
        self.assertIn("jpl_kernel_1.spv", modules)

    def test_rank_one_float_input_is_emitted_for_float64_capable_devices(self):
        _, manifest, modules = self.run_gpu_dump(
            "let source = array [i : 4] to_float(i) * 1.5\n"
            "let result = array [i : 4] source[i] * 3.0 + 1.0\n")
        self.assertTrue(manifest["kernels"][0]["eligible"])
        chained = manifest["kernels"][1]
        self.assertTrue(chained["eligible"])
        self.assertEqual(chained["result_type"], "float")
        self.assertEqual(chained["interface"]["input"]["element"], "float")
        self.assertIn("jpl_kernel_1.spv", modules)

    def test_multidimensional_and_two_input_map_are_emitted(self):
        _, manifest, modules = self.run_gpu_dump(
            "let a = array [i : 2, j : 3] i * 10 + j\n"
            "let b = array [i : 2, j : 3] i + j\n"
            "let c = array [i : 2, j : 3] if a[i, j] > b[i, j] then a[i, j] else b[i, j]\n")
        kernel = manifest["kernels"][2]
        self.assertTrue(kernel["eligible"])
        self.assertEqual([item["name"] for item in kernel["interface"]["inputs"]], ["a", "b"])
        self.assertIn("jpl_kernel_2.spv", modules)

    def test_pure_jpl_function_is_inlined_for_a_kernel(self):
        _, manifest, modules = self.run_gpu_dump(
            "fn twice(x : int) : int {\n"
            "  return x * 2\n"
            "}\n"
            "let values = array [i : 8] twice(i)\n")
        self.assertTrue(manifest["kernels"][0]["eligible"])
        self.assertIn("jpl_kernel_0.spv", modules)

    def test_sum_emits_a_gpu_map_for_the_deterministic_host_fold(self):
        _, manifest, modules = self.run_gpu_dump("show sum [i : 32] i * 3\n")
        kernel = manifest["kernels"][0]
        self.assertTrue(kernel["eligible"])
        self.assertEqual(kernel["kind"], "sum")
        self.assertIn("jpl_kernel_0.spv", modules)

    def test_rgba_output_uses_the_defined_32_byte_gpu_layout(self):
        _, manifest, modules = self.run_gpu_dump(
            "let pixels = array [i : 2] rgba {to_float(i), 0.0, 0.0, 1.0}\n")
        kernel = manifest["kernels"][0]
        self.assertTrue(kernel["eligible"])
        self.assertEqual(kernel["result_type"], "rgba")
        self.assertIn("jpl_kernel_0.spv", modules)


if __name__ == "__main__":
    unittest.main()
