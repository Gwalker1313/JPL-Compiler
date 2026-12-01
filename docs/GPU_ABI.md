# JPL Vulkan compute ABI

This document defines the boundary between LLVM-generated host code and
SPIR-V kernels. A kernel is eligible only when its device representation is
specified here and its result can be consumed by the ordinary JPL runtime
without reinterpretation.

## Scalar arrays

`int` is a signed 64-bit two's-complement value with an 8-byte stride.
`float` is IEEE-754 binary64 with an 8-byte stride. Float kernels require
`shaderFloat64`; otherwise dispatch returns null and LLVM executes the CPU
fallback. Array descriptors remain host-only `{ i64 dimensions..., ptr data }`.
The descriptor is never copied into a shader: the backing data is passed as a
storage buffer and dimensions as uint32 push constants.

## RGBA images

`rgba` is four binary64 components in declaration order: `r`, `g`, `b`, `a`.
It has byte offsets 0, 8, 16, 24, alignment 8, and stride 32. This is exactly
the C runtime `rgba` layout and the LLVM `%struct.rgba` layout. An image is a
rank-2 array of that element representation; width and height are ordinary
array dimensions in the push-constant block.

## General structs and nested arrays

They are deliberately not host-layout-compatible yet. A future device layout
must use explicit offsets, a 32-bit integer representation for `bool`, and
explicit `{ dimensions, buffer-handle }` lowering for nested arrays. Such a
kernel must pack/unpack at the host boundary; it may not reinterpret an LLVM
struct or a JPL allocation directly.

## Errors and ownership

Every dispatched kernel has a uint32 error storage buffer. Checked integer
division/modulo atomically set it on a zero divisor. The dispatcher then
returns null, making LLVM execute the existing checked CPU fallback. GPU
buffers are reference-counted by the dispatcher and released when their JPL
owner is released; CPU and GPU release functions ignore foreign pointers.

## Fusion

Kernels may be fused only when every intermediate is a scalar array or an ABI
defined aggregate, has one consumer, has no observable `show`, `time`, image
write, assertion, or possible error boundary, and has compatible dimensions.
The fused module retains the source-level checks at the outer dispatch
boundary.
