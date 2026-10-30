from dataclasses import dataclass
from ast_nodes.base import Node
from ast_nodes.types import TypeNode

@dataclass
class LValue(Node):
    loc: int

@dataclass
class VarLValue(LValue):
    name: str

@dataclass
class ArrayLValue(LValue):
    name: str
    dims: list[str]  # the bound dimension variables, e.g. [H, W]

@dataclass
class Binding(Node):
    lvalue: LValue
    type: TypeNode
    def __str__(self):
        return f"{self.lvalue} {self.type}"