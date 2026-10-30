from dataclasses import dataclass
from ast_nodes.base import Node
from ast_nodes.expressions import Expr
from ast_nodes.lvalues import Argument, LValue, Binding
from ast_nodes.types import TypeNode
from ast_nodes.statements import Stmt

@dataclass
class Command(Node):
    loc: int

@dataclass
class ReadImageCmd(Command):
    filename: str
    argument: Argument
@dataclass
class WriteImageCmd(Command):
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