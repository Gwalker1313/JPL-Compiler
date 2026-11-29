"""Direct LLVM IR lowering for the scalar JPL execution subset."""
from ast_nodes import (AssertCmd, AssertStmt, BinopExpr, BoolType, CallExpr,
    FalseExpr, FloatExpr, FloatType, FnCmd, IfExpr, IntExpr, IntType, LetCmd,
    LetStmt, PrintCmd, ReturnStmt, ShowCmd, TrueExpr, UnopExpr, VarExpr)

class LLVMBackendError(Exception): pass

class LLVMBackend:
    def __init__(self): self.globals=[]; self.functions=[]; self.g=0
    def typ(self, t):
        if isinstance(t, IntType): return 'i64'
        if isinstance(t, FloatType): return 'double'
        if isinstance(t, BoolType): return 'i1'
        raise LLVMBackendError(f'unsupported CPU type: {type(t).__name__}')
    def showtyp(self, t):
        return '(IntType)' if isinstance(t,IntType) else '(FloatType)' if isinstance(t,FloatType) else '(BoolType)' if isinstance(t,BoolType) else None
    def string(self, text):
        raw=text.encode()+b'\0'; n=f'@.str.{self.g}'; self.g+=1
        data=''.join(chr(x) if 32<=x<127 and x not in (34,92) else f'\\{x:02X}' for x in raw)
        self.globals.append(f'{n} = private unnamed_addr constant [{len(raw)} x i8] c"{data}"')
        return n,len(raw)
    def program(self, program):
        for cmd in program.commands:
            if isinstance(cmd,FnCmd): self.function(cmd.name,cmd.params,cmd.return_type,cmd.body)
        self.function('jpl_main',[],None,[x for x in program.commands if not isinstance(x,FnCmd)], True)
        pre=['target triple = "x86_64-apple-macosx14.0.0"','declare void @fail_assertion(ptr)','declare void @show(ptr, ptr)','declare void @print(ptr)','declare i64 @to_int(double)','declare double @to_float(i64)','']
        return '\n'.join(pre+self.globals+['']+self.functions)+'\n'
    def function(self,name,params,result,body,main=False):
        f=_Function(self,name,params,result,main)
        for stmt in body: f.stmt(stmt)
        if main: f.emit('ret void')
        elif not f.returned: raise LLVMBackendError(f"function '{name}' has no return")
        self.functions.append(f.render())

class _Function:
    def __init__(self,b,name,params,result,main):
        self.b=b; self.lines=['entry:']; self.val={}; self.n=0; self.bn=0; self.returned=False
        if main:
            self.head='define void @jpl_main({i64, ptr} %args)'; self.emit('%argnum = extractvalue {i64, ptr} %args, 0'); self.val['argnum']=('i64','%argnum')
        else:
            p=[]
            for x in params:
                t=b.typ(x.type); v='%arg_'+x.lvalue.name; p.append(t+' '+v); self.val[x.lvalue.name]=(t,v)
            self.head=f'define {b.typ(result)} @{name}({", ".join(p)})'
    def tmp(self): v=f'%v{self.n}'; self.n+=1; return v
    def block(self,x): v=f'{x}{self.bn}'; self.bn+=1; return v
    def emit(self,x): self.lines.append('  '+x)
    def strptr(self,text):
        n,l=self.b.string(text); v=self.tmp(); self.emit(f'{v} = getelementptr inbounds [{l} x i8], ptr {n}, i64 0, i64 0'); return v
    def fail_guard(self,cond,message):
        ok=self.block('ok'); bad=self.block('fail'); self.emit(f'br i1 {cond}, label %{ok}, label %{bad}'); self.lines.append(bad+':'); self.emit(f'call void @fail_assertion(ptr {self.strptr(message)})'); self.emit('unreachable'); self.lines.append(ok+':')
    def expr(self,x):
        if isinstance(x,IntExpr): return 'i64',str(x.value)
        if isinstance(x,FloatExpr): return 'double',x.value.hex()
        if isinstance(x,TrueExpr): return 'i1','true'
        if isinstance(x,FalseExpr): return 'i1','false'
        if isinstance(x,VarExpr): return self.val[x.name]
        if isinstance(x,UnopExpr):
            t,v=self.expr(x.operand); r=self.tmp()
            if x.op=='-': self.emit(f'{r} = {"sub i64 0" if t=="i64" else "fsub double 0.0"}, {v}')
            else: self.emit(f'{r} = xor i1 {v}, true')
            return t,r
        if isinstance(x,BinopExpr):
            t,a=self.expr(x.left); _,b=self.expr(x.right); r=self.tmp()
            if x.op in ('/','%') and t=='i64':
                c=self.tmp(); self.emit(f'{c} = icmp ne i64 {b}, 0'); self.fail_guard(c,'division by zero')
            if x.op in '+-*/%':
                io={'+':'add','-':'sub','*':'mul','/':'sdiv','%':'srem'}; fo={'+':'fadd','-':'fsub','*':'fmul','/':'fdiv','%':'frem'}; self.emit(f'{r} = {(io if t=="i64" else fo)[x.op]} {t} {a}, {b}'); return t,r
            if x.op in ('&&','||'): self.emit(f'{r} = {"and" if x.op=="&&" else "or"} i1 {a}, {b}'); return 'i1',r
            m={'<':'slt','>':'sgt','<=':'sle','>=':'sge','==':'eq','!=':'ne'}[x.op]
            if t=='double': self.emit(f'{r} = fcmp o{m} double {a}, {b}')
            else: self.emit(f'{r} = icmp {m} {t} {a}, {b}')
            return 'i1',r
        if isinstance(x,IfExpr):
            _,c=self.expr(x.condition); yes,no,end=self.block('then'),self.block('else'),self.block('ifend'); self.emit(f'br i1 {c}, label %{yes}, label %{no}'); self.lines.append(yes+':'); t,a=self.expr(x.then_branch); self.emit(f'br label %{end}'); self.lines.append(no+':'); _,d=self.expr(x.else_branch); self.emit(f'br label %{end}'); self.lines.append(end+':'); r=self.tmp(); self.emit(f'{r} = phi {t} [{a}, %{yes}], [{d}, %{no}]'); return t,r
        if isinstance(x,CallExpr):
            args=[self.expr(a) for a in x.args]; t=self.b.typ(x.type); r=self.tmp(); self.emit(f'{r} = call {t} @{x.function_name}({", ".join(a+" "+v for a,v in args)})'); return t,r
        raise LLVMBackendError(f'unsupported CPU expression: {type(x).__name__}')
    def stmt(self,x):
        if isinstance(x,(LetCmd,LetStmt)): self.val[x.lvalue.name]=self.expr(x.expr); return
        if isinstance(x,(AssertCmd,AssertStmt)):
            _,v=self.expr(x.expr); self.fail_guard(v,x.message.strip('"')); return
        if isinstance(x,ShowCmd):
            t,v=self.expr(x.expr); p=self.tmp(); self.emit(f'{p} = alloca {t}'); self.emit(f'store {t} {v}, ptr {p}'); self.emit(f'call void @show(ptr {self.strptr(self.b.showtyp(x.expr.type))}, ptr {p})'); return
        if isinstance(x,PrintCmd): self.emit(f'call void @print(ptr {self.strptr(x.message.strip(chr(34)))})'); return
        if isinstance(x,ReturnStmt): t,v=self.expr(x.expr); self.emit(f'ret {t} {v}'); self.returned=True; return
        raise LLVMBackendError(f'unsupported CPU command: {type(x).__name__}')
    def render(self): return '\n'.join([self.head+' {']+self.lines+['}'])
