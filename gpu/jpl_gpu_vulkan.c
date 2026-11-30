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
  for (uint32_t d = 0; d < count && !physical_device; d++) {
    uint32_t families = 0; vkGetPhysicalDeviceQueueFamilyProperties(devices[d], &families, 0);
    VkQueueFamilyProperties props[families]; vkGetPhysicalDeviceQueueFamilyProperties(devices[d], &families, props);
    for (uint32_t f = 0; f < families; f++) if (props[f].queueFlags & VK_QUEUE_COMPUTE_BIT) {
      physical_device = devices[d]; queue_family = f; break;
    }
  }
  if (!physical_device) goto unavailable;
  free(devices); devices = 0;
  VkPhysicalDeviceFeatures supported;
  vkGetPhysicalDeviceFeatures(physical_device, &supported);
  has_int64 = supported.shaderInt64;
  has_float64 = supported.shaderFloat64;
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
void jpl_gpu_shutdown(void) { if (device) vkDestroyDevice(device, 0); if (instance) vkDestroyInstance(instance, 0); device=0; instance=0; physical_device=0; has_int64=has_float64=0; }

static uint32_t memory_type(uint32_t bits, VkMemoryPropertyFlags flags) {
  VkPhysicalDeviceMemoryProperties memory; vkGetPhysicalDeviceMemoryProperties(physical_device, &memory);
  for (uint32_t i=0; i<memory.memoryTypeCount; i++) if ((bits & (1u<<i)) && (memory.memoryTypes[i].propertyFlags & flags) == flags) return i;
  return UINT32_MAX;
}

int jpl_gpu_launch_i64_file(const char *path, uint32_t count, int64_t *out) {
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
