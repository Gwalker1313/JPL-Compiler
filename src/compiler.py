import sys
import gc
from source_file import SourceFile
from lexer import Lexer
from parser import Parser
from typechecker import TypeChecker

# Default recursion limit is 1000 and we can
# pretty easily go past that on accident.
sys.setrecursionlimit(10000)
# Garbage collection is by default ran at 700 
# objects for persistent programs, but we're a
# compiler so that's not applicable to us.
# Ref counted objects are still handled, but 
# cyclical stuff is now dealt with later).
gc.set_threshold(200_000, 20, 20)

def print_tokens(tokens):
    """
    Prints all tokens according to jpl 
    spec for the -l flag.
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for token in tokens:
            if token.type == "NEWLINE" or token.type == "END_OF_FILE":
                output += str(token.type) + "\n"
            else:
                output += str(token.type) + " '" + token.substring + "'\n"
        file.write(output)
    file.close()
    return output

def print_AST(ast):
    """
    Prints all nodes in an ast as 
    S-expressionsto jpl spec for the 
    -p flag.
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for node in ast.commands:
            output += str(node) + "\n"
        file.write(output)
    file.close()
    return output

def print_checked_AST(ast):
    """
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for node in ast.commands:
            output += str(node) + "\n"
        file.write(output)
    file.close()
    return output

def main():
    # Read from standard-in and sort args into flags or files, ignore first argument.
    args = sys.argv[1:]
    flags = set()
    files = []
    for arg in args:
        if arg.startswith("-"):
            flags.add(arg)
        else:
            files.append(arg)

    # Ensure that at least one file exists.
    if len(files) == 0:
        print("Compilation failed: No input files", flush=True)
        return
    try:
        with open(files[0], 'r', encoding="utf-8", errors="replace") as file:
            content = file.read()
    except FileNotFoundError:
        print("Compilation failed: No input files", flush=True)
        return

    source_program = SourceFile(files[0], content)
    lexer = Lexer(source_program.name)
    tokens = lexer.tokenize(source_program.text)
    if "-l" in flags:
        token_string = print_tokens(tokens)
        print(token_string + "Compilation succeeded: lexical analysis complete", flush=True)
        return
    parser = Parser(source_program)
    ast = parser.parse(tokens)
    if "-p" in flags:
        ast_string = print_AST(ast)
        print(ast_string + "Compilation succeeded: parsing complete", flush=True)
        return
    typechecker = TypeChecker(source_program)
    checked_ast = typechecker.typecheck(ast)
    if "-t" in flags:
        type_checked_string = print_checked_AST(checked_ast)
        print(type_checked_string + "Compilation succeeded: type-checking complete", flush=True)
        return


    if len(flags) == 0:
        print("Compilation succeeded", flush=True)


if __name__ == "__main__":
    main()
