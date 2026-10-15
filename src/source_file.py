from bisect import bisect_right

class SourceFile:
    """
    Retains the name and body/text of a program to retrieve absolute character
    positions (called `loc` on tokens and AST nodes) for line numbers, columns,
    and the full text of a given line in a program.

    A table of line-starts is only built the first time an error needs to be 
    reported as to avoid the need for successful compilations to store the
    entire program in memory otherwise (where every token and AST node would
    need to store respective program-lines).
    """
    __slots__ = ("name", "text", "_line_starts")

    def __init__(self, name, text):
        self.name = name
        self.text = text
        self._line_starts = None

    def _starts(self):
        """
        Returns the absolute index at which each line begins, building a
        table on first use. Line `n` (1-based) starts at `_starts()[n - 1]`.
        """
        if self._line_starts is None:
            starts = [0]
            find = self.text.find
            index = find("\n")
            while index != -1:
                starts.append(index + 1)
                index = find("\n", index + 1)
            self._line_starts = starts
        return self._line_starts

    def locate(self, loc):
        """
        Converts an absolute index into a pair of (line, column) where both 
        are 1-based as to match how error-handling later uses them for
        reporting.
        """
        starts = self._starts()
        line_index = bisect_right(starts, loc) - 1
        return line_index + 1, loc - starts[line_index] + 1

    def line_text(self, line):
        """
        Returns the respective text (without its newline) of a 1-based line number 
        from the body of a program.
        """
        start = self._starts()[line - 1]
        end = self.text.find("\n", start)
        return self.text[start:end if end != -1 else len(self.text)]
