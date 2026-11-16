from errortype import Type
import re

# Keywords from the JPL language spec.md
KEYWORDS = {"array", "assert", "bool", "else", "false", "float", "fn",
            "if", "image", "int", "let", "print", "read", "return",
            "show", "struct", "sum", "then", "time", "to", "true",
            "void", "write"}

# ANSI color codes for syntax highlighting strings from the program
KEYWORD = "\33[38;5;170m"  # magenta/purple
STRING = "\33[38;5;114m"  # green
NUMBER = "\33[38;5;215m"  # orange
IDENT = "\33[38;5;255m"  # near-white
OPERATOR = "\33[38;5;81m"   # cyan
COMMENT = "\33[38;5;242m"  # gray
PUNCT = "\33[38;5;250m"
RESET = "\33[0m"

# Regex rules to identify tokens in the program string
_TOKEN_REGEX = re.compile(r"""
      (?P<COMMENT>    //[^\n]* | /\*.*?\*/                              )
    | (?P<STRING>     "[^"\n]*"?                                       )
    | (?P<NUMBER>     \d+\.\d* | \.\d+ | \d+                           )
    | (?P<DOT>        \.                                                )
    | (?P<WORD>       [A-Za-z][A-Za-z0-9_]*                            )
    | (?P<OPERATOR>   ==|!=|<=|>=|&&|\|\||[+\-*/%<>=!]                 )
    | (?P<PUNCT>      [:,\{\}\(\)\[\]]                                 )
    | (?P<NEWLINE>    \n                                                )
    | (?P<INVALID>    .                                                )
""", re.VERBOSE | re.DOTALL)

class Error:
    """
    Represents an error encountered during the compilation process.
    """
    def __init__(self, name, substring, type, loc, line):
        self.name = name # name of program where error occurred
        self.substring = substring # program line where error occurred
        self.type = type # error type
        self.loc = loc # index where error starts in program line
        self.line = line # line number where error occurred in program

def highlight_program(program_string):
    """
    Highlights the program string with ANSI color codes for
    syntax highlighting based on token types for frontend
    reporting of errors. Returns a highlighted string.
    """
    output = []
    for match in _TOKEN_REGEX.finditer(program_string):
        token_type = match.lastgroup
        token_value = match.group(token_type)
        if token_type == "COMMENT":
            output.append(COMMENT + token_value + RESET)
        elif token_type == "STRING":
            output.append(STRING + token_value + RESET)
        elif token_type == "NUMBER":
            output.append(NUMBER + token_value + RESET)
        elif token_type == "DOT":
            output.append(PUNCT + token_value + RESET)
        elif token_type == "WORD":
            if token_value in KEYWORDS:
                output.append(KEYWORD + token_value + RESET)
            else:
                output.append(IDENT + token_value + RESET)
        elif token_type == "OPERATOR":
            output.append(OPERATOR + token_value + RESET)
        elif token_type == "PUNCT":
            output.append(PUNCT + token_value + RESET)
        elif token_type == "NEWLINE":
            output.append(token_value)  # Preserve newlines without color
        elif token_type == "INVALID":
            output.append("\33[91m" + token_value + RESET)  # Red for invalid tokens
    return "".join(output)

def lexical_error(errors):
    """
    Handles lexical errors in a given program by
    printing an error message respective
    to the error type and exiting the program.
    """
    error_string = ""
    for error in errors:
        header = f"{error.name}:{error.line}:{error.loc}: \33[91merror\33[0m: {Type(error.type).name}"
        program_line = f"{error.line} |     {highlight_program(error.substring)}{"\33[91m\\n\33[0m" if Type(error.type) == Type.NEWLINE_IN_STRING else ""}"
        error_highlight = " " * (len(str(error.line)) + 1) + "|    " + " " * error.loc + "\33[92m^\33[0m"
        error_string += f"{header}\n{program_line}\n{error_highlight}\n"
    error_message = "Compilation failed: Invalid character in input"
    print(f"{error_string}{error_message}", flush=True)
    exit(1)

def parser_error(errors):
    """
    Handles parser errors in a given program by
    printing an error message respective
    to the error type and exiting the program.
    """
    error_string = ""
    for error in errors:
        header = f"{error.name}:{error.line}:{error.loc}: \33[91merror\33[0m: {Type(error.type).name}"
        program_line = f"{error.line} |     {highlight_program(error.substring)}{"\33[91m\\n\33[0m" if Type(error.type) == Type.NEWLINE_IN_STRING else ""}"
        error_highlight = " " * (len(str(error.line)) + 1) + "|    " + " " * error.loc + "\33[92m^\33[0m"
        error_string += f"{header}\n{program_line}\n{error_highlight}\n"
    error_message = "Compilation failed: Invalid syntax in input"
    print(f"{error_string}{error_message}", flush=True)
    exit(1)

def type_checker_error(errors):
    """
    Handles type-checker errors in a given program 
    by printing an error message respective
    to the error type and exiting the program.
    """
    error_string = ""
    for error in errors:
        header = f"{error.name}:{error.line}:{error.loc}: \33[91merror\33[0m: {Type(error.type).name}"
        program_line = f"{error.line} |     {highlight_program(error.substring)}{"\33[91m\\n\33[0m" if Type(error.type) == Type.NEWLINE_IN_STRING else ""}"
        error_highlight = " " * (len(str(error.line)) + 1) + "|    " + " " * error.loc + "\33[92m^\33[0m"
        error_string += f"{header}\n{program_line}\n{error_highlight}\n"
    error_message = "Compilation failed: Invalid syntax in input"
    print(f"{error_string}{error_message}", flush=True)
    exit(1)
