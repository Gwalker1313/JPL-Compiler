/* Cross-platform Vulkan device selection for JPL compute dispatch. */
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#include <vulkan/vulkan.h>
#include "jpl_gpu.h"

static VkInstance instance;
static VkDevice device;
static VkPhysicalDevice physical_device;
static uint32_t queue_family;
static VkQueue queue;
static int has_int64, has_float64;
static VkCommandPool command_pool;

/* Pipelines are expensive to create on Vulkan-on-Metal. Keep one compiled
 * pipeline per SPIR-V file for the lifetime of the JPL process. */
typedef struct {
  char *path;
  VkDescriptorSetLayout descriptor_layout;
  VkPipelineLayout pipeline_layout;
  VkPipeline pipeline;
  int input_count;
} cached_kernel;

static cached_kernel *kernel_cache;
static size_t kernel_cache_count;

/* A JPL array has process lifetime today, so a successfully dispatched array
 * can keep its mapped, host-visible Vulkan allocation for the same lifetime.
 * This makes its data directly usable by ordinary CPU JPL operations without
 * a second 128 MB copy. */
typedef struct {
  VkBuffer buffer;
  VkDeviceMemory memory;
  void *mapped;
  size_t references;
} resident_array;

static resident_array *resident_arrays;
static size_t resident_array_count;

static int okay(VkResult result) { return result == VK_SUCCESS; }

jpl_gpu_status jpl_gpu_init(void) {
  if (device) return JPL_GPU_READY;
  VkPhysicalDevice *devices = 0;
  const char *extensions[1];
  uint32_t extension_count = 0;
#ifdef __APPLE__
  extensions[extension_count++] = VK_KHR_PORTABILITY_ENUMERATION_EXTENSION_NAME;
#endif
  VkApplicationInfo app = { .sType = VK_STRUCTURE_TYPE_APPLICATION_INFO,
    .pApplicationName = "JPL", .apiVersion = VK_API_VERSION_1_1 };
  VkInstanceCreateInfo create = { .sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO,
    .pApplicationInfo = &app, .enabledExtensionCount = extension_count,
    .ppEnabledExtensionNames = extensions };
#ifdef __APPLE__
  create.flags = VK_INSTANCE_CREATE_ENUMERATE_PORTABILITY_BIT_KHR;
#endif
  if (!okay(vkCreateInstance(&create, 0, &instance))) return JPL_GPU_UNAVAILABLE;
  uint32_t count = 0;
  if (!okay(vkEnumeratePhysicalDevices(instance, &count, 0)) || !count) goto unavailable;
  devices = malloc(sizeof(*devices) * count);
  if (!devices || !okay(vkEnumeratePhysicalDevices(instance, &count, devices))) goto unavailable;
  int selected_score = 0;
  for (uint32_t d = 0; d < count; d++) {
    VkPhysicalDeviceProperties properties;
    vkGetPhysicalDeviceProperties(devices[d], &properties);
    int score = properties.deviceType == VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU ? 3 :
                properties.deviceType == VK_PHYSICAL_DEVICE_TYPE_INTEGRATED_GPU ? 2 :
                properties.deviceType == VK_PHYSICAL_DEVICE_TYPE_VIRTUAL_GPU ? 1 : 0;
    if (score <= selected_score) continue;
    uint32_t families = 0; vkGetPhysicalDeviceQueueFamilyProperties(devices[d], &families, 0);
    VkQueueFamilyProperties props[families]; vkGetPhysicalDeviceQueueFamilyProperties(devices[d], &families, props);
    for (uint32_t f = 0; f < families; f++) if (props[f].queueFlags & VK_QUEUE_COMPUTE_BIT) {
      physical_device = devices[d]; queue_family = f; selected_score = score; break;
    }
  }
  if (!physical_device) goto unavailable;
  free(devices); devices = 0;
  VkPhysicalDeviceFeatures supported;
  vkGetPhysicalDeviceFeatures(physical_device, &supported);
  has_int64 = supported.shaderInt64;
  has_float64 = supported.shaderFloat64;
  if (getenv("JPLGPUDEBUG")) {
    VkPhysicalDeviceProperties properties;
    vkGetPhysicalDeviceProperties(physical_device, &properties);
    fprintf(stderr, "[gpu] selected Vulkan device: %s (int64=%d, float64=%d)\n",
            properties.deviceName, has_int64, has_float64);
  }
  if (!has_int64) goto unsupported;
  float priority = 1.0f;
  VkDeviceQueueCreateInfo queue_info = { .sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
    .queueFamilyIndex = queue_family, .queueCount = 1, .pQueuePriorities = &priority };
  VkPhysicalDeviceFeatures requested = { .shaderInt64 = VK_TRUE,
    .shaderFloat64 = has_float64 ? VK_TRUE : VK_FALSE };
  VkDeviceCreateInfo device_info = { .sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
    .queueCreateInfoCount = 1, .pQueueCreateInfos = &queue_info, .pEnabledFeatures = &requested };
  if (!okay(vkCreateDevice(physical_device, &device_info, 0, &device))) goto unavailable;
  vkGetDeviceQueue(device, queue_family, 0, &queue);
  return JPL_GPU_READY;
unsupported:
  free(devices);
  vkDestroyInstance(instance, 0); instance = 0; return JPL_GPU_UNSUPPORTED_FEATURES;
unavailable:
  free(devices);
  if (instance) vkDestroyInstance(instance, 0); instance = 0; return JPL_GPU_UNAVAILABLE;
}

int jpl_gpu_supports(uint32_t kernel_id, int requires_float64) {
  (void)kernel_id;
  return jpl_gpu_init() == JPL_GPU_READY && has_int64 && (!requires_float64 || has_float64);
}
int jpl_gpu_has_int64(void) { return has_int64; }
int jpl_gpu_has_float64(void) { return has_float64; }
void jpl_gpu_shutdown(void) {
  if (device) {
    for (size_t i = 0; i < resident_array_count; i++) {
      vkUnmapMemory(device, resident_arrays[i].memory);
      vkDestroyBuffer(device, resident_arrays[i].buffer, 0);
      vkFreeMemory(device, resident_arrays[i].memory, 0);
    }
    for (size_t i = 0; i < kernel_cache_count; i++) {
      vkDestroyPipeline(device, kernel_cache[i].pipeline, 0);
      vkDestroyPipelineLayout(device, kernel_cache[i].pipeline_layout, 0);
      vkDestroyDescriptorSetLayout(device, kernel_cache[i].descriptor_layout, 0);
      free(kernel_cache[i].path);
    }
    if (command_pool) vkDestroyCommandPool(device, command_pool, 0);
    vkDestroyDevice(device, 0);
  }
  free(kernel_cache); kernel_cache = 0; kernel_cache_count = 0;
  free(resident_arrays); resident_arrays = 0; resident_array_count = 0;
  command_pool = 0; device = 0;
  if (instance) vkDestroyInstance(instance, 0);
  instance = 0; physical_device = 0; has_int64 = has_float64 = 0;
}

static uint32_t memory_type(uint32_t bits, VkMemoryPropertyFlags flags) {
  VkPhysicalDeviceMemoryProperties memory; vkGetPhysicalDeviceMemoryProperties(physical_device, &memory);
  for (uint32_t i=0; i<memory.memoryTypeCount; i++) if ((bits & (1u<<i)) && (memory.memoryTypes[i].propertyFlags & flags) == flags) return i;
  return UINT32_MAX;
}

static void destroy_cached_kernel(cached_kernel *kernel) {
  if (kernel->pipeline) vkDestroyPipeline(device, kernel->pipeline, 0);
  if (kernel->pipeline_layout) vkDestroyPipelineLayout(device, kernel->pipeline_layout, 0);
  if (kernel->descriptor_layout) vkDestroyDescriptorSetLayout(device, kernel->descriptor_layout, 0);
  free(kernel->path);
}

static int retain_resident_array(VkBuffer buffer, VkDeviceMemory memory, void *mapped) {
  resident_array *grown = realloc(resident_arrays,
                                  (resident_array_count + 1) * sizeof(*grown));
  if (!grown) return 0;
  resident_arrays = grown;
  resident_arrays[resident_array_count++] = (resident_array) {
    .buffer = buffer, .memory = memory, .mapped = mapped, .references = 1,
  };
  return 1;
}

void jpl_gpu_retain(const void *mapped) {
  for (size_t i = 0; i < resident_array_count; i++)
    if (resident_arrays[i].mapped == mapped) { resident_arrays[i].references++; return; }
}

void jpl_gpu_release(const void *mapped) {
  for (size_t i = 0; i < resident_array_count; i++) {
    if (resident_arrays[i].mapped != mapped) continue;
    if (--resident_arrays[i].references) return;
    vkUnmapMemory(device, resident_arrays[i].memory);
    vkDestroyBuffer(device, resident_arrays[i].buffer, 0);
    vkFreeMemory(device, resident_arrays[i].memory, 0);
    resident_arrays[i] = resident_arrays[--resident_array_count];
    return;
  }
}

static VkBuffer resident_buffer_for(const void *mapped) {
  for (size_t i = 0; i < resident_array_count; i++) {
    if (resident_arrays[i].mapped == mapped) return resident_arrays[i].buffer;
  }
  return 0;
}

static cached_kernel *get_cached_kernel(const char *path, int input_count, int *cache_hit) {
  for (size_t i = 0; i < kernel_cache_count; i++) {
    if (kernel_cache[i].input_count == input_count && strcmp(kernel_cache[i].path, path) == 0) {
      *cache_hit = 1;
      return &kernel_cache[i];
    }
  }
  FILE *file = fopen(path, "rb");
  if (!file) return 0;
  fseek(file, 0, SEEK_END); long size = ftell(file); rewind(file);
  uint32_t *code = size > 0 ? malloc((size_t) size) : 0;
  if (!code || fread(code, 1, (size_t) size, file) != (size_t) size) {
    free(code); fclose(file); return 0;
  }
  fclose(file);

  cached_kernel candidate = {0};
  size_t path_length = strlen(path) + 1;
  candidate.path = malloc(path_length);
  if (!candidate.path) { free(code); return 0; }
  memcpy(candidate.path, path, path_length);
  VkShaderModuleCreateInfo shader_info = {
    .sType = VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,
    .codeSize = (size_t) size, .pCode = code,
  };
  VkShaderModule shader;
  if (!okay(vkCreateShaderModule(device, &shader_info, 0, &shader))) {
    free(code); destroy_cached_kernel(&candidate); return 0;
  }
  free(code);
  if (input_count < 0 || input_count > 16) goto fail;
  VkDescriptorSetLayoutBinding bindings[18] = {0};
  for (int i = 0; i <= input_count + 1; i++) bindings[i] =
    (VkDescriptorSetLayoutBinding) {.binding = (uint32_t)i,
      .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = 1,
      .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT};
  VkDescriptorSetLayoutCreateInfo layout_info = {
    .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
    .bindingCount = (uint32_t) input_count + 2, .pBindings = bindings,
  };
  VkPushConstantRange range = {
    .stageFlags = VK_SHADER_STAGE_COMPUTE_BIT, .size = 5 * sizeof(uint32_t),
  };
  if (!okay(vkCreateDescriptorSetLayout(device, &layout_info, 0, &candidate.descriptor_layout))) goto fail;
  VkPipelineLayoutCreateInfo pipeline_layout_info = {
    .sType = VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
    .setLayoutCount = 1, .pSetLayouts = &candidate.descriptor_layout,
    .pushConstantRangeCount = 1, .pPushConstantRanges = &range,
  };
  if (!okay(vkCreatePipelineLayout(device, &pipeline_layout_info, 0, &candidate.pipeline_layout))) goto fail;
  VkPipelineShaderStageCreateInfo stage = {
    .sType = VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
    .stage = VK_SHADER_STAGE_COMPUTE_BIT, .module = shader, .pName = "main",
  };
  VkComputePipelineCreateInfo pipeline_info = {
    .sType = VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
    .stage = stage, .layout = candidate.pipeline_layout,
  };
  if (!okay(vkCreateComputePipelines(device, 0, 1, &pipeline_info, 0, &candidate.pipeline))) goto fail;
  vkDestroyShaderModule(device, shader, 0);
  cached_kernel *grown = realloc(kernel_cache, (kernel_cache_count + 1) * sizeof(*grown));
  if (!grown) { destroy_cached_kernel(&candidate); return 0; }
  kernel_cache = grown;
  candidate.input_count = input_count;
  kernel_cache[kernel_cache_count] = candidate;
  *cache_hit = 0;
  return &kernel_cache[kernel_cache_count++];
fail:
  vkDestroyShaderModule(device, shader, 0);
  destroy_cached_kernel(&candidate);
  return 0;
}

/* Retained temporarily as a reference implementation for debugging cache
 * regressions. The public entry point below uses cached pipelines. */
static int launch_i64_uncached(const char *path, uint32_t count, int64_t *out) {
  if (!out || !count || !jpl_gpu_supports(0, 0)) return 0;
  if (getenv("JPLGPUDEBUG")) fprintf(stderr, "[gpu] dispatching %u int64 elements: %s\n", count, path);
  FILE *file=fopen(path,"rb"); if (!file) return 0; fseek(file,0,SEEK_END); long size=ftell(file); rewind(file);
  uint32_t *code=malloc(size); if (!code || fread(code,1,size,file)!=(size_t)size) { free(code); fclose(file); return 0; } fclose(file);
  VkShaderModuleCreateInfo sm={.sType=VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,.codeSize=(size_t)size,.pCode=code}; VkShaderModule shader;
  if (!okay(vkCreateShaderModule(device,&sm,0,&shader))) { free(code); return 0; } free(code);
  VkBufferCreateInfo bi={.sType=VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,.size=(VkDeviceSize)count*8,.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,.sharingMode=VK_SHARING_MODE_EXCLUSIVE}; VkBuffer buffer;
  VkMemoryRequirements req; VkDeviceMemory memory; if (!okay(vkCreateBuffer(device,&bi,0,&buffer))) goto fail_shader; vkGetBufferMemoryRequirements(device,buffer,&req);
  uint32_t mt=memory_type(req.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT); if (mt==UINT32_MAX) goto fail_buffer;
  VkMemoryAllocateInfo ai={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,.allocationSize=req.size,.memoryTypeIndex=mt}; if (!okay(vkAllocateMemory(device,&ai,0,&memory))) goto fail_buffer; vkBindBufferMemory(device,buffer,memory,0);
  VkDescriptorSetLayoutBinding binding={.binding=0,.descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,.descriptorCount=1,.stageFlags=VK_SHADER_STAGE_COMPUTE_BIT}; VkDescriptorSetLayoutCreateInfo li={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,.bindingCount=1,.pBindings=&binding}; VkDescriptorSetLayout layout; if(!okay(vkCreateDescriptorSetLayout(device,&li,0,&layout))) goto fail_memory;
  VkPushConstantRange range={.stageFlags=VK_SHADER_STAGE_COMPUTE_BIT,.size=4}; VkPipelineLayoutCreateInfo pli={.sType=VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,.setLayoutCount=1,.pSetLayouts=&layout,.pushConstantRangeCount=1,.pPushConstantRanges=&range}; VkPipelineLayout pipeline_layout; if(!okay(vkCreatePipelineLayout(device,&pli,0,&pipeline_layout))) goto fail_layout;
  VkPipelineShaderStageCreateInfo stage={.sType=VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,.stage=VK_SHADER_STAGE_COMPUTE_BIT,.module=shader,.pName="main"}; VkComputePipelineCreateInfo pi={.sType=VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,.stage=stage,.layout=pipeline_layout}; VkPipeline pipeline; if(!okay(vkCreateComputePipelines(device,0,1,&pi,0,&pipeline))) goto fail_pipeline_layout;
  VkDescriptorPoolSize ps={.type=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,.descriptorCount=1}; VkDescriptorPoolCreateInfo pdi={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,.maxSets=1,.poolSizeCount=1,.pPoolSizes=&ps}; VkDescriptorPool pool; if(!okay(vkCreateDescriptorPool(device,&pdi,0,&pool))) goto fail_pipeline;
  VkDescriptorSetAllocateInfo dai={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,.descriptorPool=pool,.descriptorSetCount=1,.pSetLayouts=&layout}; VkDescriptorSet set; vkAllocateDescriptorSets(device,&dai,&set); VkDescriptorBufferInfo db={.buffer=buffer,.range=VK_WHOLE_SIZE}; VkWriteDescriptorSet write={.sType=VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,.dstSet=set,.dstBinding=0,.descriptorCount=1,.descriptorType=VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,.pBufferInfo=&db}; vkUpdateDescriptorSets(device,1,&write,0,0);
  VkCommandPoolCreateInfo cpi={.sType=VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,.queueFamilyIndex=queue_family}; VkCommandPool cp; vkCreateCommandPool(device,&cpi,0,&cp); VkCommandBufferAllocateInfo cai={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,.commandPool=cp,.level=VK_COMMAND_BUFFER_LEVEL_PRIMARY,.commandBufferCount=1}; VkCommandBuffer cb; vkAllocateCommandBuffers(device,&cai,&cb); VkCommandBufferBeginInfo begin={.sType=VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO}; vkBeginCommandBuffer(cb,&begin); vkCmdBindPipeline(cb,VK_PIPELINE_BIND_POINT_COMPUTE,pipeline); vkCmdBindDescriptorSets(cb,VK_PIPELINE_BIND_POINT_COMPUTE,pipeline_layout,0,1,&set,0,0); vkCmdPushConstants(cb,pipeline_layout,VK_SHADER_STAGE_COMPUTE_BIT,0,4,&count); vkCmdDispatch(cb,(count+63)/64,1,1); vkEndCommandBuffer(cb); VkSubmitInfo submit={.sType=VK_STRUCTURE_TYPE_SUBMIT_INFO,.commandBufferCount=1,.pCommandBuffers=&cb}; vkQueueSubmit(queue,1,&submit,0); vkQueueWaitIdle(queue); void *mapped; vkMapMemory(device,memory,0,VK_WHOLE_SIZE,0,&mapped); memcpy(out,mapped,(size_t)count*8); vkUnmapMemory(device,memory); vkDestroyCommandPool(device,cp,0); vkDestroyDescriptorPool(device,pool,0); vkDestroyPipeline(device,pipeline,0); vkDestroyPipelineLayout(device,pipeline_layout,0); vkDestroyDescriptorSetLayout(device,layout,0); vkFreeMemory(device,memory,0); vkDestroyBuffer(device,buffer,0); vkDestroyShaderModule(device,shader,0); return 1;
fail_pipeline: vkDestroyPipeline(device,pipeline,0); fail_pipeline_layout: vkDestroyPipelineLayout(device,pipeline_layout,0); fail_layout: vkDestroyDescriptorSetLayout(device,layout,0); fail_memory: vkFreeMemory(device,memory,0); fail_buffer: vkDestroyBuffer(device,buffer,0); fail_shader: vkDestroyShaderModule(device,shader,0); return 0;
}

static void *dispatch_file(const char *path, uint32_t count,
                           const void *const *inputs, const uint64_t *input_counts,
                           uint32_t input_count, const uint64_t *dimensions,
                           uint32_t rank, int requires_float64, size_t element_size) {
  if (!count) return 0;
  if (!jpl_gpu_supports(0, requires_float64)) {
    if (getenv("JPLGPUDEBUG"))
      fprintf(stderr, "[gpu] CPU fallback: Vulkan device unavailable or missing %s support\n",
              requires_float64 ? "Float64" : "Int64");
    return 0;
  }
  if (input_count > 16 || rank > 4) return 0;
  uint32_t push_constants[5] = {count, 1, 1, 1, 1};
  for (uint32_t i = 0; i < rank; i++) {
    if (!dimensions || !dimensions[i] || dimensions[i] > UINT32_MAX) return 0;
    push_constants[i + 1] = (uint32_t) dimensions[i];
  }
  VkBuffer input_buffers[16] = {0};
  for (uint32_t i = 0; i < input_count; i++) {
    if (!inputs || !input_counts || input_counts[i] < count ||
        !(input_buffers[i] = resident_buffer_for(inputs[i]))) {
      if (getenv("JPLGPUDEBUG"))
        fprintf(stderr, "[gpu] CPU fallback: input %u is not a compatible GPU-resident buffer\n", i);
      return 0;
    }
  }
  int cache_hit = 0;
  cached_kernel *kernel = get_cached_kernel(path, (int)input_count, &cache_hit);
  if (!kernel) {
    if (getenv("JPLGPUDEBUG"))
      fprintf(stderr, "[gpu] CPU fallback: could not create pipeline for %s\n", path);
    return 0;
  }
  if (getenv("JPLGPUDEBUG")) {
    fprintf(stderr, "[gpu] dispatching %u int64 elements: %s (%s pipeline, %sGPU-backed output)\n",
            count, path, cache_hit ? "cached" : "new", input_count ? "GPU input, " : "");
  }

  VkBuffer buffer = 0;
  VkDeviceMemory memory = 0;
  VkBuffer error_buffer = 0;
  VkDeviceMemory error_memory = 0;
  VkDescriptorPool pool = 0;
  VkCommandBuffer command = 0;
  VkBufferCreateInfo buffer_info = {
    .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,
    .size = (VkDeviceSize) count * element_size,
    .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
    .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
  };
  if (!okay(vkCreateBuffer(device, &buffer_info, 0, &buffer))) goto fail;
  VkMemoryRequirements requirements;
  vkGetBufferMemoryRequirements(device, buffer, &requirements);
  uint32_t type = memory_type(requirements.memoryTypeBits,
                              VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                              VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
  if (type == UINT32_MAX) goto fail;
  VkMemoryAllocateInfo allocation = {
    .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
    .allocationSize = requirements.size, .memoryTypeIndex = type,
  };
  if (!okay(vkAllocateMemory(device, &allocation, 0, &memory)) ||
      !okay(vkBindBufferMemory(device, buffer, memory, 0))) goto fail;
  VkBufferCreateInfo error_info = {
    .sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = sizeof(uint32_t),
    .usage = VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
    .sharingMode = VK_SHARING_MODE_EXCLUSIVE,
  };
  if (!okay(vkCreateBuffer(device, &error_info, 0, &error_buffer))) goto fail;
  VkMemoryRequirements error_requirements;
  vkGetBufferMemoryRequirements(device, error_buffer, &error_requirements);
  uint32_t error_type = memory_type(error_requirements.memoryTypeBits,
                                    VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT |
                                    VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
  if (error_type == UINT32_MAX) goto fail;
  VkMemoryAllocateInfo error_allocation = {
    .sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
    .allocationSize = error_requirements.size, .memoryTypeIndex = error_type,
  };
  if (!okay(vkAllocateMemory(device, &error_allocation, 0, &error_memory)) ||
      !okay(vkBindBufferMemory(device, error_buffer, error_memory, 0))) goto fail;
  void *error_mapped = 0;
  if (!okay(vkMapMemory(device, error_memory, 0, sizeof(uint32_t), 0, &error_mapped))) goto fail;
  *(uint32_t *)error_mapped = 0;
  vkUnmapMemory(device, error_memory);

  VkDescriptorPoolSize pool_size = {
    .type = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER, .descriptorCount = input_count + 2,
  };
  VkDescriptorPoolCreateInfo pool_info = {
    .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
    .maxSets = 1, .poolSizeCount = 1, .pPoolSizes = &pool_size,
  };
  if (!okay(vkCreateDescriptorPool(device, &pool_info, 0, &pool))) goto fail;
  VkDescriptorSetAllocateInfo set_info = {
    .sType = VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
    .descriptorPool = pool, .descriptorSetCount = 1,
    .pSetLayouts = &kernel->descriptor_layout,
  };
  VkDescriptorSet set;
  if (!okay(vkAllocateDescriptorSets(device, &set_info, &set))) goto fail;
  VkDescriptorBufferInfo buffer_descriptors[18] = {0};
  VkWriteDescriptorSet writes[18] = {0};
  buffer_descriptors[0] = (VkDescriptorBufferInfo) {.buffer = buffer, .range = VK_WHOLE_SIZE};
  for (uint32_t i = 0; i < input_count; i++)
    buffer_descriptors[i + 1] = (VkDescriptorBufferInfo) {.buffer = input_buffers[i], .range = VK_WHOLE_SIZE};
  buffer_descriptors[input_count + 1] = (VkDescriptorBufferInfo) {.buffer = error_buffer, .range = sizeof(uint32_t)};
  for (uint32_t i = 0; i <= input_count + 1; i++) writes[i] =
    (VkWriteDescriptorSet) {.sType = VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
      .dstSet = set, .dstBinding = i, .descriptorCount = 1,
      .descriptorType = VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,
      .pBufferInfo = &buffer_descriptors[i]};
  vkUpdateDescriptorSets(device, input_count + 2, writes, 0, 0);

  if (!command_pool) {
    VkCommandPoolCreateInfo command_pool_info = {
      .sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,
      .queueFamilyIndex = queue_family,
      .flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT,
    };
    if (!okay(vkCreateCommandPool(device, &command_pool_info, 0, &command_pool))) goto fail;
  }
  VkCommandBufferAllocateInfo command_info = {
    .sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
    .commandPool = command_pool, .level = VK_COMMAND_BUFFER_LEVEL_PRIMARY,
    .commandBufferCount = 1,
  };
  if (!okay(vkAllocateCommandBuffers(device, &command_info, &command))) goto fail;
  VkCommandBufferBeginInfo begin = {.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
  if (!okay(vkBeginCommandBuffer(command, &begin))) goto fail;
  vkCmdBindPipeline(command, VK_PIPELINE_BIND_POINT_COMPUTE, kernel->pipeline);
  vkCmdBindDescriptorSets(command, VK_PIPELINE_BIND_POINT_COMPUTE,
                          kernel->pipeline_layout, 0, 1, &set, 0, 0);
  vkCmdPushConstants(command, kernel->pipeline_layout, VK_SHADER_STAGE_COMPUTE_BIT,
                     0, sizeof(push_constants), push_constants);
  vkCmdDispatch(command, (count + 63) / 64, 1, 1);
  if (!okay(vkEndCommandBuffer(command))) goto fail;
  VkSubmitInfo submit = {
    .sType = VK_STRUCTURE_TYPE_SUBMIT_INFO,
    .commandBufferCount = 1, .pCommandBuffers = &command,
  };
  if (!okay(vkQueueSubmit(queue, 1, &submit, 0)) ||
      !okay(vkQueueWaitIdle(queue))) goto fail;
  if (!okay(vkMapMemory(device, error_memory, 0, sizeof(uint32_t), 0, &error_mapped))) goto fail;
  int shader_failed = *(const uint32_t *)error_mapped != 0;
  vkUnmapMemory(device, error_memory);
  vkFreeMemory(device, error_memory, 0); error_memory = 0;
  vkDestroyBuffer(device, error_buffer, 0); error_buffer = 0;
  if (shader_failed) goto fail;
  void *mapped = 0;
  if (!okay(vkMapMemory(device, memory, 0, VK_WHOLE_SIZE, 0, &mapped))) goto fail;
  vkFreeCommandBuffers(device, command_pool, 1, &command);
  vkDestroyDescriptorPool(device, pool, 0);
  if (!retain_resident_array(buffer, memory, mapped)) {
    vkUnmapMemory(device, memory);
    vkDestroyBuffer(device, buffer, 0);
    vkFreeMemory(device, memory, 0);
    return 0;
  }
  return mapped;
fail:
  if (command) vkFreeCommandBuffers(device, command_pool, 1, &command);
  if (pool) vkDestroyDescriptorPool(device, pool, 0);
  if (error_memory) vkFreeMemory(device, error_memory, 0);
  if (error_buffer) vkDestroyBuffer(device, error_buffer, 0);
  if (memory) vkFreeMemory(device, memory, 0);
  if (buffer) vkDestroyBuffer(device, buffer, 0);
  return 0;
}

int64_t *jpl_gpu_dispatch_i64_file(const char *path, uint32_t count) {
  return dispatch_file(path, count, 0, 0, 0, 0, 0, 0, 8);
}

int64_t *jpl_gpu_dispatch_i64_unary_file(const char *path, uint32_t count,
                                         const int64_t *input, uint64_t input_count) {
  const void *inputs[] = {input}; uint64_t counts[] = {input_count};
  return dispatch_file(path, count, inputs, counts, 1, 0, 0, 0, 8);
}

double *jpl_gpu_dispatch_f64_file(const char *path, uint32_t count) {
  return dispatch_file(path, count, 0, 0, 0, 0, 0, 1, 8);
}

double *jpl_gpu_dispatch_f64_unary_file(const char *path, uint32_t count,
                                        const double *input, uint64_t input_count) {
  const void *inputs[] = {input}; uint64_t counts[] = {input_count};
  return dispatch_file(path, count, inputs, counts, 1, 0, 0, 1, 8);
}

int64_t *jpl_gpu_dispatch_i64_multi_file(const char *path, uint32_t count,
                                         const void *const *inputs,
                                         const uint64_t *input_counts,
                                         uint32_t input_count) {
  return dispatch_file(path, count, inputs, input_counts, input_count, 0, 0, 0, 8);
}

double *jpl_gpu_dispatch_f64_multi_file(const char *path, uint32_t count,
                                        const void *const *inputs,
                                        const uint64_t *input_counts,
                                        uint32_t input_count) {
  return dispatch_file(path, count, inputs, input_counts, input_count, 0, 0, 1, 8);
}

int64_t *jpl_gpu_dispatch_i64_multi_dims_file(const char *path, uint32_t count,
                                              const void *const *inputs, const uint64_t *input_counts,
                                              uint32_t input_count, const uint64_t *dimensions, uint32_t rank) {
  return dispatch_file(path, count, inputs, input_counts, input_count, dimensions, rank, 0, 8);
}

double *jpl_gpu_dispatch_f64_multi_dims_file(const char *path, uint32_t count,
                                             const void *const *inputs, const uint64_t *input_counts,
                                             uint32_t input_count, const uint64_t *dimensions, uint32_t rank) {
  return dispatch_file(path, count, inputs, input_counts, input_count, dimensions, rank, 1, 8);
}

void *jpl_gpu_dispatch_rgba_multi_dims_file(const char *path, uint32_t count,
                                            const void *const *inputs, const uint64_t *input_counts,
                                            uint32_t input_count, const uint64_t *dimensions, uint32_t rank) {
  return dispatch_file(path, count, inputs, input_counts, input_count, dimensions, rank, 1, 32);
}

int jpl_gpu_launch_i64_file(const char *path, uint32_t count, int64_t *out) {
  if (!out) return 0;
  if (getenv("JPLGPUUNCACHED")) return launch_i64_uncached(path, count, out);
  int64_t *mapped = jpl_gpu_dispatch_i64_file(path, count);
  if (!mapped) return 0;
  memcpy(out, mapped, (size_t) count * sizeof(*out));
  return 1;
}
