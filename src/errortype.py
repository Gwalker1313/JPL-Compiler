from enum import Enum


class Type(Enum):

    # ------------------------------- Lexer errors -------------------------------

    MALFORMED_FLOAT = 0
    INVALID_CHAR = 1
    UNTERMINATED_STRING = 2
    UNTERMINATED_COMMENT = 3
    NEWLINE_IN_STRING = 4
    MALFORMED_VARIABLE = 5
    BAD_NEWLINE_ESCAPE = 6
    BAD_SYNTAX = 7

    # ------------------------------- Parser errors ------------------------------

    UNEXPECTED_TOKEN = 8
    EXPECTED_VARIABLE = 9
    EXPECTED_EQUALS = 10
    EXPECTED_EXPRESSION = 11
    EXPECTED_NEWLINE = 12
    EXPECTED_CLOSING_TOKEN = 13
    EXPECTED_STRING = 14
    EXPECTED_KEYWORD = 15
    EXPECTED_LPAREN = 16
    EXPECTED_RPAREN = 17
    EXPECTED_LBRACKET = 18
    EXPECTED_RBRACKET = 19
    EXPECTED_LCURLY = 20
    EXPECTED_RCURLY = 21
    EXPECTED_COMMA = 22
    EXPECTED_COLON = 23
    MALFORMED_INTEGER = 24
    EXPECTED_TYPE = 25

     # ---------------------------- Type-checker errors ---------------------------

    # Names
    UNDEFINED_NAME = 26              # a name that is not bound (or a struct type that does not exist)
    REDEFINED_NAME = 27              # JPL has no shadowing, so any name already visible
    NOT_A_VARIABLE = 28              # a function or struct name used as a value
    NOT_A_FUNCTION = 29              # a call to something that is not a function
    NOT_A_STRUCT_TYPE = 30           # a name used as a struct or type that is not a struct

    # Operators and conditions
    MIXED_OPERAND_TYPES = 31         # the two operands of a binary operator differ
    INVALID_OPERAND_TYPE = 32        # the operator does not accept this type
    EXPECTED_BOOL = 33               # an assert or if condition that is not a bool
    EXPECTED_INT = 34                # an index or loop bound that is not an int
    BRANCH_TYPE_MISMATCH = 35        # the two branches of an if differ

    # Arrays
    NOT_AN_ARRAY = 36                # indexing, or binding dimensions of, a non-array
    RANK_MISMATCH = 37               # wrong number of indices or dimension names
    EMPTY_ARRAY_LITERAL = 38         # `[]` has no element type
    ARRAY_ELEMENT_MISMATCH = 39      # elements of an array literal differ in type
    EMPTY_LOOP_BINDINGS = 40         # an array or sum loop with no bindings

    # Structs
    NOT_A_STRUCT_VALUE = 41          # field access on something that is not a struct
    NO_SUCH_FIELD = 42
    WRONG_FIELD_COUNT = 43           # a struct literal with too few or too many values
    FIELD_TYPE_MISMATCH = 44         # a struct literal value of the wrong type
    DUPLICATE_FIELD = 45             # the same field name twice in one struct

    # Functions and images
    WRONG_ARGUMENT_COUNT = 46
    ARGUMENT_TYPE_MISMATCH = 47
    RETURN_TYPE_MISMATCH = 48
    MISSING_RETURN = 49              # a function with a non-void type but no return
    EXPECTED_IMAGE = 50              # `write image` of something that is not an rgba[,]
    
