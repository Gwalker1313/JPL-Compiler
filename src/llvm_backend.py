"""Direct LLVM IR lowering for the scalar JPL execution subset."""
from ast_nodes import (ArrayIndexExpr, ArrayLiteralExpr, ArrayLoopExpr, ArrayLValue, ArrayType, AssertCmd, AssertStmt, BinopExpr, BoolType, CallExpr,
    DotExpr, FalseExpr, FloatExpr, FloatType, FnCmd, IfExpr, IntExpr, IntType, LetCmd,
    LetStmt, PrintCmd, ReadCmd, ReturnStmt, ShowCmd, StructCmd, StructLiteralExpr, StructType, SumLoopExpr, TimeCmd, TrueExpr, UnopExpr, VarExpr, VoidExpr, VoidType, WriteCmd)

class LLVMBackendError(Exception): pass

class LLVMBackend:
    def __init__(self, target_triple, gpu_enabled=False, gpu_directory=None): self.globals=[]; self.functions=[]; self.g=0; self.target_triple=target_triple; self.gpu_enabled=gpu_enabled; self.gpu_directory=gpu_directory; self.structs={'rgba':[('r', FloatType(-1)),('g', FloatType(-1)),('b', FloatType(-1)),('a', FloatType(-1))]}

    def kernel_path(self, kernel_id):
        return self.string(f'{self.gpu_directory}/jpl_kernel_{kernel_id}.spv')
    def typ(self, t):
        if isinstance(t, IntType): return 'i64'
        if isinstance(t, FloatType): return 'double'
        if isinstance(t, BoolType): return 'i1'
        if isinstance(t, VoidType): return 'void'
        if isinstance(t, StructType): return f'%struct.{t.name}'
        if isinstance(t, ArrayType):
            return '{' + ', '.join(['i64'] * t.rank + ['ptr']) + '}'
        raise LLVMBackendError(f'unsupported CPU type: {type(t).__name__}')
    def showtyp(self, t):
        if isinstance(t, VoidType): return '(VoidType)'
        if isinstance(t, IntType): return '(IntType)'
        if isinstance(t, FloatType): return '(FloatType)'
        if isinstance(t, BoolType): return '(BoolType)'
        if isinstance(t, ArrayType): return f'(ArrayType {self.showtyp(t.element_type)} {t.rank})'
        if isinstance(t, StructType):
            fields = self.structs.get(t.name)
            if fields is None: raise LLVMBackendError(f'unknown struct type: {t.name}')
            return '(TupleType ' + ' '.join(self.showtyp(field_type) for _, field_type in fields) + ')'
        raise LLVMBackendError(f'cannot show {type(t).__name__}')
    def string(self, text):
        raw=text.encode()+b'\0'; n=f'@.str.{self.g}'; self.g+=1
        data=''.join(chr(x) if 32<=x<127 and x not in (34,92) else f'\\{x:02X}' for x in raw)
        self.globals.append(f'{n} = private unnamed_addr constant [{len(raw)} x i8] c"{data}"')
        return n,len(raw)
    def program(self, program):
        for cmd in program.commands:
            if isinstance(cmd, StructCmd): self.structs[cmd.name]=cmd.fields
        for cmd in program.commands:
            if isinstance(cmd,FnCmd): self.function(cmd.name,cmd.params,cmd.return_type,cmd.body)
        self.function('jpl_main_impl',[],None,[x for x in program.commands
                                                if not isinstance(x,(FnCmd,StructCmd))], True)
        shutdown = '  call void @jpl_gpu_shutdown()\n' if self.gpu_enabled else ''
        self.functions.append('''define void @jpl_main(i64 %count, ptr %data) {
entry:
  %part = insertvalue {i64, ptr} poison, i64 %count, 0
  %compact = insertvalue {i64, ptr} %part, ptr %data, 1
  call void @jpl_main_impl({i64, ptr} %compact)
''' + shutdown + '''
  ret void
}''')
        structs=[f'%struct.{name} = type {{' + ', '.join(self.typ(field_type) for _,field_type in fields) + '}' for name,fields in self.structs.items()]
        math=['sqrt','exp','sin','cos','tan','asin','acos','atan','log']
        gpu_declarations=(['declare ptr @jpl_gpu_dispatch_i64_file(ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_i64_unary_file(ptr, i32, ptr, i64)',
                           'declare ptr @jpl_gpu_dispatch_f64_file(ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_f64_unary_file(ptr, i32, ptr, i64)',
                           'declare ptr @jpl_gpu_dispatch_i64_multi_file(ptr, i32, ptr, ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_f64_multi_file(ptr, i32, ptr, ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_i64_multi_dims_file(ptr, i32, ptr, ptr, i32, ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_f64_multi_dims_file(ptr, i32, ptr, ptr, i32, ptr, i32)',
                           'declare ptr @jpl_gpu_dispatch_rgba_multi_dims_file(ptr, i32, ptr, ptr, i32, ptr, i32)',
                           'declare void @jpl_gpu_retain(ptr)',
                           'declare void @jpl_gpu_release(ptr)',
                           'declare void @jpl_gpu_shutdown()']
                          if self.gpu_enabled else [])
        pre=[f'target triple = "{self.target_triple}"',*structs,'declare void @fail_assertion(ptr)','declare ptr @jpl_alloc(i64)','declare void @jpl_retain(ptr)','declare void @jpl_release(ptr)',*gpu_declarations,'declare void @show(ptr, ptr)','declare void @print(ptr)','declare double @get_time()','declare void @print_time(double)','declare void @read_image_parts(ptr, ptr, ptr, ptr)','declare void @write_image_parts(i64, i64, ptr, ptr)',*(f'declare double @{name}(double)' for name in math),'declare double @pow(double, double)','declare double @atan2(double, double)','declare i64 @to_int(double)','declare double @to_float(i64)','']
        return '\n'.join(pre+self.globals+['']+self.functions)+'\n'
    def function(self,name,params,result,body,main=False):
        f=_Function(self,name,params,result,main)
        for stmt in body: f.stmt(stmt)
        if main:
            f.release_owned_arrays()
            f.emit('ret void')
        elif not f.returned:
            if isinstance(result, VoidType):
                f.release_owned_arrays()
                f.emit('ret void')
            else: raise LLVMBackendError(f"function '{name}' has no return")
        self.functions.append(f.render())

class _Function:
    def __init__(self,b,name,params,result,main):
        self.b=b; self.lines=['entry:']; self.val={}; self.n=0; self.bn=0; self.returned=False; self.owned_arrays=[]
        if main:
            self.head=f'define void @{name}({{i64, ptr}} %args)'; self.emit('%argnum = extractvalue {i64, ptr} %args, 0'); self.val['argnum']=('i64','%argnum'); self.val['args']=('{i64, ptr}','%args')
        else:
            p=[]
            for x in params:
                t=b.typ(x.type); v='%arg_'+x.lvalue.name; p.append(t+' '+v); self.val[x.lvalue.name]=(t,v)
                if isinstance(x.lvalue, ArrayLValue):
                    for index, dimension_name in enumerate(x.lvalue.dims):
                        dimension=self.tmp(); self.emit(f'{dimension} = extractvalue {t} {v}, {index}'); self.val[dimension_name]=('i64',dimension)
            self.head=f'define {b.typ(result)} @{name}({", ".join(p)})'
    def tmp(self): v=f'%v{self.n}'; self.n+=1; return v
    def block(self,x): v=f'{x}{self.bn}'; self.bn+=1; return v
    def emit(self,x): self.lines.append('  '+x)
    def strptr(self,text):
        n,l=self.b.string(text); v=self.tmp(); self.emit(f'{v} = getelementptr inbounds [{l} x i8], ptr {n}, i64 0, i64 0'); return v
    def strptr_placeholder(self,name,length):
        value=self.tmp(); self.emit(f'{value} = getelementptr inbounds [{length} x i8], ptr {name}, i64 0, i64 0'); return value
    def allocation_bytes(self, count, element_type):
        """Return an i64 byte count using LLVM's target ABI layout.

        Arrays store values consecutively.  Asking LLVM for the distance
        between two hypothetical elements keeps structures, nested array
        descriptors, padding, and future target triples correct without
        duplicating the platform data layout in Python.
        """
        end = self.tmp()
        self.emit(f'{end} = getelementptr {element_type}, ptr null, i64 1')
        stride = self.tmp()
        self.emit(f'{stride} = ptrtoint ptr {end} to i64')
        total = self.tmp()
        self.emit(f'{total} = mul i64 {count}, {stride}')
        return total
    def array_data(self, typ, value):
        data=self.tmp()
        # Array descriptors always store the backing pointer in their last field.
        rank=typ.count('i64')
        self.emit(f'{data} = extractvalue {typ} {value}, {rank}')
        return data
    def release_owned_arrays(self, except_name=None):
        for name,data,gpu in self.owned_arrays:
            if name != except_name:
                # A dispatch can decline after code generation (unsupported
                # device, feature, or a non-resident input), in which case the
                # exact same descriptor contains a CPU arena allocation.  Both
                # release routines deliberately ignore foreign pointers.
                self.emit(f'call void @jpl_release(ptr {data})')
                if self.b.gpu_enabled: self.emit(f'call void @jpl_gpu_release(ptr {data})')
        self.owned_arrays=[]
    def bind_owned_array(self, name, typ, value, borrowed, gpu=False):
        data=self.array_data(typ, value)
        if borrowed:
            self.emit(f'call void @jpl_retain(ptr {data})')
            if self.b.gpu_enabled: self.emit(f'call void @jpl_gpu_retain(ptr {data})')
        self.owned_arrays.append((name, data, gpu))
    def borrowed_array_expr(self, x):
        return isinstance(x, (VarExpr, DotExpr, ArrayIndexExpr))
    def array_contains_array(self, typ):
        """Whether releasing the outer buffer would require recursive cleanup."""
        if isinstance(typ, ArrayType): return True
        if isinstance(typ, StructType):
            return any(self.array_contains_array(field_type)
                       for _, field_type in self.b.structs[typ.name])
        return False
    def release_temporary_array(self, expr, typ, value):
        """Drop a non-escaping, flat temporary passed as a call argument.

        Functions retain an array when returning an aliased parameter, so it
        is safe for the caller to release an argument after the call.  Nested
        aggregate destruction is not represented by jpl_release yet, hence
        deliberately leave those aggregates under their existing arena owner.
        """
        if (isinstance(expr.type, ArrayType) and
                not self.borrowed_array_expr(expr) and
                not self.array_contains_array(expr.type.element_type)):
            self.emit(f'call void @jpl_release(ptr {self.array_data(typ, value)})')
            if self.b.gpu_enabled:
                self.emit(f'call void @jpl_gpu_release(ptr {self.array_data(typ, value)})')
    def fail_guard(self,cond,message):
        ok=self.block('ok'); bad=self.block('fail'); self.emit(f'br i1 {cond}, label %{ok}, label %{bad}'); self.lines.append(bad+':'); self.emit(f'call void @fail_assertion(ptr {self.strptr(message)})'); self.emit('unreachable'); self.lines.append(ok+':'); return ok
    def current_block(self):
        return next((line[:-1] for line in reversed(self.lines) if line.endswith(':')), 'entry')
    def expr(self,x):
        if isinstance(x,IntExpr): return 'i64',str(x.value)
        if isinstance(x,FloatExpr): return 'double',x.value.hex()
        if isinstance(x,TrueExpr): return 'i1','true'
        if isinstance(x,FalseExpr): return 'i1','false'
        if isinstance(x,VoidExpr): return 'void',None
        if isinstance(x,VarExpr): return self.val[x.name]
        if isinstance(x,ArrayLiteralExpr):
            element_type=self.b.typ(x.type.element_type); count=len(x.elements)
            bytes=self.allocation_bytes(count, element_type)
            data=self.tmp(); self.emit(f'{data} = call ptr @jpl_alloc(i64 {bytes})')
            for index,element in enumerate(x.elements):
                _,value=self.expr(element); pointer=self.tmp(); self.emit(f'{pointer} = getelementptr {element_type}, ptr {data}, i64 {index}'); self.emit(f'store {element_type} {value}, ptr {pointer}')
            result_type=self.b.typ(x.type)
            aggregate=self.tmp(); self.emit(f'{aggregate} = insertvalue {result_type} poison, i64 {count}, 0'); result=self.tmp(); self.emit(f'{result} = insertvalue {result_type} {aggregate}, ptr {data}, 1'); return result_type,result
        if isinstance(x,StructLiteralExpr):
            result_type=self.b.typ(x.type); aggregate='poison'
            for index,field in enumerate(x.fields):
                field_type,value=self.expr(field); inserted=self.tmp(); self.emit(f'{inserted} = insertvalue {result_type} {aggregate}, {field_type} {value}, {index}'); aggregate=inserted
            return result_type,aggregate
        if isinstance(x,DotExpr):
            struct_type,value=self.expr(x.struct_expr); fields=self.b.structs[x.struct_expr.type.name]; index=next(index for index,(name,_) in enumerate(fields) if name == x.field); result=self.tmp(); field_type=self.b.typ(x.type); self.emit(f'{result} = extractvalue {struct_type} {value}, {index}'); return field_type,result
        if isinstance(x,UnopExpr):
            t,v=self.expr(x.operand); r=self.tmp()
            if x.op=='-': self.emit(f'{r} = {"sub i64 0" if t=="i64" else "fsub double 0.0"}, {v}')
            else: self.emit(f'{r} = xor i1 {v}, true')
            return t,r
        if isinstance(x,BinopExpr):
            t,a=self.expr(x.left)
            if x.op in ('&&','||'):
                left_exit=self.current_block(); right,end=self.block('logicalright'),self.block('logicalend')
                if x.op == '&&': self.emit(f'br i1 {a}, label %{right}, label %{end}')
                else: self.emit(f'br i1 {a}, label %{end}, label %{right}')
                self.lines.append(right+':'); _,b=self.expr(x.right); right_exit=self.current_block(); self.emit(f'br label %{end}')
                self.lines.append(end+':'); r=self.tmp(); initial='false' if x.op == '&&' else 'true'; self.emit(f'{r} = phi i1 [{initial}, %{left_exit}], [{b}, %{right_exit}]')
                return 'i1',r
            _,b=self.expr(x.right); r=self.tmp()
            if x.op in ('/','%') and t=='i64':
                c=self.tmp(); self.emit(f'{c} = icmp ne i64 {b}, 0'); self.fail_guard(c,'division by zero')
            if x.op in '+-*/%':
                io={'+':'add','-':'sub','*':'mul','/':'sdiv','%':'srem'}; fo={'+':'fadd','-':'fsub','*':'fmul','/':'fdiv','%':'frem'}; self.emit(f'{r} = {(io if t=="i64" else fo)[x.op]} {t} {a}, {b}'); return t,r
            m={'<':'slt','>':'sgt','<=':'sle','>=':'sge','==':'eq','!=':'ne'}[x.op]
            if t=='double': self.emit(f'{r} = fcmp { {"slt":"olt", "sgt":"ogt", "sle":"ole", "sge":"oge", "eq":"oeq", "ne":"one"}[m] } double {a}, {b}')
            else: self.emit(f'{r} = icmp {m} {t} {a}, {b}')
            return 'i1',r
        if isinstance(x,IfExpr):
            _,c=self.expr(x.condition); yes,no,yes_exit,no_exit,end=self.block('then'),self.block('else'),self.block('thenend'),self.block('elseend'),self.block('ifend'); self.emit(f'br i1 {c}, label %{yes}, label %{no}'); self.lines.append(yes+':'); t,a=self.expr(x.then_branch); self.emit(f'br label %{yes_exit}'); self.lines.append(yes_exit+':'); self.emit(f'br label %{end}'); self.lines.append(no+':'); _,d=self.expr(x.else_branch); self.emit(f'br label %{no_exit}'); self.lines.append(no_exit+':'); self.emit(f'br label %{end}'); self.lines.append(end+':')
            if t == 'void': return t,None
            r=self.tmp(); self.emit(f'{r} = phi {t} [{a}, %{yes_exit}], [{d}, %{no_exit}]'); return t,r
        if isinstance(x,ArrayLoopExpr):
            bounds=[]
            for binding in x.bindings:
                _,bound=self.expr(binding.bound); valid=self.tmp(); self.emit(f'{valid} = icmp sgt i64 {bound}, 0'); self.fail_guard(valid,'non-positive loop bound'); bounds.append(bound)
            count='1'
            for bound in bounds:
                product=self.tmp(); self.emit(f'{product} = mul i64 {count}, {bound}'); count=product
            element_type=self.b.typ(x.body.type); bytes=self.allocation_bytes(count, element_type)
            gpu = self.b.gpu_enabled and hasattr(x, 'gpu_kernel_id') and len(x.bindings) <= 4 and element_type in ('i64', 'double', '%struct.rgba')
            if gpu:
                path,path_length=self.b.kernel_path(x.gpu_kernel_id); path_ptr=self.strptr_placeholder(path, path_length); count32=self.tmp(); self.emit(f'{count32} = trunc i64 {count} to i32'); gpu_data=self.tmp(); input_names=getattr(x, 'gpu_input_names', [])
                dispatcher = 'i64' if element_type == 'i64' else ('f64' if element_type == 'double' else 'rgba')
                dimension_array_type=f'[{len(bounds)} x i64]'; dimensions=self.tmp(); self.emit(f'{dimensions} = alloca {dimension_array_type}')
                for dimension_index,bound in enumerate(bounds):
                    dimension_slot=self.tmp(); self.emit(f'{dimension_slot} = getelementptr {dimension_array_type}, ptr {dimensions}, i64 0, i64 {dimension_index}'); self.emit(f'store i64 {bound}, ptr {dimension_slot}')
                if input_names:
                    inputs=self.tmp(); counts=self.tmp(); input_array_type=f'[{len(input_names)} x ptr]'; count_array_type=f'[{len(input_names)} x i64]'; self.emit(f'{inputs} = alloca {input_array_type}'); self.emit(f'{counts} = alloca {count_array_type}')
                    for input_index,input_name in enumerate(input_names):
                        input_type,input_value=self.val[input_name]; input_count=self.tmp(); self.emit(f'{input_count} = extractvalue {input_type} {input_value}, 0'); input_data=self.tmp(); self.emit(f'{input_data} = extractvalue {input_type} {input_value}, {input_type.count("i64")}'); input_slot=self.tmp(); count_slot=self.tmp(); self.emit(f'{input_slot} = getelementptr {input_array_type}, ptr {inputs}, i64 0, i64 {input_index}'); self.emit(f'store ptr {input_data}, ptr {input_slot}'); self.emit(f'{count_slot} = getelementptr {count_array_type}, ptr {counts}, i64 0, i64 {input_index}'); self.emit(f'store i64 {input_count}, ptr {count_slot}')
                    self.emit(f'{gpu_data} = call ptr @jpl_gpu_dispatch_{dispatcher}_multi_dims_file(ptr {path_ptr}, i32 {count32}, ptr {inputs}, ptr {counts}, i32 {len(input_names)}, ptr {dimensions}, i32 {len(bounds)})')
                else: self.emit(f'{gpu_data} = call ptr @jpl_gpu_dispatch_{dispatcher}_multi_dims_file(ptr {path_ptr}, i32 {count32}, ptr null, ptr null, i32 0, ptr {dimensions}, i32 {len(bounds)})')
                launch_ok=self.tmp(); self.emit(f'{launch_ok} = icmp ne ptr {gpu_data}, null'); cpu_start,gpu_done,join=self.block('gpucpu'),self.block('gpudone'),self.block('gpujoin'); self.emit(f'br i1 {launch_ok}, label %{gpu_done}, label %{cpu_start}'); self.lines.append(cpu_start+':'); data=self.tmp(); self.emit(f'{data} = call ptr @jpl_alloc(i64 {bytes})'); start=cpu_start
            else: data=self.tmp(); self.emit(f'{data} = call ptr @jpl_alloc(i64 {bytes})'); start=next((line[:-1] for line in reversed(self.lines) if line.endswith(':')), 'entry')
            head,body,back,done=self.block('arrayhead'),self.block('arraybody'),self.block('arrayback'),self.block('arrayend'); next_value=self.tmp(); self.emit(f'br label %{head}'); self.lines.append(head+':'); index=self.tmp(); self.emit(f'{index} = phi i64 [0, %{start}], [{next_value}, %{back}]'); test=self.tmp(); self.emit(f'{test} = icmp slt i64 {index}, {count}'); self.emit(f'br i1 {test}, label %{body}, label %{done}'); self.lines.append(body+':')
            old={binding.name:self.val.get(binding.name) for binding in x.bindings}; remaining=index
            for binding,bound in reversed(list(zip(x.bindings,bounds))):
                variable=self.tmp(); self.emit(f'{variable} = srem i64 {remaining}, {bound}'); self.val[binding.name]=('i64',variable); quotient=self.tmp(); self.emit(f'{quotient} = sdiv i64 {remaining}, {bound}'); remaining=quotient
            _,value=self.expr(x.body); pointer=self.tmp(); self.emit(f'{pointer} = getelementptr {element_type}, ptr {data}, i64 {index}'); self.emit(f'store {element_type} {value}, ptr {pointer}'); self.emit(f'br label %{back}'); self.lines.append(back+':'); self.emit(f'{next_value} = add i64 {index}, 1'); self.emit(f'br label %{head}'); self.lines.append(done+':')
            if gpu: self.emit(f'br label %{join}'); self.lines.append(gpu_done+':'); self.emit(f'br label %{join}'); self.lines.append(join+':'); result_data=self.tmp(); self.emit(f'{result_data} = phi ptr [{data}, %{done}], [{gpu_data}, %{gpu_done}]')
            else: result_data=data
            for binding in x.bindings:
                if old[binding.name] is None: del self.val[binding.name]
                else: self.val[binding.name]=old[binding.name]
            result_type=self.b.typ(x.type); aggregate='poison'
            for position,bound in enumerate(bounds):
                inserted=self.tmp(); self.emit(f'{inserted} = insertvalue {result_type} {aggregate}, i64 {bound}, {position}'); aggregate=inserted
            result=self.tmp(); self.emit(f'{result} = insertvalue {result_type} {aggregate}, ptr {result_data}, {len(bounds)}'); return result_type,result
        if isinstance(x,SumLoopExpr):
            bounds=[]
            for binding in x.bindings:
                _,bound=self.expr(binding.bound); valid=self.tmp(); self.emit(f'{valid} = icmp sgt i64 {bound}, 0'); self.fail_guard(valid,'non-positive loop bound'); bounds.append(bound)
            count='1'
            for bound in bounds:
                product=self.tmp(); self.emit(f'{product} = mul i64 {count}, {bound}'); count=product
            value_type=self.b.typ(x.body.type)
            gpu = (self.b.gpu_enabled and hasattr(x, 'gpu_kernel_id') and
                   len(x.bindings) <= 4 and value_type in ('i64', 'double'))
            if gpu:
                path,path_length=self.b.kernel_path(x.gpu_kernel_id); path_ptr=self.strptr_placeholder(path, path_length)
                count32=self.tmp(); self.emit(f'{count32} = trunc i64 {count} to i32')
                dispatcher='i64' if value_type == 'i64' else 'f64'; input_names=getattr(x, 'gpu_input_names', [])
                dimension_array_type=f'[{len(bounds)} x i64]'; dimensions=self.tmp(); self.emit(f'{dimensions} = alloca {dimension_array_type}')
                for dimension_index,bound in enumerate(bounds):
                    dimension_slot=self.tmp(); self.emit(f'{dimension_slot} = getelementptr {dimension_array_type}, ptr {dimensions}, i64 0, i64 {dimension_index}'); self.emit(f'store i64 {bound}, ptr {dimension_slot}')
                if input_names:
                    inputs=self.tmp(); counts=self.tmp(); input_array_type=f'[{len(input_names)} x ptr]'; count_array_type=f'[{len(input_names)} x i64]'; self.emit(f'{inputs} = alloca {input_array_type}'); self.emit(f'{counts} = alloca {count_array_type}')
                    for input_index,input_name in enumerate(input_names):
                        input_type,input_value=self.val[input_name]; input_count=self.tmp(); self.emit(f'{input_count} = extractvalue {input_type} {input_value}, 0'); input_data=self.tmp(); self.emit(f'{input_data} = extractvalue {input_type} {input_value}, {input_type.count("i64")}'); input_slot=self.tmp(); count_slot=self.tmp(); self.emit(f'{input_slot} = getelementptr {input_array_type}, ptr {inputs}, i64 0, i64 {input_index}'); self.emit(f'store ptr {input_data}, ptr {input_slot}'); self.emit(f'{count_slot} = getelementptr {count_array_type}, ptr {counts}, i64 0, i64 {input_index}'); self.emit(f'store i64 {input_count}, ptr {count_slot}')
                    gpu_data=self.tmp(); self.emit(f'{gpu_data} = call ptr @jpl_gpu_dispatch_{dispatcher}_multi_dims_file(ptr {path_ptr}, i32 {count32}, ptr {inputs}, ptr {counts}, i32 {len(input_names)}, ptr {dimensions}, i32 {len(bounds)})')
                else:
                    gpu_data=self.tmp(); self.emit(f'{gpu_data} = call ptr @jpl_gpu_dispatch_{dispatcher}_multi_dims_file(ptr {path_ptr}, i32 {count32}, ptr null, ptr null, i32 0, ptr {dimensions}, i32 {len(bounds)})')
                gpu_ok=self.tmp(); self.emit(f'{gpu_ok} = icmp ne ptr {gpu_data}, null')
            start=next((line[:-1] for line in reversed(self.lines) if line.endswith(':')), 'entry')
            zero='0' if value_type == 'i64' else '0.0'
            head,body,back,done=self.block('sumhead'),self.block('sumbody'),self.block('sumback'),self.block('sumend'); next_index=self.tmp(); next_sum=self.tmp(); self.emit(f'br label %{head}'); self.lines.append(head+':'); index=self.tmp(); total=self.tmp(); self.emit(f'{index} = phi i64 [0, %{start}], [{next_index}, %{back}]'); self.emit(f'{total} = phi {value_type} [{zero}, %{start}], [{next_sum}, %{back}]'); test=self.tmp(); self.emit(f'{test} = icmp slt i64 {index}, {count}'); self.emit(f'br i1 {test}, label %{body}, label %{done}'); self.lines.append(body+':')
            old={binding.name:self.val.get(binding.name) for binding in x.bindings}; remaining=index
            if gpu:
                gpu_value,cpu_value,value_join=self.block('sumgpu'),self.block('sumcpu'),self.block('sumvalue')
                self.emit(f'br i1 {gpu_ok}, label %{gpu_value}, label %{cpu_value}')
                self.lines.append(gpu_value+':'); pointer=self.tmp(); self.emit(f'{pointer} = getelementptr {value_type}, ptr {gpu_data}, i64 {index}'); gpu_result=self.tmp(); self.emit(f'{gpu_result} = load {value_type}, ptr {pointer}'); self.emit(f'br label %{value_join}')
                self.lines.append(cpu_value+':')
            for binding,bound in reversed(list(zip(x.bindings,bounds))):
                variable=self.tmp(); self.emit(f'{variable} = srem i64 {remaining}, {bound}'); self.val[binding.name]=('i64',variable); quotient=self.tmp(); self.emit(f'{quotient} = sdiv i64 {remaining}, {bound}'); remaining=quotient
            _,cpu_result=self.expr(x.body)
            if gpu:
                cpu_exit=self.current_block(); self.emit(f'br label %{value_join}'); self.lines.append(value_join+':'); value=self.tmp(); self.emit(f'{value} = phi {value_type} [{gpu_result}, %{gpu_value}], [{cpu_result}, %{cpu_exit}]')
            else: value=cpu_result
            self.emit(f'br label %{back}'); self.lines.append(back+':'); self.emit(f'{next_sum} = {"add" if value_type == "i64" else "fadd"} {value_type} {total}, {value}'); self.emit(f'{next_index} = add i64 {index}, 1'); self.emit(f'br label %{head}'); self.lines.append(done+':')
            if gpu: self.emit(f'call void @jpl_gpu_release(ptr {gpu_data})')
            for binding in x.bindings:
                if old[binding.name] is None: del self.val[binding.name]
                else: self.val[binding.name]=old[binding.name]
            return value_type,total
        if isinstance(x,ArrayIndexExpr):
            t,array=self.expr(x.array_expr); rank=x.array_expr.type.rank; flat='0'
            for dimension,index_expr in enumerate(x.indices):
                _,index=self.expr(index_expr); bound=self.tmp(); self.emit(f'{bound} = extractvalue {t} {array}, {dimension}'); nonnegative=self.tmp(); self.emit(f'{nonnegative} = icmp sge i64 {index}, 0'); self.fail_guard(nonnegative,'negative array index'); inside=self.tmp(); self.emit(f'{inside} = icmp slt i64 {index}, {bound}'); self.fail_guard(inside,'index too large')
                if dimension: multiplier=self.tmp(); self.emit(f'{multiplier} = extractvalue {t} {array}, {dimension}'); scaled=self.tmp(); self.emit(f'{scaled} = mul i64 {flat}, {multiplier}'); flat=self.tmp(); self.emit(f'{flat} = add i64 {scaled}, {index}')
                else: flat=index
            data=self.tmp(); self.emit(f'{data} = extractvalue {t} {array}, {rank}'); result_type=self.b.typ(x.type); pointer=self.tmp(); self.emit(f'{pointer} = getelementptr {result_type}, ptr {data}, i64 {flat}'); value=self.tmp(); self.emit(f'{value} = load {result_type}, ptr {pointer}'); return result_type,value
        if isinstance(x,CallExpr):
            args=[self.expr(a) for a in x.args]; t=self.b.typ(x.type)
            call=f'call {t} @{x.function_name}({", ".join(a+" "+v for a,v in args)})'
            if t == 'void':
                self.emit(call)
                for expr, value in zip(x.args, args): self.release_temporary_array(expr, *value)
                return t,None
            r=self.tmp(); self.emit(f'{r} = {call}')
            for expr, value in zip(x.args, args): self.release_temporary_array(expr, *value)
            return t,r
        raise LLVMBackendError(f'unsupported CPU expression: {type(x).__name__}')
    def stmt(self,x):
        if isinstance(x, StructCmd):
            # Struct declarations are collected before function lowering and
            # become LLVM type declarations; they have no runtime effect.
            return
        if isinstance(x, ReadCmd):
            filename=self.strptr(x.filename.strip('"')); result_type='{i64, i64, ptr}'
            result_ptr=self.tmp(); self.emit(f'{result_ptr} = alloca {result_type}')
            height_ptr=self.tmp(); width_ptr=self.tmp(); data_ptr=self.tmp()
            self.emit(f'{height_ptr} = getelementptr {result_type}, ptr {result_ptr}, i64 0, i32 0')
            self.emit(f'{width_ptr} = getelementptr {result_type}, ptr {result_ptr}, i64 0, i32 1')
            self.emit(f'{data_ptr} = getelementptr {result_type}, ptr {result_ptr}, i64 0, i32 2')
            self.emit(f'call void @read_image_parts(ptr {height_ptr}, ptr {width_ptr}, ptr {data_ptr}, ptr {filename})')
            value=self.tmp(); self.emit(f'{value} = load {result_type}, ptr {result_ptr}'); self.val[x.argument.name]=(result_type,value)
            # Image storage is allocated by jpl_alloc, so it participates in
            # ordinary JPL ownership and is released at function exit.
            self.bind_owned_array(x.argument.name, result_type, value, False)
            if isinstance(x.argument, ArrayLValue):
                for index,name in enumerate(x.argument.dims):
                    dimension=self.tmp(); self.emit(f'{dimension} = extractvalue {{i64, i64, ptr}} {value}, {index}'); self.val[name]=('i64',dimension)
            return
        if isinstance(x, WriteCmd):
            typ,value=self.expr(x.expr); filename=self.strptr(x.filename.strip('"'))
            height=self.tmp(); width=self.tmp(); data=self.tmp()
            self.emit(f'{height} = extractvalue {typ} {value}, 0')
            self.emit(f'{width} = extractvalue {typ} {value}, 1')
            self.emit(f'{data} = extractvalue {typ} {value}, 2')
            # Avoid a target-specific C aggregate-by-value ABI boundary.
            self.emit(f'call void @write_image_parts(i64 {height}, i64 {width}, ptr {data}, ptr {filename})')
            return
        if isinstance(x, TimeCmd):
            before=self.tmp(); self.emit(f'{before} = call double @get_time()'); self.stmt(x.command); after=self.tmp(); self.emit(f'{after} = call double @get_time()'); elapsed=self.tmp(); self.emit(f'{elapsed} = fsub double {after}, {before}'); self.emit(f'call void @print_time(double {elapsed})'); return
        if isinstance(x,(LetCmd,LetStmt)):
            value=self.expr(x.expr); self.val[x.lvalue.name]=value
            if isinstance(x.expr.type, ArrayType):
                gpu_result = (self.b.gpu_enabled and isinstance(x.expr, ArrayLoopExpr)
                              and hasattr(x.expr, 'gpu_kernel_id'))
                self.bind_owned_array(x.lvalue.name, value[0], value[1],
                                      self.borrowed_array_expr(x.expr), gpu_result)
            if isinstance(x.lvalue, ArrayLValue):
                for index,name in enumerate(x.lvalue.dims):
                    dimension=self.tmp(); self.emit(f'{dimension} = extractvalue {value[0]} {value[1]}, {index}'); self.val[name]=('i64',dimension)
            return
        if isinstance(x,(AssertCmd,AssertStmt)):
            _,v=self.expr(x.expr); self.fail_guard(v,x.message.strip('"')); return
        if isinstance(x,ShowCmd):
            t,v=self.expr(x.expr)
            if t == 'void': self.emit(f'call void @show(ptr {self.strptr(self.b.showtyp(x.expr.type))}, ptr null)'); return
            p=self.tmp(); self.emit(f'{p} = alloca {t}'); self.emit(f'store {t} {v}, ptr {p}'); self.emit(f'call void @show(ptr {self.strptr(self.b.showtyp(x.expr.type))}, ptr {p})'); return
        if isinstance(x,PrintCmd): self.emit(f'call void @print(ptr {self.strptr(x.message.strip(chr(34)))})'); return
        if isinstance(x,ReturnStmt):
            t,v=self.expr(x.expr)
            if t == 'void': self.release_owned_arrays(); self.emit('ret void')
            elif isinstance(x.expr.type, ArrayType):
                data=self.array_data(t, v)
                returned_name=x.expr.name if isinstance(x.expr, VarExpr) else None
                owns_binding=any(name == returned_name for name,_,_ in self.owned_arrays)
                if not owns_binding: self.emit(f'call void @jpl_retain(ptr {data})')
                self.release_owned_arrays(except_name=returned_name if owns_binding else None)
                self.emit(f'ret {t} {v}')
            else: self.release_owned_arrays(); self.emit(f'ret {t} {v}')
            self.returned=True; return
        raise LLVMBackendError(f'unsupported CPU command: {type(x).__name__}')
    def render(self): return '\n'.join([self.head+' {']+self.lines+['}'])
