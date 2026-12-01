"""Vulkan Shader-SPIR-V emission for the deliberately small JPL GPU subset.

This is intentionally a SPIR-V emitter, rather than LLVM IR passed to LLVM's
SPIR-V target.  LLVM's commonly available SPIR-V path emits the OpenCL
``Kernel`` environment; Vulkan requires the logically-addressed ``Shader``
environment used here.  The generated modules are binary SPIR-V 1.0 compute
shaders and do not depend on a compiler installed on the build machine.
"""

from dataclasses import dataclass, replace
import json
from pathlib import Path
import struct

from ast_nodes import (ArrayIndexExpr, ArrayLoopExpr, ArrayType, BinopExpr, BoolType, CallExpr, Expr,
                       FloatExpr, FloatType, IfExpr, IntExpr, IntType,
                       LoopBinding, SumLoopExpr, StructLiteralExpr, StructType, UnopExpr, VarExpr)
from ast_nodes import LetStmt, ReturnStmt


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
    if isinstance(type_node, StructType) and type_node.name == "rgba":
        return "rgba"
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
    input_names: list[str]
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
                "push_constants": ([{"name": "element_count", "type": "uint32"}] +
                                   [{"name": f"dimension_{index}", "type": "uint32"}
                                    for index, _ in enumerate(self.bindings)]),
            }
            if self.input_names:
                value["interface"]["inputs"] = [{
                    "set": 0, "binding": 1, "element": self.result_type,
                    "name": name,
                } for name in self.input_names]
                # Keep the original singular field for tooling written against
                # the first revision of the manifest.
                value["interface"]["input"] = value["interface"]["inputs"][0]
        return value


class KernelAnalyzer:
    """Find loops and conservatively select the subset emitted below.

    One rank-1 scalar input array matching the output element type may be
    indexed by the loop index. This is
    enough to chain map-style loops without materializing an intermediate CPU
    array. Other captures, user-function inlining, structs, and reductions
    remain CPU fallbacks.
    """

    _SUPPORTED_OPS = frozenset(("+", "-", "*", "/", "%", "<", ">", "<=", ">=", "==", "!="))

    def analyze(self, program):
        from ast_nodes import FnCmd
        self.functions = {command.name: command for command in program.commands
                          if isinstance(command, FnCmd)}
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
        body, reason = self._inline_calls(loop.body, set())
        result = _type_name(body.type)
        if reason is None:
            reason, input_names = self._unsupported_reason(loop, body)
        else:
            input_names = None
        input_names = [] if input_names is None else input_names
        if reason is None: loop.gpu_body = body
        return KernelDescriptor(id_, kind, loop.bindings, result,
                                input_names[0] if input_names else None, input_names,
                                reason is None, reason)

    def _unsupported_reason(self, loop, body):
        rgba = isinstance(body.type, StructType) and body.type.name == "rgba"
        if not isinstance(body.type, (IntType, FloatType)) and not rgba:
            return "only scalar values and rgba array results are emitted", None
        if len(loop.bindings) > 4:
            return "at most four dimensions are currently representable in a kernel", None
        # Rank-one kernels consume only GlobalInvocationId and the total count
        # already supplied by the host push constant, so their bound may be a
        # runtime value (for example `array [i : N]` in a function).  Higher
        # ranks must currently be constants because the shader has to unflatten
        # the ID itself.
        variables = {binding.name for binding in loop.bindings}
        input_names = []
        for node in _walk_expr(body):
            if not isinstance(node, ArrayIndexExpr):
                continue
            if (not isinstance(node.array_expr, VarExpr) or len(node.indices) != len(loop.bindings) or
                    any(not isinstance(index, VarExpr) or index.name != binding.name
                        for index, binding in zip(node.indices, loop.bindings)) or
                    not isinstance(node.array_expr.type, ArrayType) or
                    node.array_expr.type.rank != len(loop.bindings) or
                    type(node.array_expr.type.element_type) is not type(body.type) or
                    not isinstance(node.array_expr.type.element_type, (IntType, FloatType))):
                return "input accesses must use all loop indices in order and match the scalar result type", None
            if node.array_expr.name not in input_names:
                input_names.append(node.array_expr.name)
        if len(input_names) > 16:
            return "kernels support at most sixteen input arrays", None
        variables.update(input_names)
        for node in _walk_expr(body):
            if isinstance(node, VarExpr) and node.name not in variables:
                return f"captured variable '{node.name}' needs a host buffer/push constant", None
            if isinstance(node, CallExpr):
                if not (node.function_name == "to_float" and len(node.args) == 1 and
                        isinstance(node.args[0], VarExpr) and
                        node.args[0].name in variables):
                    return f"call to '{node.function_name}' requires inlining or a GPU implementation", None
            if isinstance(node, (ArrayLoopExpr, SumLoopExpr)) and node is not loop:
                return "nested loops are not emitted in this phase", None
            if isinstance(node, BinopExpr) and node.op not in self._SUPPORTED_OPS:
                return f"operator '{node.op}' requires checked or control-flow lowering", None
            if isinstance(node, BinopExpr) and node.op in ("/", "%") and not isinstance(node.type, IntType):
                return "only checked integer division and modulo are emitted", None
            if not isinstance(node, (ArrayLoopExpr, ArrayIndexExpr, IntExpr, FloatExpr,
                                     VarExpr, UnopExpr, BinopExpr, IfExpr, CallExpr,
                                     StructLiteralExpr)):
                return f"{type(node).__name__} is not in the scalar emitter subset", None
        return None, input_names

    def _substitute(self, expr, names):
        if isinstance(expr, VarExpr): return names.get(expr.name, expr)
        if isinstance(expr, UnopExpr): return self._copy(expr, operand=self._substitute(expr.operand, names))
        if isinstance(expr, BinopExpr): return self._copy(expr, left=self._substitute(expr.left, names), right=self._substitute(expr.right, names))
        if isinstance(expr, IfExpr): return self._copy(expr, condition=self._substitute(expr.condition, names), then_branch=self._substitute(expr.then_branch, names), else_branch=self._substitute(expr.else_branch, names))
        if isinstance(expr, ArrayIndexExpr): return self._copy(expr, array_expr=self._substitute(expr.array_expr, names), indices=[self._substitute(index, names) for index in expr.indices])
        if isinstance(expr, CallExpr): return self._copy(expr, args=[self._substitute(argument, names) for argument in expr.args])
        return expr

    @staticmethod
    def _copy(expr, **changes):
        copy = replace(expr, **changes)
        copy.type = expr.type
        return copy

    def _inline_calls(self, expr, active):
        """Inline pure let/return JPL functions; retain CPU fallback otherwise."""
        if isinstance(expr, CallExpr) and expr.function_name in self.functions:
            if expr.function_name in active:
                return expr, f"recursive call to '{expr.function_name}' cannot be inlined into a GPU kernel"
            function = self.functions[expr.function_name]
            if (not function.body or not isinstance(function.body[-1], ReturnStmt) or
                    any(not isinstance(stmt, (LetStmt, ReturnStmt)) for stmt in function.body)):
                return expr, f"function '{expr.function_name}' has GPU-ineligible control flow or side effects"
            values=[]
            for argument in expr.args:
                value, reason=self._inline_calls(argument, active)
                if reason: return expr, reason
                values.append(value)
            names={param.lvalue.name:value for param,value in zip(function.params, values)}
            for statement in function.body[:-1]:
                value, reason=self._inline_calls(self._substitute(statement.expr, names), active | {expr.function_name})
                if reason: return expr, reason
                names[statement.lvalue.name]=value
            return self._inline_calls(self._substitute(function.body[-1].expr, names), active | {expr.function_name})
        if isinstance(expr, UnopExpr):
            value, reason=self._inline_calls(expr.operand, active); return self._copy(expr, operand=value), reason
        if isinstance(expr, BinopExpr):
            left, reason=self._inline_calls(expr.left, active)
            if reason: return expr, reason
            right, reason=self._inline_calls(expr.right, active); return self._copy(expr, left=left, right=right), reason
        if isinstance(expr, IfExpr):
            condition, reason=self._inline_calls(expr.condition, active)
            if reason: return expr, reason
            yes, reason=self._inline_calls(expr.then_branch, active)
            if reason: return expr, reason
            no, reason=self._inline_calls(expr.else_branch, active); return self._copy(expr, condition=condition, then_branch=yes, else_branch=no), reason
        if isinstance(expr, ArrayIndexExpr):
            array, reason=self._inline_calls(expr.array_expr, active)
            if reason: return expr, reason
            indices=[]
            for index in expr.indices:
                value, reason=self._inline_calls(index, active)
                if reason: return expr, reason
                indices.append(value)
            return self._copy(expr, array_expr=array, indices=indices), None
        return expr, None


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
        input_names = descriptor.input_names
        body = getattr(loop, 'gpu_body', loop.body)
        needs_checked_arithmetic = any(isinstance(node, BinopExpr) and node.op in ('/', '%')
                                       for node in _walk_expr(body))
        module = _Module()
        # Capabilities and module declarations.
        module.emit(17, 1, section="capability")  # OpCapability Shader
        if needs_checked_arithmetic:
            module.emit(17, 21, section="capability")  # OpCapability AtomicStorage
        module.emit(17, 11, section="capability")  # Int64 loop indices
        if descriptor.result_type != "int":
            module.emit(17, 10, section="capability")  # Float64 values/rgba
        module.emit(14, 0, 1, section="memory")  # OpMemoryModel Logical GLSL450

        void = module.id(); bool_type = module.id(); uint = module.id(); int64 = module.id(); uint64 = module.id(); float64 = module.id(); rgba_type = module.id()
        module.rgba_type = rgba_type
        v3uint = module.id(); runtime_array = module.id(); output_struct = module.id(); error_array = module.id(); error_struct = module.id()
        push_struct = module.id(); ptr_output = module.id(); ptr_push = module.id()
        ptr_input_v3 = module.id(); ptr_push_uint = module.id(); ptr_value = module.id(); ptr_error = module.id(); ptr_error_uint = module.id()
        fn_type = module.id(); function = module.id(); entry = module.id()
        output = module.id(); input_buffers = {name: module.id() for name in input_names}; error_buffer = module.id()
        push = module.id(); global_id = module.id()
        uint_zero = module.id(); uint_one = module.id(); uint_0_member = module.id(); int_zero = module.id()

        value_type = int64 if descriptor.result_type == "int" else (rgba_type if descriptor.result_type == "rgba" else float64)
        # Type declarations.
        module.emit(19, void); module.emit(20, bool_type); module.emit(21, uint, 32, 0)
        module.emit(21, int64, 64, 1)
        module.emit(21, uint64, 64, 0)
        if descriptor.result_type != "int": module.emit(22, float64, 64)
        if descriptor.result_type == "rgba":
            module.emit(30, rgba_type, float64, float64, float64, float64)
        module.emit(23, v3uint, uint, 3)
        module.emit(29, runtime_array, value_type)  # OpTypeRuntimeArray
        module.emit(30, output_struct, runtime_array)
        module.emit(29, error_array, uint)
        module.emit(30, error_struct, error_array)
        module.emit(30, push_struct, uint, uint, uint, uint, uint)
        # SPIR-V 1.0 represents Vulkan storage buffers as Uniform pointers
        # decorated BufferBlock. StorageBuffer needs a newer SPIR-V version.
        module.emit(32, ptr_output, 2, output_struct)
        module.emit(32, ptr_push, 9, push_struct)
        module.emit(32, ptr_input_v3, 1, v3uint)
        module.emit(32, ptr_push_uint, 9, uint)
        module.emit(32, ptr_value, 2, value_type)
        module.emit(32, ptr_error, 2, error_struct)
        module.emit(32, ptr_error_uint, 2, uint)
        module.emit(33, fn_type, void)
        # Layout/decorations: std430 output buffer and a four-byte push block.
        module.emit(71, runtime_array, 6, 32 if descriptor.result_type == "rgba" else 8, section="annotation")
        if descriptor.result_type == "rgba":
            for member in range(4): module.emit(72, rgba_type, member, 35, member * 8, section="annotation")
        module.emit(71, output_struct, 3, section="annotation")  # BufferBlock
        module.emit(72, output_struct, 0, 35, 0, section="annotation")
        module.emit(71, error_array, 6, 4, section="annotation")
        module.emit(71, error_struct, 3, section="annotation")
        module.emit(72, error_struct, 0, 35, 0, section="annotation")
        module.emit(71, output, 34, 0, section="annotation")
        module.emit(71, output, 33, 0, section="annotation")
        for binding, input_buffer in enumerate(input_buffers.values(), 1):
            module.emit(71, input_buffer, 34, 0, section="annotation")
            module.emit(71, input_buffer, 33, binding, section="annotation")
        module.emit(71, error_buffer, 34, 0, section="annotation")
        module.emit(71, error_buffer, 33, len(input_names) + 1, section="annotation")
        module.emit(71, push_struct, 2, section="annotation")
        for member in range(5):
            module.emit(72, push_struct, member, 35, member * 4, section="annotation")
        module.emit(71, global_id, 11, 28, section="annotation")  # GlobalInvocationId
        # Constants and global variables.
        module.emit(43, uint, uint_zero, 0); module.emit(43, uint, uint_one, 1); module.emit(43, uint, uint_0_member, 0)
        module.emit(43, int64, int_zero, 0, 0)
        module.emit(59, ptr_output, output, 2); module.emit(59, ptr_push, push, 9)
        for input_buffer in input_buffers.values():
            module.emit(59, ptr_output, input_buffer, 2)
        module.emit(59, ptr_error, error_buffer, 2)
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
        expression = self._expression(module, body, loop.bindings,
                                      gid, uint, int64, uint64, float64, input_buffers,
                                      uint_zero, ptr_value, push, ptr_push_uint, error_buffer,
                                      ptr_error_uint, uint_one, int_zero)
        value_ptr = module.id()
        module.emit(65, ptr_value, value_ptr, output, uint_zero, gid, section="function")
        module.emit(62, value_ptr, expression, section="function")
        module.emit(249, label_done, section="function")
        module.emit(248, label_done, section="function")
        module.emit(253, section="function"); module.emit(56, section="function")
        return module.binary()

    def _expression(self, module, expr, bindings, gid, uint, int64, uint64, float64,
                    input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer,
                    ptr_error_uint, uint_one, int_zero):
        if isinstance(expr, VarExpr):
            position = next((i for i, binding in enumerate(bindings)
                             if binding.name == expr.name), None)
            if position is None:
                raise ValueError("unexpected capture in emitter")
            coordinate = gid
            # The flattened invocation ID is row-major. The host supplies up
            # to four runtime dimensions in push-constant members 1..4.
            def bound_value(binding, binding_position):
                if isinstance(binding.bound, IntExpr):
                    constant = module.id(); module.emit(43, uint, constant, binding.bound.value)
                    return constant
                member = module.id(); module.emit(43, uint, member, binding_position + 1)
                pointer = module.id(); module.emit(65, ptr_push_uint, pointer, push, member, section="function")
                value = module.id(); module.emit(61, uint, value, pointer, section="function")
                return value
            for bound in bindings[position + 1:]:
                divisor = bound_value(bound, bindings.index(bound))
                quotient = module.id(); module.emit(134, uint, quotient, coordinate, divisor, section="function")
                coordinate = quotient
            modulus = bound_value(bindings[position], position)
            reduced = module.id(); module.emit(137, uint, reduced, coordinate, modulus, section="function")
            coordinate = reduced
            widened = module.id(); module.emit(113, uint64, widened, coordinate, section="function")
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
        if isinstance(expr, StructLiteralExpr) and expr.struct_name == "rgba":
            fields = [self._expression(module, field, bindings, gid, uint, int64,
                                       uint64, float64, input_buffers, uint_zero,
                                       ptr_value, push, ptr_push_uint, error_buffer,
                                       ptr_error_uint, uint_one, int_zero)
                      for field in expr.fields]
            result = module.id()
            module.emit(80, module.rgba_type, result, *fields, section="function")
            return result
        if isinstance(expr, CallExpr) and expr.function_name == "to_float":
            # The loop index originates as an unsigned 32-bit invocation ID
            # and is known non-negative, so the unsigned conversion is exactly
            # the JPL int-to-float conversion for this emitted subset.
            index = self._expression(module, expr.args[0], bindings, gid, uint, int64,
                                     uint64, float64, input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            result = module.id()
            module.emit(111, float64, result, index, section="function")  # OpConvertSToF
            return result
        if isinstance(expr, ArrayIndexExpr):
            input_buffer = input_buffers.get(expr.array_expr.name)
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
            operand = self._expression(module, expr.operand, bindings, gid, uint, int64, uint64, float64,
                                       input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            result = module.id(); opcode = 127 if isinstance(expr.type, IntType) else 126
            module.emit(opcode, int64 if isinstance(expr.type, IntType) else float64, result, operand,
                        section="function")
            return result
        if isinstance(expr, BinopExpr):
            left = self._expression(module, expr.left, bindings, gid, uint, int64, uint64, float64,
                                    input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            right = self._expression(module, expr.right, bindings, gid, uint, int64, uint64, float64,
                                     input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            if expr.op in ("<", ">", "<=", ">=", "==", "!="):
                result = module.id()
                integer = isinstance(expr.left.type, IntType)
                if integer:
                    opcode = {"<": 179, ">": 181, "<=": 183, ">=": 185,
                              "==": 170, "!=": 171}[expr.op]
                else:
                    opcode = {"<": 184, ">": 186, "<=": 188, ">=": 190,
                              "==": 180, "!=": 182}[expr.op]
                # Bool type is the first allocated ID in every module.
                module.emit(opcode, 2, result, left, right, section="function")
                return result
            if expr.op in ("/", "%") and isinstance(expr.type, IntType):
                nonzero = module.id(); module.emit(171, 2, nonzero, right, int_zero, section="function")
                good = module.id(); bad = module.id(); done = module.id()
                module.emit(247, done, 0, section="function")
                module.emit(250, nonzero, good, bad, section="function")
                module.emit(248, good, section="function")
                quotient = module.id(); module.emit(135 if expr.op == "/" else 139, int64, quotient, left, right, section="function")
                module.emit(249, done, section="function")
                module.emit(248, bad, section="function")
                error_ptr = module.id(); module.emit(65, ptr_error_uint, error_ptr, error_buffer, uint_zero, uint_zero, section="function")
                ignored = module.id(); module.emit(242, uint, ignored, error_ptr, uint_one, uint_zero, uint_one, section="function")
                module.emit(249, done, section="function")
                module.emit(248, done, section="function")
                result = module.id(); module.emit(245, int64, result, quotient, good, int_zero, bad, section="function")
                return result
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
        if isinstance(expr, IfExpr):
            condition = self._expression(module, expr.condition, bindings, gid, uint, int64,
                                         uint64, float64, input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            yes = self._expression(module, expr.then_branch, bindings, gid, uint, int64,
                                   uint64, float64, input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            no = self._expression(module, expr.else_branch, bindings, gid, uint, int64,
                                  uint64, float64, input_buffers, uint_zero, ptr_value, push, ptr_push_uint, error_buffer, ptr_error_uint, uint_one, int_zero)
            result = module.id()
            module.emit(169, int64 if isinstance(expr.type, IntType) else float64,
                        result, condition, yes, no, section="function")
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
            loop.gpu_input_names = descriptor.input_names
            filename = f"jpl_kernel_{descriptor.id}.spv"
            (output_dir / filename).write_bytes(emitter.emit_array_kernel(descriptor, loop))
            modules.append(filename)
    manifest = {"version": 1, "target": "vulkan1.0", "modules": modules,
                "kernels": [descriptor.as_json() for descriptor in descriptors]}
    (output_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n",
                                                   encoding="utf-8")
    return output_dir, descriptors
