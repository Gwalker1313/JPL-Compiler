"""Vulkan Shader-SPIR-V emission for the deliberately small JPL GPU subset.

This is intentionally a SPIR-V emitter, rather than LLVM IR passed to LLVM's
SPIR-V target.  LLVM's commonly available SPIR-V path emits the OpenCL
``Kernel`` environment; Vulkan requires the logically-addressed ``Shader``
environment used here.  The generated modules are binary SPIR-V 1.0 compute
shaders and do not depend on a compiler installed on the build machine.
"""

from dataclasses import dataclass
import json
from pathlib import Path
import struct

from ast_nodes import (ArrayIndexExpr, ArrayLoopExpr, ArrayType, BinopExpr, BoolType, CallExpr, Expr,
                       FloatExpr, FloatType, IfExpr, IntExpr, IntType,
                       LoopBinding, SumLoopExpr, UnopExpr, VarExpr)


SPIRV_MAGIC = 0x07230203
SPIRV_VERSION_1_0 = 0x00010000
LOCAL_SIZE_X = 64


def _type_name(type_node):
    if isinstance(type_node, IntType):
        return "int"
    if isinstance(type_node, FloatType):
        return "float"
    if isinstance(type_node, BoolType):
        return "bool"
    return type(type_node).__name__


def _walk_expr(expr):
    """Yields every expression beneath *expr*, including *expr*."""
    yield expr
    if isinstance(expr, (UnopExpr,)):
        yield from _walk_expr(expr.operand)
    elif isinstance(expr, BinopExpr):
        yield from _walk_expr(expr.left)
        yield from _walk_expr(expr.right)
    elif isinstance(expr, IfExpr):
        yield from _walk_expr(expr.condition)
        yield from _walk_expr(expr.then_branch)
        yield from _walk_expr(expr.else_branch)
    elif isinstance(expr, (ArrayLoopExpr, SumLoopExpr)):
        for binding in expr.bindings:
            yield from _walk_expr(binding.bound)
        yield from _walk_expr(expr.body)
    elif isinstance(expr, CallExpr):
        for argument in expr.args:
            yield from _walk_expr(argument)
    elif isinstance(expr, ArrayIndexExpr):
        yield from _walk_expr(expr.array_expr)
        for index in expr.indices:
            yield from _walk_expr(index)


def _bound_descriptor(binding):
    """A JSON-safe description evaluated by the eventual CPU host backend."""
    if isinstance(binding.bound, IntExpr):
        return {"name": binding.name, "constant": binding.bound.value}
    if isinstance(binding.bound, VarExpr):
        return {"name": binding.name, "variable": binding.bound.name}
    return {"name": binding.name, "expression": type(binding.bound).__name__}


@dataclass
class KernelDescriptor:
    id: int
    kind: str
    bindings: list
    result_type: str
    input_name: str | None
    eligible: bool
    reason: str | None = None

    def as_json(self):
        value = {
            "id": self.id,
            "name": f"jpl_kernel_{self.id}",
            "kind": self.kind,
            "bindings": [_bound_descriptor(binding) for binding in self.bindings],
            "result_type": self.result_type,
            "local_size": [LOCAL_SIZE_X, 1, 1],
            "eligible": self.eligible,
        }
        if self.reason:
            value["reason"] = self.reason
        if self.eligible:
            value["interface"] = {
                "output": {"set": 0, "binding": 0, "element": self.result_type},
                "push_constants": [{"name": "element_count", "type": "uint32"}],
            }
            if self.input_name:
                value["interface"]["input"] = {
                    "set": 0, "binding": 1, "element": self.result_type,
                    "name": self.input_name,
                }
        return value


class KernelAnalyzer:
    """Find loops and conservatively select the subset emitted below.

    One rank-1 scalar input array matching the output element type may be
    indexed by the loop index. This is
    enough to chain map-style loops without materializing an intermediate CPU
    array. Other captures, user-function inlining, structs, and reductions
    remain CPU fallbacks.
    """

    _SUPPORTED_OPS = frozenset(("+", "-", "*"))

    def analyze(self, program):
        loops = []
        for command in program.commands:
            for expr in self._command_exprs(command):
                loops.extend(node for node in _walk_expr(expr)
                             if isinstance(node, (ArrayLoopExpr, SumLoopExpr)))
        return [self._describe(index, loop) for index, loop in enumerate(loops)]

    @staticmethod
    def _command_exprs(command):
        # Import here to avoid expanding the public AST import list above.
        from ast_nodes import (AssertCmd, FnCmd, LetCmd, LetStmt, ReturnStmt,
                               ShowCmd, TimeCmd, WriteCmd)
        if isinstance(command, (LetCmd, AssertCmd, ShowCmd, WriteCmd)):
            return [command.expr]
        if isinstance(command, TimeCmd):
            return KernelAnalyzer._command_exprs(command.command)
        if isinstance(command, FnCmd):
            return [stmt.expr for stmt in command.body
                    if isinstance(stmt, (LetStmt, ReturnStmt))]
        return []

    def _describe(self, id_, loop):
        kind = "array" if isinstance(loop, ArrayLoopExpr) else "sum"
        result = _type_name(loop.body.type)
        reason, input_name = self._unsupported_reason(loop)
        return KernelDescriptor(id_, kind, loop.bindings, result, input_name,
                                reason is None, reason)

    def _unsupported_reason(self, loop):
        if isinstance(loop, SumLoopExpr):
            return "reductions require a deterministic reduction/error-buffer pass", None
        if not isinstance(loop.body.type, (IntType, FloatType)):
            return "only scalar int and float array results are emitted", None
        # One invocation maps to one flattened output element.  Multi-D loop
        # support needs div/mod (and their runtime guards) to unflatten it.
        if len(loop.bindings) != 1:
            return "only rank-1 array loops are emitted in this phase", None
        variables = {loop.bindings[0].name}
        input_names = []
        for node in _walk_expr(loop.body):
            if not isinstance(node, ArrayIndexExpr):
                continue
            if (not isinstance(node.array_expr, VarExpr) or len(node.indices) != 1 or
                    not isinstance(node.indices[0], VarExpr) or
                    node.indices[0].name != loop.bindings[0].name or
                    not isinstance(node.array_expr.type, ArrayType) or
                    node.array_expr.type.rank != 1 or
                    type(node.array_expr.type.element_type) is not type(loop.body.type) or
                    not isinstance(node.array_expr.type.element_type, (IntType, FloatType))):
                return "only matching rank-1 scalar input[i] accesses are emitted", None
            if node.array_expr.name not in input_names:
                input_names.append(node.array_expr.name)
        if len(input_names) > 1:
            return "only one captured input array is emitted in this phase", None
        variables.update(input_names)
        for node in _walk_expr(loop.body):
            if isinstance(node, VarExpr) and node.name not in variables:
                return f"captured variable '{node.name}' needs a host buffer/push constant", None
            if isinstance(node, CallExpr):
                if not (node.function_name == "to_float" and len(node.args) == 1 and
                        isinstance(node.args[0], VarExpr) and
                        node.args[0].name == loop.bindings[0].name):
                    return f"call to '{node.function_name}' requires inlining or a GPU implementation", None
            if isinstance(node, (ArrayLoopExpr, SumLoopExpr)) and node is not loop:
                return "nested loops are not emitted in this phase", None
            if isinstance(node, IfExpr):
                return "conditionals require structured-control-flow lowering", None
            if isinstance(node, BinopExpr) and node.op not in self._SUPPORTED_OPS:
                return f"operator '{node.op}' requires checked or control-flow lowering", None
            if not isinstance(node, (ArrayLoopExpr, ArrayIndexExpr, IntExpr, FloatExpr,
                                     VarExpr, UnopExpr, BinopExpr, CallExpr)):
                return f"{type(node).__name__} is not in the scalar emitter subset", None
        return None, input_names[0] if input_names else None


class _Module:
    """Tiny binary SPIR-V writer.  Instructions use the SPIR-V word format."""

    def __init__(self):
        self.sections = {name: [] for name in ("capability", "memory", "entry",
                                                "execution", "annotation", "types",
                                                "function")}
        self.next_id = 1

    def id(self):
        value = self.next_id
        self.next_id += 1
        return value

    def emit(self, opcode, *operands, section="types"):
        words = self.sections[section]
        words.append(((len(operands) + 1) << 16) | opcode)
        words.extend(operands)

    def string(self, value):
        raw = value.encode("utf-8") + b"\0"
        raw += b"\0" * ((-len(raw)) % 4)
        return list(struct.unpack("<%dI" % (len(raw) // 4), raw))

    def binary(self):
        words = []
        for name in ("capability", "memory", "entry", "execution", "annotation",
                     "types", "function"):
            words.extend(self.sections[name])
        header = [SPIRV_MAGIC, SPIRV_VERSION_1_0, 0, self.next_id, 0]
        return struct.pack("<%dI" % (len(header) + len(words)), *(header + words))


class SpirvEmitter:
    """Emits one valid Vulkan compute module for an eligible descriptor."""

    def emit_array_kernel(self, descriptor, loop):
        if not descriptor.eligible:
            raise ValueError(descriptor.reason)
        has_input = descriptor.input_name is not None
        module = _Module()
        # Capabilities and module declarations.
        module.emit(17, 1, section="capability")  # OpCapability Shader
        module.emit(17, 11 if descriptor.result_type == "int" else 10,
                    section="capability")
        module.emit(14, 0, 1, section="memory")  # OpMemoryModel Logical GLSL450

        void = module.id(); bool_type = module.id(); uint = module.id(); int64 = module.id(); uint64 = module.id(); float64 = module.id()
        v3uint = module.id(); runtime_array = module.id(); output_struct = module.id()
        push_struct = module.id(); ptr_output = module.id(); ptr_push = module.id()
        ptr_input_v3 = module.id(); ptr_push_uint = module.id(); ptr_value = module.id()
        fn_type = module.id(); function = module.id(); entry = module.id()
        output = module.id(); input_buffer = module.id() if has_input else None
        push = module.id(); global_id = module.id()
        uint_zero = module.id(); uint_0_member = module.id()

        value_type = int64 if descriptor.result_type == "int" else float64
        # Type declarations.
        module.emit(19, void); module.emit(20, bool_type); module.emit(21, uint, 32, 0)
        if descriptor.result_type == "int":
            module.emit(21, int64, 64, 1)
            module.emit(21, uint64, 64, 0)
        else:
            module.emit(22, float64, 64)
        module.emit(23, v3uint, uint, 3)
        module.emit(29, runtime_array, value_type)  # OpTypeRuntimeArray
        module.emit(30, output_struct, runtime_array)
        module.emit(30, push_struct, uint)
        # SPIR-V 1.0 represents Vulkan storage buffers as Uniform pointers
        # decorated BufferBlock. StorageBuffer needs a newer SPIR-V version.
        module.emit(32, ptr_output, 2, output_struct)
        module.emit(32, ptr_push, 9, push_struct)
        module.emit(32, ptr_input_v3, 1, v3uint)
        module.emit(32, ptr_push_uint, 9, uint)
        module.emit(32, ptr_value, 2, value_type)
        module.emit(33, fn_type, void)
        # Layout/decorations: std430 output buffer and a four-byte push block.
        module.emit(71, runtime_array, 6, 8, section="annotation")
        module.emit(71, output_struct, 3, section="annotation")  # BufferBlock
        module.emit(72, output_struct, 0, 35, 0, section="annotation")
        module.emit(71, output, 34, 0, section="annotation")
        module.emit(71, output, 33, 0, section="annotation")
        if has_input:
            module.emit(71, input_buffer, 34, 0, section="annotation")
            module.emit(71, input_buffer, 33, 1, section="annotation")
        module.emit(71, push_struct, 2, section="annotation")
        module.emit(72, push_struct, 0, 35, 0, section="annotation")
        module.emit(71, global_id, 11, 28, section="annotation")  # GlobalInvocationId
        # Constants and global variables.
        module.emit(43, uint, uint_zero, 0); module.emit(43, uint, uint_0_member, 0)
        module.emit(59, ptr_output, output, 2); module.emit(59, ptr_push, push, 9)
        if has_input:
            module.emit(59, ptr_output, input_buffer, 2)
        module.emit(59, ptr_input_v3, global_id, 1)
        module.emit(15, 5, entry, *module.string("main"), global_id,
                    section="entry")
        module.emit(16, entry, 17, LOCAL_SIZE_X, 1, 1, section="execution")
        # Function and bounds guard.
        module.emit(54, void, entry, 0, fn_type, section="function")
        label_start = module.id(); label_write = module.id(); label_done = module.id()
        gid_vec = module.id(); gid = module.id(); bound_ptr = module.id(); bound = module.id(); in_range = module.id()
        module.emit(248, label_start, section="function")
        module.emit(61, v3uint, gid_vec, global_id, section="function")
        module.emit(81, uint, gid, gid_vec, 0, section="function")
        module.emit(65, ptr_push_uint, bound_ptr, push, uint_0_member, section="function")
        module.emit(61, uint, bound, bound_ptr, section="function")
        module.emit(176, bool_type, in_range, gid, bound, section="function")  # OpULessThan
        module.emit(247, label_done, 0, section="function")
        module.emit(250, in_range, label_write, label_done, section="function")
        module.emit(248, label_write, section="function")
        expression = self._expression(module, loop.body, loop.bindings[0].name,
                                      gid, uint, int64, uint64, float64, input_buffer,
                                      uint_zero, ptr_value)
        value_ptr = module.id()
        module.emit(65, ptr_value, value_ptr, output, uint_zero, gid, section="function")
        module.emit(62, value_ptr, expression, section="function")
        module.emit(249, label_done, section="function")
        module.emit(248, label_done, section="function")
        module.emit(253, section="function"); module.emit(56, section="function")
        return module.binary()

    def _expression(self, module, expr, loop_name, gid, uint, int64, uint64, float64,
                    input_buffer, uint_zero, ptr_value):
        if isinstance(expr, VarExpr):
            if expr.name != loop_name:
                raise ValueError("unexpected capture in emitter")
            widened = module.id(); module.emit(113, uint64, widened, gid, section="function")
            result = module.id(); module.emit(124, int64, result, widened, section="function")
            return result
        if isinstance(expr, IntExpr):
            result = module.id(); value = expr.value & ((1 << 64) - 1)
            module.emit(43, int64, result, value & 0xffffffff, value >> 32)
            return result
        if isinstance(expr, FloatExpr):
            result = module.id(); lo, hi = struct.unpack("<II", struct.pack("<d", expr.value))
            module.emit(43, float64, result, lo, hi)
            return result
        if isinstance(expr, CallExpr) and expr.function_name == "to_float":
            # The loop index originates as an unsigned 32-bit invocation ID
            # and is known non-negative, so the unsigned conversion is exactly
            # the JPL int-to-float conversion for this emitted subset.
            result = module.id()
            module.emit(112, float64, result, gid, section="function")  # OpConvertUToF
            return result
        if isinstance(expr, ArrayIndexExpr):
            if input_buffer is None:
                raise ValueError("unexpected input array in emitter")
            value_ptr = module.id()
            module.emit(65, ptr_value, value_ptr, input_buffer, uint_zero, gid,
                        section="function")
            result = module.id()
            module.emit(61, int64 if isinstance(expr.type, IntType) else float64,
                        result, value_ptr, section="function")
            return result
        if isinstance(expr, UnopExpr) and expr.op == "-":
            operand = self._expression(module, expr.operand, loop_name, gid, uint, int64, uint64, float64,
                                       input_buffer, uint_zero, ptr_value)
            result = module.id(); opcode = 127 if isinstance(expr.type, IntType) else 126
            module.emit(opcode, int64 if isinstance(expr.type, IntType) else float64, result, operand,
                        section="function")
            return result
        if isinstance(expr, BinopExpr):
            left = self._expression(module, expr.left, loop_name, gid, uint, int64, uint64, float64,
                                    input_buffer, uint_zero, ptr_value)
            right = self._expression(module, expr.right, loop_name, gid, uint, int64, uint64, float64,
                                     input_buffer, uint_zero, ptr_value)
            integer = isinstance(expr.type, IntType)
            opcode = {"+": 128 if integer else 129, "-": 130 if integer else 131,
                      "*": 132 if integer else 133}[expr.op]
            result = module.id()
            # Prevent an implementation from silently contracting a*b+c
            # while the host runtime decides whether its float-controls
            # properties are strong enough for JPL's remaining FP rules.
            if not integer:
                module.emit(71, result, 42, section="annotation")  # NoContraction
            module.emit(opcode, int64 if integer else float64, result, left, right,
                        section="function")
            return result
        raise ValueError(f"unsupported expression {type(expr).__name__}")


def emit_gpu_artifacts(program, source_name):
    """Write a manifest and every currently eligible module beside source_name."""
    descriptors = KernelAnalyzer().analyze(program)
    loops = []
    for command in program.commands:
        for expr in KernelAnalyzer._command_exprs(command):
            loops.extend(node for node in _walk_expr(expr)
                         if isinstance(node, (ArrayLoopExpr, SumLoopExpr)))
    output_dir = Path(source_name).with_suffix("").with_name(Path(source_name).stem + ".gpu")
    output_dir.mkdir(exist_ok=True)
    emitter = SpirvEmitter()
    modules = []
    for descriptor, loop in zip(descriptors, loops):
        if descriptor.eligible:
            # The CPU lowering consumes this stable manifest ID when both
            # `-c` and `-g` are requested in one compiler invocation.
            loop.gpu_kernel_id = descriptor.id
            loop.gpu_input_name = descriptor.input_name
            filename = f"jpl_kernel_{descriptor.id}.spv"
            (output_dir / filename).write_bytes(emitter.emit_array_kernel(descriptor, loop))
            modules.append(filename)
    manifest = {"version": 1, "target": "vulkan1.0", "modules": modules,
                "kernels": [descriptor.as_json() for descriptor in descriptors]}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                                   encoding="utf-8")
    return output_dir, descriptors
