from dataclasses import dataclass
from ast_nodes.base import Node, sexp

@dataclass
class Expr(Node):
    loc: int

# Literals
@dataclass
class IntExpr(Expr):
    value: int
@dataclass
class FloatExpr(Expr):
    value: float
    def __str__(self):
            return f"({type(self).__name__} {int(self.value)})"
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