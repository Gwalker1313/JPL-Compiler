from ast_nodes import *
from errors import Error, parser_error
from errortype import Type as ErrorType

class Parser:
    def __init__(self, source_program):
        self.source_program = source_program
        self.tokens = []
        self.pos = 0
        self.errors = []
        # Offloads mapping of command types to a dictionary to avoid lengthy if-else chains.
        self._command_parsers = {
            "READ": self.parse_read_image_cmd,
            "WRITE": self.parse_write_image_cmd,
            "STRUCT": self.parse_struct_cmd,
            "LET": self.parse_let_cmd,
            "ASSERT": self.parse_assert_cmd,
            "PRINT": self.parse_print_cmd,
            "SHOW": self.parse_show_cmd,
            "TIME": self.parse_time_cmd,
            "FN": self.parse_fn_cmd,
        }


    # ------------------------- Error reporting and token management -------------------------

    def peek(self):
        return self.tokens[self.pos]

    def advance(self):
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def fail(self, loc, error_code):
        """
        Reports any errors from parsing at an absolute position in the 
        program then exits. Takes a `loc` (not a token) so the same method 
        can be used by later passes with AST nodes.
        """
        line, col = self.source.locate(loc)
        self.errors.append(Error(self.source.name, self.source.line_text(line),
                                 error_code.value, col, line))
        parser_error(self.errors)

    def expect(self, type_name, error_code):
        token = self.peek()
        if token.type != type_name:
            self.fail(token.loc, error_code)
        return self.advance()

    def expect_terminator(self):
        """
        Consumes the NEWLINE that ends a command. The final command in a
        file may instead be ended by an END_OF_FILE.
        """
        token = self.tokens[self.pos]
        if token.type == "NEWLINE":
            self.pos += 1
        elif token.type != "END_OF_FILE":
            self.fail(token.loc, ErrorType.EXPECTED_NEWLINE)

    def parse_comma_list(self, parse_item, closing_type):
        """
        Parses a comma separated list of items inclusive of the closing token
        (i.e. `item, item, ...`).
        """
        items = []
        if self.peek().type != closing_type:
            items.append(parse_item())
            while self.peek().type == "COMMA":
                self.advance()
                items.append(parse_item())
        self.expect(closing_type, ErrorType.EXPECTED_CLOSING_TOKEN)
        return items

    # -------------------------------- Arg and Lvalue Parsers --------------------------------

    # WIP

    # --------------------------------- Expression Parsers -----------------------------------

    def parse_expr(self):
        """
        WIP
        """
        return None # Placeholder

    # ----------------------------------- Command Parsers ------------------------------------

    def parse_read_image_cmd(self):
        raise NotImplementedError("parse_read_image_cmd")

    def parse_write_image_cmd(self):
        raise NotImplementedError("parse_write_image_cmd")

    def parse_struct_cmd(self):
        raise NotImplementedError("parse_struct_cmd")

    def parse_let_cmd(self):
            return LetCmd(lvalue=None, expr=None, loc=self.tokens[self.pos].loc)  # Placeholder implementation

    def parse_assert_cmd(self):
        raise NotImplementedError("parse_assert_cmd")

    def parse_print_cmd(self):
        raise NotImplementedError("parse_print_cmd")

    def parse_show_cmd(self):
        raise NotImplementedError("parse_show_cmd")

    def parse_time_cmd(self):
        raise NotImplementedError("parse_time_cmd")

    def parse_fn_cmd(self):
        raise NotImplementedError("parse_fn_cmd")

    def parse_command(self):
        """
        Parses a single command from a list of tokens.
        """
        token = self.tokens[self.pos]
        handler = self._command_parsers.get(token.type)
        if handler is None:
            self.fail(token.loc, ErrorType.PLACEHOLDER_PARSER_ERROR)
        return handler()

    # ---------------------------------- Main parsing loop -----------------------------------

    def parse(self, tokens):
        """
        Takes in a list of token objects and converts
        them into an Abstract Syntax Tree (AST).
        """
        self.tokens = tokens
        self.pos = 0
        commands = []
        tokens_length = len(self.tokens)
        while True:
            if self.tokens[self.pos].type == "END_OF_FILE" or self.pos >= tokens_length:
                break
            if self.tokens[self.pos].type == "NEWLINE":
                self.pos += 1
                continue
            commands.append(self.parse_command())
            # Expect a file terminator
        return Program(commands)
