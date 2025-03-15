import sys
from lexer import Lexer
# from parser import parse_tokens


def print_tokens(tokens):
    """
    Prints all tokens according to jpl spec for the -l flag.
    """
    for token in tokens:
        if token.type == "NEWLINE":
            sys.stdout.write(str(token.type) + "\n")
        else:
            sys.stdout.write(str(token.type) + " '" + token.substring + "'\n")
    sys.stdout.write("END_OF_FILE\n")
    return


def main():
    # Read from standard-in, ignore first argument
    args = sys.argv[1:]
    # args = ["../test.jpl", "-l"]
    # args = ["../grader/hw2/lexer-tests1/000.jpl", "-l"]
    flags = set()
    files = []
    for arg in args:
        if arg.startswith("-"):
            flags.add(arg)
        else:
            files.append(arg)

    # Ensure that at least one file exists.
    try:
        with open(files[0], 'r', encoding="utf-8", errors="replace") as file:
            content = file.read()
    except FileNotFoundError:
        sys.stdout.write("Compilation failed: No input files\n")
        return

    lexer = Lexer()
    tokens = lexer.tokenize(content)

    if "-l" in flags:
        print_tokens(tokens)
        sys.stdout.write("Compilation succeeded: lexical analysis complete\n")

    if len(flags) == 0:
        sys.stdout.write("Compilation succeeded\n")


if __name__ == "__main__":
    main()
