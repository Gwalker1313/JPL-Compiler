from dataclasses import dataclass
from ast_nodes.base import Node

@dataclass
class TypeNode(Node):
    loc: int

@dataclass
class IntType(TypeNode): pass
@dataclass
class BoolType(TypeNode): pass
@dataclass
class FloatType(TypeNode): pass
@dataclass
class VoidType(TypeNode): pass
@dataclass
class StructType(TypeNode):
    name: str  # refers to a <variable> introduced by a struct command

@dataclass
class ArrayType(TypeNode):
    element_type: TypeNode
    rank: int  # number of commas + 1, from int[,,,]

@dataclass
class StructType(TypeNode):
    name: str  # refers to a <variable> introduced by a struct command