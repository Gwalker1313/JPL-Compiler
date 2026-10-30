from dataclasses import dataclass, field
from ast_nodes.base import Node
from ast_nodes.expressions import Expr
from ast_nodes.lvalues import Argument as LValue

@dataclass
class Stmt(Node):
    loc: int

@dataclass
class LetStmt(Stmt):
    lvalue: LValue
    expr: Expr
@dataclass
class AssertStmt(Stmt):
    expr: Expr
    message: str
@dataclass
class ReturnStmt(Stmt):
    expr: Expr