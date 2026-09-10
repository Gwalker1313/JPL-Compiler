from errortype import Type

def lexical_error(name=None, substring=None, type = None, loc=None, line=None):
    """
    Handles lexical errors in a given program by
    printing an error message respective
    to the error type and exiting the program.
    """
    if type == None:
        return
    else:
        header = f"{name}:{line}:{loc}: \33[91merror\33[0m: malformed {Type(type).name}"
        program_line = f"{line} |     {substring}"
        error_highlight = " " * (len(str(line)) + 1) + "|    " + " " * loc + "\33[91m^\33[0m"
        error_message = "Compilation failed: Invalid character in input"
        print(f"{header}\n{program_line}\n{error_highlight}\n{error_message}", flush=True)
    exit(1)
