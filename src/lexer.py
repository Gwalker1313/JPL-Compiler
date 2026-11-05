from tokens import Token
from errors import Error, lexical_error

keyword_dict = {"array": 0, "assert": 1, "bool": 2, "else": 6,
                "false": 9, "float": 10, "fn": 12, "if": 13,
                "image": 14, "int": 15, "let": 18, "print": 23,
                "read": 25, "return": 26, "show": 29,
                "struct": 31, "sum": 32, "then": 33, "time": 34,
                "to": 35, "true": 36, "void": 38, "write": 39}

singleton_dict = {':': 3, ',': 4, '{': 17, '(': 19, '[': 20,
                  '}': 24, ')': 27, ']': 28, '=': 8, '+': 22,
                  '-': 22, '*': 22, '/': 22, '%': 22, '<': 22,
                  '>': 22, '!': 22}

op_dict = {'==': 22, '!=': 22, '<=': 22, '>=': 22, '&&': 22,
           '||': 22}

class Lexer:
    # global index to keep track of the current position in the given file.
    def __init__(self, file_name=None):
        self.curr_index = 0
        self.line = 1 # program line number
        self.line_pos = 0 # position of the current line in the file
        self.file_name = file_name
        self.file_contents = None
        self.file_length = 0
        self.errors = []

    def is_valid(self, char):
        """
        Checks if a given character is within the
        valid range of character ASCII encodings.
        """
        char_code = ord(char)
        if (char_code > 126 or char_code < 32) and char_code != 10:
            error_pos = self.curr_index - self.line_pos
            self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=self.curr_index, line_pos=self.line_pos), type=1, loc=error_pos + 1, line=self.line))
        return

    def get_current_line(self, curr_index, line_pos):
        local_index = curr_index
        while local_index < self.file_length and self.file_contents[local_index] != '\n':
            local_index += 1
        return self.file_contents[line_pos:local_index]

    def comment(self, file_contents):
        """
        Takes in a string representation of a file
        and iterates the current index until
        the end of a single line comment or a
        paired multiline symbol is found.
        """
        # Check if the next two indexes are valid to iterate through.
        comment_type = file_contents[self.curr_index] + file_contents[self.curr_index + 1]
        self.curr_index += 2
        if comment_type == "//":
            while file_contents[self.curr_index] != '\n':
                self.is_valid(file_contents[self.curr_index])
                self.curr_index += 1
            self.line_pos = self.curr_index + 1
        elif comment_type == "/*":
            # Retain starting values for error reporting
            start_index = self.curr_index
            start_line_pos = self.line_pos
            while True:
                if self.curr_index + 1 < self.file_length:
                    self.is_valid(file_contents[self.curr_index])
                    # Check for newlines to track line numbers for error reporting.
                    if file_contents[self.curr_index] == '\n':
                        self.line_pos = self.curr_index + 1
                        self.line += 1
                    if file_contents[self.curr_index] == "*" and file_contents[self.curr_index + 1] == "/":
                        self.curr_index += 2
                        break
                elif self.curr_index + 1 >= self.file_length:
                    error_pos = start_index - start_line_pos
                    self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=start_index, line_pos=start_line_pos), type=3, loc=error_pos - 1, line=self.line))
                    lexical_error(self.errors)
                self.curr_index += 1
        return

    def string_literal(self, file_contents):
        """
        Takes in a string representation of a file
        and iterates the current index until
        finding either a paired quotation mark
        or illegal character (which exits as an
        error if encountered).
        """
        # Retain starting values for error reporting
        start_index = self.curr_index 
        start_line_pos = self.line_pos
        found_end = False
        found_newline = False
        while self.curr_index < self.file_length - 1:
            self.curr_index += 1
            self.is_valid(file_contents[self.curr_index])
            if file_contents[self.curr_index] == '"':
                found_end = True
                break
            if file_contents[self.curr_index] == '\n':
                found_newline = True
                break
        if found_newline:
            self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=start_index, line_pos=start_line_pos), type=4, loc=self.curr_index - self.line_pos + 1, line=self.line))
        if not found_end:
            self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=start_index, line_pos=start_line_pos), type=2, loc=start_index - start_line_pos + 1, line=self.line))
        self.curr_index += 1
        return Token(file_contents[start_index:self.curr_index], 30, start_index, self.line, start_line_pos)

    def dot(self, file_contents):
        """
        Takes in a string representation of a file
        and iterates the current index until
        a number is found for a float. Records
        the current token as a "dot" otherwise.
        """
        start_index = self.curr_index
        self.curr_index += 1
        has_digit = False
        while str.isdigit(file_contents[self.curr_index]):
            self.is_valid(file_contents[self.curr_index])
            has_digit = True
            self.curr_index += 1
        if has_digit:
            return Token(file_contents[start_index:self.curr_index], 11, start_index, self.line, self.line_pos)
        return Token(file_contents[start_index:self.curr_index], 5, start_index, self.line, self.line_pos)

    def number(self, file_contents):
        """
        Takes in a string representation of a file
        and iterates the current index until
        no valid characters for a float or int
        contiguously remain.
        """
        start_index = self.curr_index
        has_dot = False
        while self.curr_index < self.file_length:
            if str.isdigit(file_contents[self.curr_index]):
                self.curr_index += 1
            elif file_contents[self.curr_index] == '.':
                if has_dot:
                    error_pos = self.curr_index - self.line_pos
                    self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=start_index, line_pos=self.line_pos), type=0, loc=error_pos + 1, line=self.line))
                has_dot = True
                self.curr_index += 1
            else:
                break
        if has_dot:
            return Token(file_contents[start_index:self.curr_index], 11, start_index, self.line, self.line_pos)
        return Token(file_contents[start_index:self.curr_index], 16, start_index, self.line, self.line_pos)

    def keyword_or_variable(self, file_contents):
        """
        Takes in a string representation of a file
        and iterates the current index until
        the first valid substring is found.
        """
        start_index = self.curr_index
        while (str.isalpha(file_contents[self.curr_index]) or str.isdigit(file_contents[self.curr_index])
               or file_contents[self.curr_index] == "_"):
            self.is_valid(file_contents[self.curr_index])
            self.curr_index += 1
            if self.curr_index >= self.file_length:
                break
        substring = file_contents[start_index:self.curr_index]
        if substring in keyword_dict:
            return Token(substring,
                         keyword_dict[substring], start_index, self.line, self.line_pos)
        # Check that the variable starts with an alphabetical character only
        if not str.isalpha(file_contents[start_index]):
            error_pos = start_index - self.line_pos
            self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=start_index, line_pos=self.line_pos), type=5, loc=error_pos + 1, line=self.line))
        # Report the Enum for a variable if not a keyword.
        return Token(substring, 37, start_index, self.line, self.line_pos)

    def tokenize(self, file_contents):
        """
        Takes in a string representation of a file
        and converts it into a list of Enum tokens.
        """
        # Reset the current index for a given file.
        self.curr_index = 0
        self.file_contents = file_contents
        self.file_length = len(self.file_contents)
        end_index = self.file_length

        tokens = []
        while self.curr_index < end_index:
            curr_char = file_contents[self.curr_index]
            # Check for comments and skip them
            if self.curr_index + 1 < self.file_length and curr_char == '/':
                next_char = file_contents[self.curr_index + 1]
                if next_char == '/' or next_char == '*':
                    self.comment(file_contents)
                    continue
            # Check for boolean operators.
            if curr_char in "=!<>&|" and self.curr_index + 1 < self.file_length:
                next_char = file_contents[self.curr_index + 1]
                biop = curr_char + next_char
                biop_result = op_dict.get(biop)
                if biop_result is not None:
                    tokens.append(Token(biop, biop_result, self.curr_index, self.line, self.line_pos))
                    self.curr_index += 2
                    continue
            unop = singleton_dict.get(curr_char)
            if unop is not None:
                tokens.append(Token(curr_char, unop, self.curr_index, self.line, self.line_pos))
                self.curr_index += 1
            elif str.isalpha(curr_char):
                tokens.append(self.keyword_or_variable(file_contents))
            elif str.isdigit(curr_char):
                tokens.append(self.number(file_contents))
            elif curr_char == '.':
                tokens.append(self.dot(file_contents))
            elif curr_char == '"':
                tokens.append(self.string_literal(file_contents))
            elif curr_char == '\n':
                if len(tokens) <= 0:
                    tokens.append(Token(curr_char, 21, self.curr_index, self.line, self.line_pos))
                elif tokens[-1].type != "NEWLINE": # Check if a newline already exists.
                    tokens.append(Token(curr_char, 21, self.curr_index, self.line, self.line_pos))
                self.curr_index += 1
                self.line_pos = self.curr_index
                self.line += 1
            elif self.is_valid(curr_char) or curr_char == " ":
                self.curr_index += 1
            elif curr_char == '\\':
                self.curr_index += 1
                if self.curr_index < self.file_length and file_contents[self.curr_index] == '\n':
                    self.line_pos = self.curr_index + 1
                    self.line += 1
                    self.curr_index += 1
                else:
                    error_pos = self.curr_index - self.line_pos
                    self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=self.curr_index, line_pos=self.line_pos), type=6, loc=error_pos, line=self.line))
            else: # Check if a valid yet bad use of syntax occurred in place of "whitespace" (i.e. let'x = 2)
                self.errors.append(Error(name=self.file_name, substring=self.get_current_line(curr_index=self.curr_index, line_pos=self.line_pos), type=6, loc=self.curr_index - self.line_pos + 1, line=self.line))
                self.curr_index += 1


        # Add an END_OF_FILE token to the end of the list for later passes.
        tokens.append(Token("END_OF_FILE", 7, self.curr_index, self.line, self.line_pos)) 
        # Check if any errors were collected during lexical analysis.
        if len(self.errors) > 0:
            lexical_error(self.errors)
        return tokens
