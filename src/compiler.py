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
            if token.type == "NEWLINE" or token.type == "END_OF_FILE":
                output += str(token.type) + "\n"
            else:
                output += str(token.type) + " '" + token.substring + "'\n"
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
    try:
        with open(files[0], 'r', encoding="utf-8", errors="replace") as file:
            content = file.read()
    except FileNotFoundError:
        print("Compilation failed: No input files\n", flush=True)
        return

    lexer = Lexer(file_name=files[0])
    tokens = lexer.tokenize(content)

    if "-l" in flags:
        token_string = print_tokens(tokens)
        print(token_string + "Compilation succeeded: lexical analysis complete\n", flush=True)

    if len(flags) == 0:
        print("Compilation succeeded", flush=True)


if __name__ == "__main__":
    main()
