from enum import Enum


class Type(Enum):
    ARRAY = 0  
    ASSERT = 1  
    BOOL = 2  
    COLON = 3  
    COMMA = 4  
    DOT = 5  
    ELSE = 6  
    END_OF_FILE = 7  
    EQUALS = 8  
    FALSE = 9  
    FLOAT = 10  
    FLOATVAL = 11  
    FN = 12  
    IF = 13  
    IMAGE = 14  
    INT = 15  
    INTVAL = 16  
    LCURLY = 17  
    LET = 18  
    LPAREN = 19  
    LSQUARE = 20  
    NEWLINE = 21  
    OP = 22  
    PRINT = 23  
    RCURLY = 24  
    READ = 25  
    RETURN = 26  
    RPAREN = 27  
    RSQUARE = 28  
    SHOW = 29  
    STRING = 30  
    STRUCT = 31  
    SUM = 32  
    THEN = 33  
    TIME = 34  
    TO = 35  
    TRUE = 36  
    VARIABLE = 37  
    VOID = 38  
    WRITE = 39
    INVALID_CHAR = 40
    UNTERMINATED_EXPRESSION = 41
