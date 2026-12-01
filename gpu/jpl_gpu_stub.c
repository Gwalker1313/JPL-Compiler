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
int jpl_gpu_has_int64(void) { return 0; }
int jpl_gpu_has_float64(void) { return 0; }
void jpl_gpu_retain(const void *mapped) { (void)mapped; }
void jpl_gpu_release(const void *mapped) { (void)mapped; }
int64_t *jpl_gpu_dispatch_i64_file(const char *path, uint32_t count) { (void)path; (void)count; return 0; }
int64_t *jpl_gpu_dispatch_i64_unary_file(const char *path, uint32_t count, const int64_t *input, uint64_t input_count) { (void)path; (void)count; (void)input; (void)input_count; return 0; }
double *jpl_gpu_dispatch_f64_file(const char *path, uint32_t count) { (void)path; (void)count; return 0; }
double *jpl_gpu_dispatch_f64_unary_file(const char *path, uint32_t count, const double *input, uint64_t input_count) { (void)path; (void)count; (void)input; (void)input_count; return 0; }
int64_t *jpl_gpu_dispatch_i64_multi_file(const char *path, uint32_t count, const void *const *inputs, const uint64_t *input_counts, uint32_t input_count) { (void)path; (void)count; (void)inputs; (void)input_counts; (void)input_count; return 0; }
double *jpl_gpu_dispatch_f64_multi_file(const char *path, uint32_t count, const void *const *inputs, const uint64_t *input_counts, uint32_t input_count) { (void)path; (void)count; (void)inputs; (void)input_counts; (void)input_count; return 0; }
int64_t *jpl_gpu_dispatch_i64_multi_dims_file(const char *path, uint32_t count, const void *const *inputs, const uint64_t *input_counts, uint32_t input_count, const uint64_t *dimensions, uint32_t rank) { (void)path; (void)count; (void)inputs; (void)input_counts; (void)input_count; (void)dimensions; (void)rank; return 0; }
double *jpl_gpu_dispatch_f64_multi_dims_file(const char *path, uint32_t count, const void *const *inputs, const uint64_t *input_counts, uint32_t input_count, const uint64_t *dimensions, uint32_t rank) { (void)path; (void)count; (void)inputs; (void)input_counts; (void)input_count; (void)dimensions; (void)rank; return 0; }
void *jpl_gpu_dispatch_rgba_multi_dims_file(const char *path, uint32_t count, const void *const *inputs, const uint64_t *input_counts, uint32_t input_count, const uint64_t *dimensions, uint32_t rank) { (void)path; (void)count; (void)inputs; (void)input_counts; (void)input_count; (void)dimensions; (void)rank; return 0; }
int jpl_gpu_launch_i64_file(const char *path, uint32_t count, int64_t *output) { (void)path; (void)count; (void)output; return 0; }
