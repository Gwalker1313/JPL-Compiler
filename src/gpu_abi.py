"""Explicit JPL host-to-Vulkan data representations.

This is intentionally separate from LLVM's ABI.  A type is GPU-eligible only
when its fields have a representation here; callers must pack/unpack rather
than cast arbitrary native aggregates to storage buffers.
"""
from dataclasses import dataclass

from ast_nodes import ArrayType, BoolType, FloatType, IntType, StructType


@dataclass(frozen=True)
class GPUField:
    name: str
    offset: int
    size: int
    kind: str


@dataclass(frozen=True)
class GPULayout:
    name: str
    stride: int
    alignment: int
    fields: tuple[GPUField, ...] = ()


INT64 = GPULayout("int64", 8, 8)
FLOAT64 = GPULayout("float64", 8, 8)
# Vulkan does not permit a storage-buffer bool. Generic structs use a u32
# device boolean and must therefore be explicitly packed/unpacked.
BOOL32 = GPULayout("bool32", 4, 4)
RGBA64 = GPULayout("rgba64", 32, 8, (
    GPUField("r", 0, 8, "float64"), GPUField("g", 8, 8, "float64"),
    GPUField("b", 16, 8, "float64"), GPUField("a", 24, 8, "float64"),
))


def scalar_layout(type_node):
    if isinstance(type_node, IntType): return INT64
    if isinstance(type_node, FloatType): return FLOAT64
    if isinstance(type_node, BoolType): return BOOL32
    if isinstance(type_node, StructType) and type_node.name == "rgba": return RGBA64
    return None


def layout_for(type_node, structs):
    """Return a packable storage-buffer layout, or None for pointer-bearing values."""
    scalar = scalar_layout(type_node)
    if scalar: return scalar
    if not isinstance(type_node, StructType): return None
    fields = structs.get(type_node.name)
    if fields is None: return None
    offset = 0; alignment = 1; entries = []
    for name, field_type in fields:
        # Nested arrays carry host pointers; they need a buffer-table ABI and
        # are intentionally excluded from this first representation.
        if isinstance(field_type, ArrayType): return None
        field = scalar_layout(field_type)
        if field is None: return None
        offset = (offset + field.alignment - 1) // field.alignment * field.alignment
        entries.append(GPUField(name, offset, field.stride, field.name))
        offset += field.stride; alignment = max(alignment, field.alignment)
    stride = (offset + alignment - 1) // alignment * alignment
    return GPULayout(f"struct.{type_node.name}", stride, alignment, tuple(entries))
