#ifndef JPL_GPU_H
#define JPL_GPU_H

#include <stdint.h>

/*
 * CPU code must call supports before launch. A false result is normal: it
 * means that the ordinary CPU lowering remains authoritative. The Vulkan
 * implementation belongs in the Windows runtime build, not in a shader.
 */
typedef enum {
  JPL_GPU_UNAVAILABLE = 0,
  JPL_GPU_READY = 1,
  JPL_GPU_UNSUPPORTED_FEATURES = 2,
} jpl_gpu_status;

jpl_gpu_status jpl_gpu_init(void);
int jpl_gpu_supports(uint32_t kernel_id, int requires_float64);
void jpl_gpu_shutdown(void);

/* Reports the features selected by the real Vulkan dispatcher. */
int jpl_gpu_has_int64(void);
int jpl_gpu_has_float64(void);
/* Returns a host-visible, GPU-backed JPL array buffer, or NULL for fallback. */
int64_t *jpl_gpu_dispatch_i64_file(const char *spv_path, uint32_t element_count);
int64_t *jpl_gpu_dispatch_i64_unary_file(const char *spv_path, uint32_t element_count,
                                         const int64_t *input, uint64_t input_count);
double *jpl_gpu_dispatch_f64_file(const char *spv_path, uint32_t element_count);
double *jpl_gpu_dispatch_f64_unary_file(const char *spv_path, uint32_t element_count,
                                        const double *input, uint64_t input_count);
int jpl_gpu_launch_i64_file(const char *spv_path, uint32_t element_count,
                            int64_t *output);

#endif
