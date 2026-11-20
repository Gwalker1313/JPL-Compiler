from ast_nodes import IntType, BoolType, FloatType, VoidType, StructType, ArrayType
from environment import Variable, Function, Struct

# Shared type objects. Source positions are never part of type equality, so
# the same object can stand for "int" everywhere, and its loc is meaningless.
INT = IntType(loc=-1)
BOOL = BoolType(loc=-1)
FLOAT = FloatType(loc=-1)
VOID = VoidType(loc=-1)

# The type of an image: the built-in struct `rgba`, as a rank-2 array.
RGBA = StructType(loc=-1, name="rgba")
RGBA_IMAGE = ArrayType(loc=-1, element_type=RGBA, rank=2)

FLOAT_TO_FLOAT = ("sqrt", "exp", "sin", "cos", "tan", "asin", "acos", "atan", "log")
TWO_FLOATS_TO_FLOAT = ("pow", "atan2")

def install_builtins(env):
    """
    Binds everything a JPL program can use without defining it: the math
    functions, the conversions between int and float, the `rgba` struct, and
    the global `args` and `argnum` variables.
    """
    for name in FLOAT_TO_FLOAT:
        env.bind(name, Function([FLOAT], FLOAT))
    for name in TWO_FLOATS_TO_FLOAT:
        env.bind(name, Function([FLOAT, FLOAT], FLOAT))
    env.bind("to_float", Function([INT], FLOAT))
    env.bind("to_int", Function([FLOAT], INT))

    env.bind("rgba", Struct({"r": FLOAT, "g": FLOAT, "b": FLOAT, "a": FLOAT}))

    env.bind("args", Variable(ArrayType(loc=-1, element_type=INT, rank=1)))
    env.bind("argnum", Variable(INT))
