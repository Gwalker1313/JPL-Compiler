from enum import Enum


class Type(Enum):
    MALFORMED_FLOAT = 0
    INVALID_CHAR = 1
    UNTERMINATED_STRING = 2
    UNTERMINATED_COMMENT = 3
    NEWLINE_IN_STRING = 4
