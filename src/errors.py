from errortype import Type

def lexical_error(substring=None, type = None, loc=None, line=None):
    """
    Handles lexical errors in a given program by
    printing an error message respective
    to the error type and exiting the program.
    """
    if type == None:
        return
    else:
        highlight = " " * (loc) + "^"
        print(f"ERROR: {Type(type).name} at line {line}, column {loc}:\n\"{substring}\"\n{highlight}\nCompilation failed: Invalid character in input", flush=True)
    exit(1)
