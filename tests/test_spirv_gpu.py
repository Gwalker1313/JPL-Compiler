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

    def test_division_stays_a_cpu_fallback_until_checked_lowering_exists(self):
        _, manifest, modules = self.run_gpu_dump("let x = array [i : 20] i / 2\n")
        self.assertFalse(manifest["kernels"][0]["eligible"])
        self.assertIn("checked", manifest["kernels"][0]["reason"])
        self.assertEqual(modules, {})


if __name__ == "__main__":
    unittest.main()
