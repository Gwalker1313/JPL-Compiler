from tokentype import Type

# Precompute type names for performance
_TOKEN_TYPE_NAMES = {member.value: member.name for member in Type}

class Token:
    """
    Represents a single lexical token in a JPL program with information
    for later stages of compilation (parsing, type checking, etc.) and
    error reporting.

    loc      - the absolute index of the token's first character in the file
    line     - 1-based, program-line number that the token starts on
    line_pos - absolute index of the first character of the line the token starts on
    """
    # No per-instance __dict__: tokens are created in bulk, so this
    # saves memory and makes attribute access slightly faster.
    __slots__ = ("substring", "type", "loc", "line", "line_pos")

    def __init__(self, substring, enum, loc, line, line_pos):
        self.substring = substring
        self.type = _TOKEN_TYPE_NAMES[enum]
        self.loc = loc
        self.line = line
        self.line_pos = line_pos

    @property
    def col(self):
        """
        1-based column of the token within its line. Matches the
        convention of Error.loc, so it can be passed to it directly.
        """
        return self.loc - self.line_pos + 1
