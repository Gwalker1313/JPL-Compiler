from ast_nodes import *
from errors import Error, parser_error

class Parser:
        def __init__(self, file_name):
                self.file_name = file_name
                self.tokens = []
                self.tokens_length = 0
                self.pos = 0
                self.errors = []

        def parse_read_image_cmd(self):
             return

        def parse_write_image_cmd(self):
             return

        def parse_struct_cmd(self):
             return

        def parse_let_cmd(self):
             return LetCmd(lvalue=None, expr=None, loc=self.tokens[self.pos].loc)  # Placeholder implementation

        def parse_assert_cmd(self):
             return

        def parse_print_cmd(self):
             return

        def parse_show_cmd(self):
             return

        def parse_time_cmd(self):
             return

        def parse_fn_cmd(self):
             return

        def parse_command(self):
            """
            Parses a single command from a list of tokens.
            """
            token = self.tokens[self.pos]
            if token.type == "READ":
                return self.parse_read_image_cmd()
            elif token.type == "WRITE":
                return self.parse_write_image_cmd()
            elif token.type == "STRUCT":
                return self.parse_struct_cmd()
            elif token.type == "LET":
                return self.parse_let_cmd()
            elif token.type == "ASSERT":
                return self.parse_assert_cmd()
            elif token.type == "PRINT":
                return self.parse_print_cmd()
            elif token.type == "SHOW":
                return self.parse_show_cmd()
            elif token.type == "TIME":
                return self.parse_time_cmd()
            elif token.type == "FN":
                return self.parse_fn_cmd()
            else:
                self.errors.append(Error(self.file_name, token.substring, 7, token.loc, token.line))
                parser_error(self.errors)

        def parse(self, tokens):
            """
            Takes in a list of token objects and converts
            them into an Abstract Syntax Tree (AST).
            """
            self.tokens = tokens
            self.tokens_length = len(self.tokens)
            self.pos = 0
            commands = []
            while self.tokens[self.pos].type != "END_OF_FILE" and self.pos < self.tokens_length:
                if self.tokens[self.pos].type == "NEWLINE":
                      self.pos += 1
                      continue
                commands.append(self.parse_command())
                self.pos += 1               
            return Program(commands)
