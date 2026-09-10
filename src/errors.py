from errortype import Type

class Error:
    """
    Represents an error encountered during the compilation process.
    """
    def __init__(self, name, substring, type, loc, line):
        self.name = name
        self.substring = substring
        self.type = type
        self.loc = loc
        self.line = line

def lexical_error(errors):
    """
    Handles lexical errors in a given program by
    printing an error message respective
    to the error type and exiting the program.
    """
    error_string = ""
    for error in errors:
        header = f"{error.name}:{error.line}:{error.loc}: \33[91merror\33[0m: {Type(error.type).name}"
        program_line = f"{error.line} |     \33[35m{error.substring}\33[0m{"\33[38;5;208m\\n\33[0m" if Type(error.type) == Type.NEWLINE_IN_STRING else ""}"
        error_highlight = " " * (len(str(error.line)) + 1) + "|    " + " " * error.loc + "\33[92m^\33[0m"
        error_string += f"{header}\n{program_line}\n{error_highlight}\n"
    error_message = "Compilation failed: Invalid character in input"
    print(f"{error_string}{error_message}", flush=True)
    exit(1)
