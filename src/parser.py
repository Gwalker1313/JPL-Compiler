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
        self.errors.append(Error(self.source_program.name, 
                                 self.source_program.line_text(line),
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

    def parse_dimension_name(self):
        return self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE).substring

    def parse_argument(self):
        name = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
        if self.peek().type == "LSQUARE":
            self.advance()
            dims = self.parse_comma_list(self.parse_dimension_name, "RSQUARE")
            return ArrayArgument(loc=name.loc, name=name.substring, dims=dims)
        return VarArgument(loc=name.loc, name=name.substring)

    def parse_lvalue(self):
        return self.parse_argument()      # the spec: lvalues are merely arguments

    # --------------------------------- Expression Parsers -----------------------------------

    def parse_expr(self):
        """
        Initial function for all expression parsing.
        """
        return self.parse_primary()

    def parse_primary(self):
        token = self.peek()
        match token.type:
            case "INTVAL":
                self.pos += 1
                return IntExpr(loc=token.loc, value=int(token.substring))
            case "FLOATVAL":
                self.pos += 1
                return FloatExpr(loc=token.loc, value=float(token.substring))
            case "TRUE":
                self.pos += 1
                return TrueExpr(loc=token.loc)
            case "FALSE":
                self.pos += 1
                return FalseExpr(loc=token.loc)
            case "VARIABLE":
                self.pos += 1
                return VarExpr(loc=token.loc, name=token.substring)
            case _:
                self.fail(token.loc, ErrorType.EXPECTED_EXPRESSION)

    # ----------------------------------- Command Parsers ------------------------------------

    def parse_read_image_cmd(self):
        raise NotImplementedError("parse_read_image_cmd")

    def parse_write_image_cmd(self):
        raise NotImplementedError("parse_write_image_cmd")

    def parse_struct_cmd(self):
        raise NotImplementedError("parse_struct_cmd")

    def parse_let_cmd(self):
        keyword = self.advance() # LetCmd
        lvalue = self.parse_lvalue()
        self.expect("EQUALS", ErrorType.EXPECTED_EQUALS)
        expr = self.parse_expr()
        return LetCmd(loc=keyword.loc, lvalue=lvalue, expr=expr)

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
            # print(self.tokens[self.pos].type)
            if self.tokens[self.pos].type == "END_OF_FILE" or self.pos >= tokens_length:
                break
            if self.tokens[self.pos].type == "NEWLINE":
                self.pos += 1
                continue
            commands.append(self.parse_command())
            # print(len(commands))
            # Expect a file terminator
            self.expect_terminator()
        return Program(commands)
