from dataclasses import dataclass
from ast_nodes.base import Node
from ast_nodes.types import TypeNode

@dataclass
class Argument(Node):
    loc: int

@dataclass
class VarArgument(Argument):
    name: str

@dataclass
class ArrayArgument(Argument):
    name: str
    dims: list[str]  # the bound dimension variables, e.g. [H, W]

# Lvalue = Argument (spec says so directly) — either alias the type
# or just reuse Argument/VarArgument/ArrayArgument in commands.py directly.
LValue = Argument

@dataclass
class Binding:
    argument: Argument
    type: TypeNode