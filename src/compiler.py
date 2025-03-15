import sys
from lexer import Lexer
# from parser import parse_tokens


def print_tokens(tokens):
    """
    Prints all tokens according to jpl spec for the -l flag.
    """
    with open('../output.txt', 'w') as file:
        output = ""
        for token in tokens:
            if token.type == "NEWLINE":
                output += str(token.type) + "\n"
            else:
                output += str(token.type) + " '" + token.substring + "'\n"
        output += "END_OF_FILE\n"
        file.write(output)
    file.close()
    # output = ""
    # for token in tokens:
    #     if token.type == "NEWLINE":
    #         output += str(token.type) + "\n"
    #     else:
    #         output += str(token.type) + " '" + token.substring + "'\n"
    # output += "END_OF_FILE\n"
    return output


def main():
    # Read from standard-in, ignore first argument
    args = sys.argv[1:]
    # args = ["../test.jpl", "-l"]
    # args = ["../grader/hw2/lexer-tests1/170.jpl", "-l"]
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
        print("Compilation failed: No input files\n", flush=True)
        return

    lexer = Lexer()
    tokens = lexer.tokenize(content)

    if "-l" in flags:
        token_string = print_tokens(tokens)
        print(token_string + "Compilation succeeded: lexical analysis complete\n", flush=True)

    if len(flags) == 0:
        print("Compilation succeeded\n", flush=True)


if __name__ == "__main__":
    main()
