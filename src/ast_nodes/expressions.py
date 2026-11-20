from dataclasses import dataclass, field
from ast_nodes.base import Node, sexp
from ast_nodes.types import TypeNode

@dataclass
class Expr(Node):
    type: TypeNode = field(default=None, init=False)

# Literals
@dataclass
class IntExpr(Expr):
    value: int
@dataclass
class FloatExpr(Expr):
    value: float
    def __str__(self):
            parts = [type(self).__name__, sexp(self.type), str(int(self.value))]
            return "(" + " ".join(p for p in parts if p) + ")"
@dataclass
class TrueExpr(Expr): pass
@dataclass
class FalseExpr(Expr): pass
@dataclass
class VoidExpr(Expr): pass
@dataclass
class VarExpr(Expr):
    name: str

# Constructors
@dataclass
class StructLiteralExpr(Expr):
    struct_name: str
    fields: list[Expr]
    def __str__(self):
        parts = ["StructLiteralExpr", self.struct_name, sexp(self.fields)]
        return "(" + " ".join(p for p in parts if p) + ")"
@dataclass
class ArrayLiteralExpr(Expr):
    elements: list[Expr]

# Unary / binary
@dataclass
class UnopExpr(Expr):
    op: str          # '-' or '!'
    operand: Expr
@dataclass
class BinopExpr(Expr):
    left: Expr
    op: str          # '+','-','*','/','%','<','>','<=','>=','==','!=','&&','||'
    right: Expr

# Postfix (highest precedence)
@dataclass
class DotExpr(Expr):
    struct_expr: Expr
    field: str
@dataclass
class ArrayIndexExpr(Expr):
    array_expr: Expr
    indices: list[Expr]

# Control-flow / looping expressions
@dataclass
class IfExpr(Expr):
    condition: Expr
    then_branch: Expr
    else_branch: Expr
@dataclass
class LoopBinding(Node):
    name: str
    bound: Expr
    def __str__(self):
        return f"{self.name} {self.bound}"
@dataclass
class ArrayLoopExpr(Expr):
    bindings: list[LoopBinding]
    body: Expr
@dataclass
class SumLoopExpr(Expr):
    bindings: list[LoopBinding]
    body: Expr

# Calls
@dataclass
class CallExpr(Expr):
    function_name: str
    args: list[Expr]