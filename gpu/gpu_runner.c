#include <stdio.h>
#include <stdlib.h>
#include "jpl_gpu.h"
int main(int argc, char **argv) {
  if (argc != 3) return fprintf(stderr, "usage: %s kernel.spv count\n", argv[0]), 2;
  unsigned long count=strtoul(argv[2],0,10); int64_t *out=malloc(count*sizeof(*out));
  int ok=out && jpl_gpu_launch_i64_file(argv[1],(uint32_t)count,out);
  if (ok) for (unsigned long i=0;i<count;i++) printf("%lld\n",(long long)out[i]);
  free(out); jpl_gpu_shutdown(); return !ok;
}
