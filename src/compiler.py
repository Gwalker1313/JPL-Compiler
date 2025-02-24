import Lexer
import Parser


def main():
    # Read from standard-in, ignore first argument
    args = input().split(" ")[1:]
    flags = set()
    files = []
    for arg in args:
        if arg.startswith("-"):
            flags.add(arg)
        else:
            files.append(arg)

    # Ensure that at least one file exists.
    try:
        with open(files[0], 'r', encoding="utf-8") as file:
            content = file.read()
            print(content)
    except FileNotFoundError:
        print("Compilation failed: No input files")
        return


if __name__ == "__main__":
    main()
