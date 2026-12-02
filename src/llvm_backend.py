"""Typed LLVM lowering and native object emission for JPL."""

from llvmlite import binding as llvm, ir

from ast_nodes import (
    ArrayIndexExpr, ArrayLiteralExpr, ArrayLoopExpr, ArrayLValue, ArrayType,
    AssertCmd, AssertStmt, BinopExpr, BoolType, CallExpr, DotExpr, FalseExpr,
    FloatExpr, FloatType, FnCmd, IfExpr, IntExpr, IntType, LetCmd, LetStmt,
    PrintCmd, ReadCmd, ReturnStmt, ShowCmd, StructCmd, StructLiteralExpr,
    StructType, SumLoopExpr, TimeCmd, TrueExpr, UnopExpr, VarExpr, VoidExpr,
    VoidType, WriteCmd,
)
from jpl_builtins import FLOAT_TO_FLOAT, TWO_FLOATS_TO_FLOAT

I1, I8, I32, I64 = (ir.IntType(bits) for bits in (1, 8, 32, 64))
F64, PTR, VOID = ir.DoubleType(), ir.PointerType(), ir.VoidType()
ZERO, ONE, NULL = I64(0), I64(1), PTR(None)
IMAGE = ir.LiteralStructType((I64, I64, PTR))
ARGS = ir.LiteralStructType((I64, PTR))
SCALAR_TYPES = {IntType: I64, BoolType: I1, FloatType: F64, VoidType: VOID}
SHOW_TYPES = {IntType: "IntType", BoolType: "BoolType",
              FloatType: "FloatType", VoidType: "VoidType"}
INTEGER_OPS = {"+": "add", "-": "sub", "*": "mul", "/": "sdiv", "%": "srem"}
FLOAT_OPS = {"+": "fadd", "-": "fsub", "*": "fmul", "/": "fdiv", "%": "frem"}


class LLVMBackendError(Exception):
    pass


class LLVMBackend:
    def __init__(self, target_triple, gpu_enabled=False, gpu_directory=None):
        self.module = ir.Module(name="jpl", context=ir.Context())
        self.module.triple = target_triple
        self.gpu_enabled = gpu_enabled
        self.gpu_directory = gpu_directory
        self.structs = {"rgba": [(name, FloatType(-1)) for name in "rgba"]}
        self.struct_types = {}
        self.runtime = {}
        self.functions = {}
        self.strings = {}

    def typ(self, typ):
        if isinstance(typ, ArrayType):
            return ir.LiteralStructType((I64,) * typ.rank + (PTR,))
        if isinstance(typ, StructType):
            return self.struct_types[typ.name]
        return SCALAR_TYPES[type(typ)]

    def show_type(self, typ):
        if isinstance(typ, ArrayType):
            return f"(ArrayType {self.show_type(typ.element_type)} {typ.rank})"
        if isinstance(typ, StructType):
            fields = " ".join(self.show_type(t) for _, t in self.structs[typ.name])
            return f"(TupleType {fields})"
        return f"({SHOW_TYPES[type(typ)]})"

    def function(self, name, result, *params):
        return ir.Function(self.module, ir.FunctionType(result, params), name=name)

    def declare_runtime(self):
        signatures = {
            "fail_assertion": (VOID, PTR),
            "jpl_alloc": (PTR, I64),
            "jpl_retain": (VOID, PTR),
            "jpl_release": (VOID, PTR),
            "show": (VOID, PTR, PTR),
            "print": (VOID, PTR),
            "get_time": (F64,),
            "print_time": (VOID, F64),
            "read_image_parts": (VOID, PTR, PTR, PTR, PTR),
            "write_image_parts": (VOID, I64, I64, PTR, PTR),
            "to_int": (I64, F64),
            "to_float": (F64, I64),
        }
        for name in FLOAT_TO_FLOAT:
            signatures[name] = (F64, F64)
        for name in TWO_FLOATS_TO_FLOAT:
            signatures[name] = (F64, F64, F64)
        if self.gpu_enabled:
            for kind in ("i64", "f64", "rgba"):
                signatures[f"jpl_gpu_dispatch_{kind}_multi_dims_file"] = (
                    PTR, PTR, I32, PTR, PTR, I32, PTR, I32,
                )
            signatures.update(jpl_gpu_shutdown=(VOID,), jpl_gpu_retain=(VOID, PTR),
                              jpl_gpu_release=(VOID, PTR))
        self.runtime = {name: self.function(name, *signature)
                        for name, signature in signatures.items()}

    def string(self, value):
        if value not in self.strings:
            data = bytearray(value.encode("utf-8") + b"\0")
            typ = ir.ArrayType(I8, len(data))
            global_value = ir.GlobalVariable(self.module, typ, name=f".str.{len(self.strings)}")
            global_value.linkage = "private"
            global_value.global_constant = True
            global_value.unnamed_addr = True
            global_value.initializer = typ(data)
            self.strings[value] = global_value
        return self.strings[value]

    def program(self, program):
        for cmd in program.commands:
            if isinstance(cmd, StructCmd):
                self.structs[cmd.name] = cmd.fields
        for name in self.structs:
            self.struct_types[name] = self.module.context.get_identified_type(f"struct.{name}")
        for name, fields in self.structs.items():
            self.struct_types[name].set_body(*(self.typ(typ) for _, typ in fields))

        self.declare_runtime()
        entry = self.function("jpl_main", VOID, I64, PTR)
        main = self.function("jpl_main_impl", VOID, ARGS)
        main.linkage = "internal"
        functions = [cmd for cmd in program.commands if isinstance(cmd, FnCmd)]
        for cmd in functions:
            # Keep user function names out of the runtime symbol namespace.
            fn = self.function(f"jpl.fn.{cmd.name}", self.typ(cmd.return_type),
                               *(self.typ(param.type) for param in cmd.params))
            fn.linkage = "internal"
            self.functions[cmd.name] = fn
        for cmd in functions:
            lowering = FunctionLowering(self, self.functions[cmd.name])
            for param, value in zip(cmd.params, lowering.function.args):
                lowering.bind(param.lvalue, value)
            lowering.body(cmd.body)

        lowering = FunctionLowering(self, main)
        lowering.values["args"] = main.args[0]
        lowering.values["argnum"] = lowering.builder.extract_value(main.args[0], 0)
        lowering.body(cmd for cmd in program.commands if not isinstance(cmd, (FnCmd, StructCmd)))

        lowering = FunctionLowering(self, entry)
        entry.args[0].name = "count"
        entry.args[1].name = "data"
        builder = lowering.builder
        builder.call(main, [lowering.aggregate(ARGS, entry.args)])
        if self.gpu_enabled:
            lowering.call("jpl_gpu_shutdown")
        builder.ret_void()
        return self.module


def emit_native(module, object_path, ir_path=None, bitcode_path=None):
    """Verify the built module and emit native code for its runtime ABI."""
    # An arm64 Python process can still target the x86-64 macOS runtime.
    llvm.initialize_all_targets()
    llvm.initialize_all_asmprinters()
    target = llvm.Target.from_triple(module.triple)
    with target.create_target_machine(opt=3, reloc="pic", codemodel="small") as machine:
        module.data_layout = str(machine.target_data)
        with llvm.parse_assembly(str(module)) as verified:
            verified.verify()
            if ir_path is not None:
                ir_path.write_text(str(verified), encoding="utf-8")
            if bitcode_path is not None:
                bitcode_path.write_bytes(verified.as_bitcode())
            object_path.write_bytes(machine.emit_object(verified))


class FunctionLowering:
    def __init__(self, backend, function):
        self.backend = backend
        self.function = function
        self.builder = ir.IRBuilder(function.append_basic_block("entry"))
        self.values = {}
        self.owned_arrays = []

    def call(self, name, *args):
        return self.builder.call(self.backend.runtime[name], args)

    def string(self, text):
        return self.builder.gep(self.backend.string(text), [ZERO, ZERO], inbounds=True)

    def aggregate(self, typ, values):
        result = typ(ir.Undefined)
        for index, value in enumerate(values):
            result = self.builder.insert_value(result, value, index)
        return result

    def branch_from(self, target):
        block = self.builder.block
        self.builder.branch(target)
        return block

    def blocks(self, *names):
        return tuple(self.function.append_basic_block(name) for name in names)

    def phi(self, typ, *incoming):
        result = self.builder.phi(typ)
        for value, block in incoming:
            result.add_incoming(value, block)
        return result

    def guard(self, condition, message):
        builder = self.builder
        success, failure = self.blocks("ok", "fail")
        builder.cbranch(condition, success, failure)
        builder.position_at_end(failure)
        self.call("fail_assertion", self.string(message))
        builder.unreachable()
        builder.position_at_end(success)

    def allocate(self, typ, count):
        end = self.element_pointer(NULL, typ, ONE)
        stride = self.builder.ptrtoint(end, I64)
        return self.call("jpl_alloc", self.builder.mul(count, stride))

    def element_pointer(self, data, typ, index):
        return self.builder.gep(data, [index], source_etype=typ)

    def array_data(self, value):
        return self.builder.extract_value(value, len(value.type.elements) - 1)

    def array_reference(self, action, data):
        self.call(f"jpl_{action}", data)
        if self.backend.gpu_enabled:
            self.call(f"jpl_gpu_{action}", data)

    def release_arrays(self, transferred=None):
        for binding, (_, _, data) in enumerate(self.owned_arrays):
            if binding != transferred:
                self.array_reference("release", data)

    def bind(self, lvalue, value):
        self.values[lvalue.name] = value
        if isinstance(lvalue, ArrayLValue):
            for index, name in enumerate(lvalue.dims):
                self.values[name] = self.builder.extract_value(value, index)

    @staticmethod
    def borrowed(expr):
        return isinstance(expr, (VarExpr, DotExpr, ArrayIndexExpr))

    def contains_array(self, typ):
        return isinstance(typ, ArrayType) or (
            isinstance(typ, StructType) and any(
                self.contains_array(field) for _, field in self.backend.structs[typ.name]
            )
        )

    def body(self, commands):
        for cmd in commands:
            if self.builder.block.is_terminated:
                break
            self.statement(cmd)
        if not self.builder.block.is_terminated:
            if self.function.function_type.return_type != VOID:
                raise LLVMBackendError(f"function '{self.function.name}' has no return")
            self.release_arrays()
            self.builder.ret_void()

    def statement(self, cmd):
        builder = self.builder
        if isinstance(cmd, ReadCmd):
            result = builder.alloca(IMAGE)
            fields = [builder.gep(result, [ZERO, I32(i)]) for i in range(3)]
            self.call("read_image_parts", *fields, self.string(cmd.filename.strip('"')))
            value = builder.load(result, typ=IMAGE)
            self.bind(cmd.argument, value)
            self.owned_arrays.append((cmd.argument.name, value, self.array_data(value)))
        elif isinstance(cmd, WriteCmd):
            value = self.expression(cmd.expr)
            fields = [builder.extract_value(value, index) for index in range(3)]
            self.call("write_image_parts", *fields, self.string(cmd.filename.strip('"')))
        elif isinstance(cmd, TimeCmd):
            before = self.call("get_time")
            self.statement(cmd.command)
            after = self.call("get_time")
            self.call("print_time", builder.fsub(after, before))
        elif isinstance(cmd, (LetCmd, LetStmt)):
            value = self.expression(cmd.expr)
            self.bind(cmd.lvalue, value)
            if isinstance(cmd.expr.type, ArrayType):
                data = self.array_data(value)
                if self.borrowed(cmd.expr):
                    self.array_reference("retain", data)
                self.owned_arrays.append((cmd.lvalue.name, value, data))
        elif isinstance(cmd, (AssertCmd, AssertStmt)):
            self.guard(self.expression(cmd.expr), cmd.message.strip('"'))
        elif isinstance(cmd, ShowCmd):
            value = self.expression(cmd.expr)
            data = NULL
            if not isinstance(cmd.expr.type, VoidType):
                data = builder.alloca(value.type)
                builder.store(value, data)
            self.call("show", self.string(self.backend.show_type(cmd.expr.type)), data)
        elif isinstance(cmd, PrintCmd):
            self.call("print", self.string(cmd.message.strip('"')))
        elif isinstance(cmd, ReturnStmt):
            value = self.expression(cmd.expr)
            transferred = None
            if isinstance(cmd.expr.type, ArrayType):
                if isinstance(cmd.expr, VarExpr):
                    transferred = next(
                        (i for i, (name, owned, _) in enumerate(self.owned_arrays)
                         if name == cmd.expr.name and value is owned), None
                    )
                if transferred is None and self.borrowed(cmd.expr):
                    self.array_reference("retain", self.array_data(value))
            self.release_arrays(transferred)
            if isinstance(cmd.expr.type, VoidType):
                builder.ret_void()
            else:
                builder.ret(value)
        else:
            raise LLVMBackendError(f"unsupported CPU command: {type(cmd).__name__}")

    def expression(self, expr):
        builder = self.builder
        if isinstance(expr, IntExpr):
            return I64(expr.value)
        if isinstance(expr, FloatExpr):
            return F64(expr.value)
        if isinstance(expr, (TrueExpr, FalseExpr)):
            return I1(int(isinstance(expr, TrueExpr)))
        if isinstance(expr, VoidExpr):
            return None
        if isinstance(expr, VarExpr):
            return self.values[expr.name]
        if isinstance(expr, ArrayLiteralExpr):
            element_type = self.backend.typ(expr.type.element_type)
            count = I64(len(expr.elements))
            data = self.allocate(element_type, count)
            for index, element in enumerate(expr.elements):
                value = self.expression(element)
                builder.store(value, self.element_pointer(data, element_type, I64(index)))
            return self.aggregate(self.backend.typ(expr.type), (count, data))
        if isinstance(expr, StructLiteralExpr):
            return self.aggregate(self.backend.typ(expr.type),
                                  (self.expression(field) for field in expr.fields))
        if isinstance(expr, DotExpr):
            value = self.expression(expr.struct_expr)
            fields = self.backend.structs[expr.struct_expr.type.name]
            index = next(i for i, (name, _) in enumerate(fields) if name == expr.field)
            return builder.extract_value(value, index)
        if isinstance(expr, UnopExpr):
            value = self.expression(expr.operand)
            if expr.op == "-":
                return builder.neg(value) if value.type == I64 else builder.fsub(F64(0.0), value)
            return builder.not_(value)
        if isinstance(expr, BinopExpr):
            return self.binary(expr)
        if isinstance(expr, IfExpr):
            return self.conditional(expr)
        if isinstance(expr, ArrayLoopExpr):
            return self.array_loop(expr)
        if isinstance(expr, SumLoopExpr):
            return self.sum_loop(expr)
        if isinstance(expr, ArrayIndexExpr):
            array = self.expression(expr.array_expr)
            offset = ZERO
            for dimension, index_expr in enumerate(expr.indices):
                index = self.expression(index_expr)
                bound = builder.extract_value(array, dimension)
                self.guard(builder.icmp_signed(">=", index, ZERO), "negative array index")
                self.guard(builder.icmp_signed("<", index, bound), "index too large")
                offset = builder.add(builder.mul(offset, bound), index)
            typ = self.backend.typ(expr.type)
            return builder.load(self.element_pointer(self.array_data(array), typ, offset), typ=typ)
        if isinstance(expr, CallExpr):
            arguments = [self.expression(arg) for arg in expr.args]
            name = expr.function_name
            function = self.backend.functions.get(name) or self.backend.runtime[name]
            result = builder.call(function, arguments)
            for arg, value in zip(expr.args, arguments):
                if (isinstance(arg.type, ArrayType)
                        and not self.borrowed(arg) and not self.contains_array(arg.type.element_type)):
                    self.array_reference("release", self.array_data(value))
            return result
        raise LLVMBackendError(f"unsupported CPU expression: {type(expr).__name__}")

    def binary(self, expr):
        builder = self.builder
        left = self.expression(expr.left)
        op = expr.op
        if op in ("&&", "||"):
            left_exit = builder.block
            right_block, end = self.blocks("logical.right", "logical.end")
            if op == "&&":
                builder.cbranch(left, right_block, end)
            else:
                builder.cbranch(left, end, right_block)
            builder.position_at_end(right_block)
            right = self.expression(expr.right)
            right_exit = self.branch_from(end)
            builder.position_at_end(end)
            return self.phi(I1, (I1(int(op == "||")), left_exit), (right, right_exit))

        right = self.expression(expr.right)
        if op in ("/", "%") and left.type == I64:
            self.guard(builder.icmp_signed("!=", right, ZERO), "division by zero")
        operators = FLOAT_OPS if left.type == F64 else INTEGER_OPS
        if op in operators:
            return getattr(builder, operators[op])(left, right)
        if left.type == F64:
            return builder.fcmp_ordered(op, left, right)
        return builder.icmp_signed(op, left, right)

    def conditional(self, expr):
        builder = self.builder
        condition = self.expression(expr.condition)
        yes, no, end = self.blocks("if.then", "if.else", "if.end")
        builder.cbranch(condition, yes, no)
        builder.position_at_end(yes)
        yes_value = self.expression(expr.then_branch)
        if isinstance(expr.type, ArrayType) and self.borrowed(expr.then_branch):
            self.array_reference("retain", self.array_data(yes_value))
        yes_exit = self.branch_from(end)
        builder.position_at_end(no)
        no_value = self.expression(expr.else_branch)
        if isinstance(expr.type, ArrayType) and self.borrowed(expr.else_branch):
            self.array_reference("retain", self.array_data(no_value))
        no_exit = self.branch_from(end)
        builder.position_at_end(end)
        if isinstance(expr.type, VoidType):
            return None
        return self.phi(yes_value.type, (yes_value, yes_exit), (no_value, no_exit))

    def loop_bounds(self, expr):
        bounds = []
        count = ONE
        for binding in expr.bindings:
            bound = self.expression(binding.bound)
            self.guard(self.builder.icmp_signed(">", bound, ZERO), "non-positive loop bound")
            bounds.append(bound)
            count = self.builder.mul(count, bound)
        return bounds, count

    def loop_value(self, expr, bounds, index):
        builder = self.builder
        saved = self.values.copy()
        for binding, bound in reversed(list(zip(expr.bindings, bounds))):
            self.values[binding.name] = builder.srem(index, bound)
            index = builder.sdiv(index, bound)
        result = self.expression(expr.body)
        self.values = saved
        return result

    def argument_vector(self, typ, values):
        builder = self.builder
        array = builder.alloca(ir.ArrayType(typ, len(values)))
        for index, value in enumerate(values):
            builder.store(value, builder.gep(array, [ZERO, I64(index)]))
        return array

    def gpu_dispatch(self, expr, typ, bounds, count):
        if (not self.backend.gpu_enabled or not hasattr(expr, "gpu_kernel_id")
                or len(bounds) > 4):
            return None
        kinds = {I64: "i64", F64: "f64", self.backend.struct_types["rgba"]: "rgba"}
        kind = kinds.get(typ)
        if kind is None:
            return None
        builder = self.builder
        path = self.string(f"{self.backend.gpu_directory}/jpl_kernel_{expr.gpu_kernel_id}.spv")
        inputs = [self.values[name] for name in getattr(expr, "gpu_input_names", ())]
        pointers, counts = NULL, NULL
        compatible = builder.icmp_unsigned("<=", count, I64(0xffffffff))
        if inputs:
            pointers = self.argument_vector(PTR, [self.array_data(value) for value in inputs])
            # Kernels index inputs using the output's row-major strides.
            sizes = []
            for value in inputs:
                size = ONE
                for dimension, bound in enumerate(bounds):
                    extent = builder.extract_value(value, dimension)
                    size = builder.mul(size, extent)
                    match = builder.icmp_signed("==" if dimension else ">=", extent, bound)
                    compatible = builder.and_(compatible, match)
                sizes.append(size)
            counts = self.argument_vector(I64, sizes)
        dimensions = self.argument_vector(I64, bounds)
        # A zero count makes the runtime decline rather than truncate a large loop.
        count32 = builder.select(compatible, builder.trunc(count, I32), I32(0))
        return self.call(f"jpl_gpu_dispatch_{kind}_multi_dims_file", path, count32,
                         pointers, counts, I32(len(inputs)), dimensions, I32(len(bounds)))

    def array_loop(self, expr):
        builder = self.builder
        bounds, count = self.loop_bounds(expr)
        typ = self.backend.typ(expr.body.type)
        gpu = self.gpu_dispatch(expr, typ, bounds, count)
        if gpu is not None:
            cpu, join = self.blocks("array.cpu", "array.join")
            gpu_exit = builder.block
            builder.cbranch(builder.icmp_unsigned("!=", gpu, NULL), join, cpu)
            builder.position_at_end(cpu)
        data = self.allocate(typ, count)
        head, body, done = self.blocks("array.head", "array.body", "array.end")
        start = self.branch_from(head)
        builder.position_at_end(head)
        index = self.phi(I64, (ZERO, start))
        builder.cbranch(builder.icmp_signed("<", index, count), body, done)
        builder.position_at_end(body)
        value = self.loop_value(expr, bounds, index)
        builder.store(value, self.element_pointer(data, typ, index))
        next_index = builder.add(index, ONE)
        index.add_incoming(next_index, self.branch_from(head))
        builder.position_at_end(done)
        if gpu is not None:
            self.branch_from(join)
            builder.position_at_end(join)
            data = self.phi(PTR, (data, done), (gpu, gpu_exit))
        return self.aggregate(self.backend.typ(expr.type), [*bounds, data])

    def sum_loop(self, expr):
        builder = self.builder
        bounds, count = self.loop_bounds(expr)
        typ = self.backend.typ(expr.type)
        gpu = self.gpu_dispatch(expr, typ, bounds, count)
        if gpu is not None:
            gpu_ok = builder.icmp_unsigned("!=", gpu, NULL)

        head, body, done = self.blocks("sum.head", "sum.body", "sum.end")
        start = self.branch_from(head)
        builder.position_at_end(head)
        index = self.phi(I64, (ZERO, start))
        total = self.phi(typ, (typ(0), start))
        builder.cbranch(builder.icmp_signed("<", index, count), body, done)
        builder.position_at_end(body)
        if gpu is not None:
            mapped, cpu, join = self.blocks("sumgpu", "sum.cpu", "sum.value")
            builder.cbranch(gpu_ok, mapped, cpu)
            builder.position_at_end(mapped)
            mapped_value = builder.load(self.element_pointer(gpu, typ, index), typ=typ)
            self.branch_from(join)
            builder.position_at_end(cpu)
            cpu_value = self.loop_value(expr, bounds, index)
            cpu_exit = self.branch_from(join)
            builder.position_at_end(join)
            value = self.phi(typ, (mapped_value, mapped), (cpu_value, cpu_exit))
        else:
            value = self.loop_value(expr, bounds, index)
        add = builder.fadd if typ == F64 else builder.add
        next_total = add(total, value)
        next_index = builder.add(index, ONE)
        back = self.branch_from(head)
        total.add_incoming(next_total, back)
        index.add_incoming(next_index, back)
        builder.position_at_end(done)
        if gpu is not None:
            self.call("jpl_gpu_release", gpu)
        return total
