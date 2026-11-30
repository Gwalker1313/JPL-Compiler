#include <stdio.h>
#include "jpl_gpu.h"

int main(void) {
  jpl_gpu_status status = jpl_gpu_init();
  printf("status=%d int64=%d float64=%d\n", status,
         jpl_gpu_has_int64(), jpl_gpu_has_float64());
  jpl_gpu_shutdown();
  return status == JPL_GPU_UNAVAILABLE;
}
