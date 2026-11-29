#include "jpl_gpu.h"

/*
 * Linked by non-Vulkan builds, including macOS CPU builds. This is a real
 * fallback implementation rather than pretending a MoltenVK device can meet
 * JPL's Float64 contract. Replace it with the Windows Vulkan SDK build after
 * device-feature probing and descriptor/error-buffer support are implemented.
 */
jpl_gpu_status jpl_gpu_init(void) { return JPL_GPU_UNAVAILABLE; }
int jpl_gpu_supports(uint32_t kernel_id, int requires_float64) {
  (void)kernel_id;
  (void)requires_float64;
  return 0;
}
void jpl_gpu_shutdown(void) {}
