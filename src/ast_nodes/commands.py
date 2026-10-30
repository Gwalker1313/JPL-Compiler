from dataclasses import dataclass
from ast_nodes.base import Node, sexp
from ast_nodes.expressions import Expr
from ast_nodes.lvalues import LValue, Binding
from ast_nodes.types import TypeNode
from ast_nodes.statements import Stmt

@dataclass
class Command(Node):
    loc: int

@dataclass
class ReadCmd(Command):
    filename: str
    argument: LValue
@dataclass
class WriteCmd(Command):
    expr: Expr
    filename: str
@dataclass
class StructCmd(Command):
    name: str
    fields: list[tuple[str, TypeNode]]
@dataclass
class LetCmd(Command):
    lvalue: LValue
    expr: Expr
@dataclass
class AssertCmd(Command):
    expr: Expr
    message: str
@dataclass
class PrintCmd(Command):
    message: str
@dataclass
class ShowCmd(Command):
    expr: Expr
@dataclass
class TimeCmd(Command):
    command: Command   # wraps another command per `time <cmd>`
@dataclass
class FnCmd(Command):
    name: str
    params: list[Binding]
    return_type: TypeNode
    body: list[Stmt]
    def __str__(self):
        parts = ["FnCmd", self.name, f"(({sexp(self.params)}))",
                 str(self.return_type), sexp(self.body)]
        return "(" + " ".join(p for p in parts if p) + ")"