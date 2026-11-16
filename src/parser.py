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
            "READ": self.parse_read_cmd,
            "WRITE": self.parse_write_cmd,
            "STRUCT": self.parse_struct_cmd,
            "LET": self.parse_let_cmd,
            "ASSERT": self.parse_assert_cmd,
            "PRINT": self.parse_print_cmd,
            "SHOW": self.parse_show_cmd,
            "TIME": self.parse_time_cmd,
            "FN": self.parse_fn_cmd,
        }
        # Definitions of operators from highest to lowest precedence.
        self.BINARY_OPS = { 
                "*": 4, "/": 4, "%": 4,
                "+": 3, "-": 3,
                "<": 2, "<=": 2, "==": 2, "!=": 2, ">=": 2, ">": 2,
                "&&": 1, "||": 1,
            }
        self.UNARY_OPS = {
            "-": 1, "!": 1
        }

    # ------------------------- Error reporting and token management -------------------------

    def peek(self):
        """
        Returns the current token without consuming it.
        """
        return self.tokens[self.pos]

    def advance(self):
        """
        Consumes the current token and returns it.
        """
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def fail(self, loc, error_code):
        """
        Reports any errors from parsing at an absolute position in the 
        program then exits. Takes a `loc` (not a token) so the same method 
        can be used by later passes with AST nodes.
        """
        line, col = self.source_program.locate(loc)
        self.errors.append(Error(self.source_program.name, 
                                 self.source_program.line_text(line),
                                 error_code.value, col, line))
        parser_error(self.errors)

    def expect(self, type_name, error_code):
        """
        Consumes and returns the current token if its type is `type_name`
        (e.g. "COLON"). Otherwise reports `error_code` at that token and
        exits, so a normal return always means the token matched.
        """
        token = self.peek()
        if token.type != type_name:
            self.fail(token.loc, error_code)
        return self.advance()

    def expect_terminator(self):
        """
        Consumes the NEWLINE that ends a command. The final command in a
        file may instead be ended by an END_OF_FILE.
        """
        token = self.peek()
        if token.type == "NEWLINE":
            self.advance()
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
                self.pos += 1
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
            return ArrayLValue(loc=name.loc, name=name.substring, dims=dims)
        return VarLValue(loc=name.loc, name=name.substring)

    def parse_lvalue(self):
        return self.parse_argument() # LValues are just Arguments

    def parse_string(self):
        return self.expect("STRING", ErrorType.EXPECTED_STRING).substring

    # --------------------------------- Expression Parsers -----------------------------------    

    def parse_expr(self, min_precedence=1):
        """
        Initial function for all expression parsing.
        Begins parsing with binary operations from 
        a list of tokens into a BinopExpr AST node.
        """
        left = self.parse_unop()
        tokens = self.tokens
        while True:
            token = tokens[self.pos]
            # If the token isn't an operator, then we don't entertain continuing.
            if token.type == "OP":
                precedence = self.BINARY_OPS.get(token.substring, 0)
            else:
                precedence = 0 
            if precedence < min_precedence:
                return left
            self.pos += 1
            right = self.parse_expr(precedence + 1)
            left = BinopExpr(loc=token.loc, left=left, op=token.substring, right=right)

    def parse_if(self):
        keyword = self.advance() # IfExpr
        condition = self.parse_expr()
        self.expect("THEN", ErrorType.EXPECTED_KEYWORD)
        then_branch = self.parse_expr()
        self.expect("ELSE", ErrorType.EXPECTED_KEYWORD)
        else_branch = self.parse_expr()
        return IfExpr(loc=keyword.loc, condition=condition, then_branch=then_branch, else_branch=else_branch)

    def parse_unop(self):
        tokens = self.tokens
        token = tokens[self.pos]
        match token.type:
            case "OP" if token.substring in self.UNARY_OPS:
                self.pos += 1
                operand = self.parse_unop()
                return UnopExpr(loc=token.loc, op=token.substring, operand=operand)
            case "IF":
                return self.parse_if()
            case "ARRAY":
                return self.parse_loop(ArrayLoopExpr)
            case "SUM":
                return self.parse_loop(SumLoopExpr)
            case _:
                return self.parse_postfix()
                
    def parse_postfix(self):
        expr = self.parse_primary()
        tokens = self.tokens
        while True:
            token = tokens[self.pos]
            if token.type == "DOT":
                self.pos += 1
                field = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
                expr = DotExpr(loc=token.loc, struct_expr=expr, field=field.substring)
            elif token.type == "LSQUARE":
                self.pos += 1
                indices = self.parse_comma_list(self.parse_expr, "RSQUARE")
                expr = ArrayIndexExpr(loc=token.loc, array_expr=expr, indices=indices)
            else:
                return expr

    def parse_binding(self):
        lvalue = self.parse_lvalue() # Arg
        self.expect("COLON", ErrorType.EXPECTED_COLON)
        type = self.parse_type()
        return Binding(loc=lvalue.loc, lvalue=lvalue, type=type)

    def parse_loop_binding(self):
        name = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
        self.expect("COLON", ErrorType.EXPECTED_COLON)
        bound = self.parse_expr()
        return LoopBinding(loc=name.loc, name=name.substring, bound=bound) 

    def parse_loop(self, node_class):
        keyword = self.advance() # Array or Sum
        self.expect("LSQUARE", ErrorType.EXPECTED_LBRACKET)
        bindings = self.parse_comma_list(self.parse_loop_binding, "RSQUARE")
        body = self.parse_expr()
        return node_class(loc=keyword.loc, bindings=bindings, body=body)

    def parse_primary(self):
        tokens = self.tokens
        token = tokens[self.pos]
        match token.type:
            case "INTVAL":
                self.pos += 1
                value = int(token.substring)
                if value > 2**63-1 or value < -2**63: # JPL valid integer range is [-2^63, 2^63-1]
                    self.fail(token.loc, ErrorType.MALFORMED_INTEGER)
                return IntExpr(loc=token.loc, value=value)
            case "VARIABLE":
                self.pos += 1
                next_token = tokens[self.pos]
                if next_token.type == "LPAREN":
                    self.pos += 1
                    args = self.parse_comma_list(self.parse_expr, "RPAREN")
                    return CallExpr(loc=token.loc, function_name=token.substring, args=args)
                if next_token.type == "LCURLY":
                    self.pos += 1
                    fields = self.parse_comma_list(self.parse_expr, "RCURLY")
                    return StructLiteralExpr(loc=token.loc, struct_name=token.substring, fields=fields)
                return VarExpr(loc=token.loc, name=token.substring)
            case "FLOATVAL":
                self.pos += 1
                value = float(token.substring)
                if value == float("inf") or value == float("-inf"):  # Check for NaN
                    self.fail(token.loc, ErrorType.MALFORMED_FLOAT)
                return FloatExpr(loc=token.loc, value=value)
            case "TRUE":
                self.pos += 1
                return TrueExpr(loc=token.loc)
            case "FALSE":
                self.pos += 1
                return FalseExpr(loc=token.loc)
            case "VOID":
                self.pos += 1
                return VoidExpr(loc=token.loc)
            case "LSQUARE":
                self.pos += 1
                elements = self.parse_comma_list(self.parse_expr, "RSQUARE")
                return ArrayLiteralExpr(loc=token.loc, elements=elements)
            case "LPAREN":
                self.pos += 1
                expr = self.parse_expr()
                self.expect("RPAREN", ErrorType.EXPECTED_RPAREN)
                return expr
            case _:
                self.fail(token.loc, ErrorType.EXPECTED_EXPRESSION)

    # ---------------------------------- Statement Parsers -----------------------------------

    def parse_let_stmt(self):
        keyword = self.advance() # LetStmt
        lvalue = self.parse_lvalue()
        self.expect("EQUALS", ErrorType.EXPECTED_EQUALS)
        expr = self.parse_expr()
        return LetStmt(loc=keyword.loc, lvalue=lvalue, expr=expr)

    def parse_assert_stmt(self):
        keyword = self.advance() # AssertStmt
        expr = self.parse_expr()
        self.expect("COMMA", ErrorType.UNEXPECTED_TOKEN)
        message = self.parse_string()
        return AssertStmt(loc=keyword.loc, expr=expr, message=message)

    def parse_return_stmt(self):
        keyword = self.advance() # ReturnStmt
        expr = self.parse_expr()
        return ReturnStmt(loc=keyword.loc, expr=expr)

    def parse_statement(self):
        keyword = self.peek() # statement keyword
        if keyword.type == "LET":
            return self.parse_let_stmt()
        elif keyword.type == "ASSERT":
            return self.parse_assert_stmt()
        elif keyword.type == "RETURN":
            return self.parse_return_stmt()
        else:
            self.fail(keyword.loc, ErrorType.UNEXPECTED_TOKEN)

    # ----------------------------------- Command Parsers ------------------------------------

    def parse_read_cmd(self):
        keyword = self.advance(); # ReadCmd
        self.expect("IMAGE", ErrorType.EXPECTED_KEYWORD) # "image" keyword
        filename = self.parse_string() # String literal
        self.expect("TO", ErrorType.EXPECTED_KEYWORD) # "to" keyword
        argument = self.parse_lvalue()
        return ReadCmd(loc=keyword.loc, filename=filename, argument=argument)

    def parse_write_cmd(self):
        keyword = self.advance(); # WriteCmd
        self.expect("IMAGE", ErrorType.EXPECTED_KEYWORD) # "image" keyword
        expr = self.parse_expr()
        self.expect("TO", ErrorType.EXPECTED_KEYWORD) # "to" keyword
        filename = self.parse_string() # String literal
        return WriteCmd(loc=keyword.loc, expr=expr, filename=filename)

    def parse_struct_cmd(self):
        keyword = self.advance(); # StructCmd
        name = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
        self.expect("LCURLY", ErrorType.EXPECTED_LCURLY)
        self.expect("NEWLINE", ErrorType.EXPECTED_NEWLINE)

        # Struct fields
        fields = []
        while self.peek().type != "RCURLY":
            field_name = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
            self.expect("COLON", ErrorType.EXPECTED_COLON)
            field_type = self.parse_type() # field type, update this later to ensure valid type
            fields.append((field_name.substring, field_type))
            self.expect("NEWLINE", ErrorType.EXPECTED_NEWLINE)

        self.expect("RCURLY", ErrorType.EXPECTED_RCURLY)
        return StructCmd(loc=keyword.loc, name=name.substring, fields=fields)

    def parse_let_cmd(self):
        keyword = self.advance() # LetCmd
        lvalue = self.parse_lvalue()
        self.expect("EQUALS", ErrorType.EXPECTED_EQUALS)
        expr = self.parse_expr()
        return LetCmd(loc=keyword.loc, lvalue=lvalue, expr=expr)

    def parse_assert_cmd(self):
        keyword = self.advance() # AssertCmd
        expr = self.parse_expr()
        self.expect("COMMA", ErrorType.UNEXPECTED_TOKEN)
        message = self.parse_string()
        return AssertCmd(loc=keyword.loc, expr=expr, message=message)

    def parse_print_cmd(self):
        keyword = self.advance() #PrintCmd
        return PrintCmd(loc=keyword.loc, message=self.parse_string())

    def parse_show_cmd(self):
        keyword = self.advance() # ShowCmd
        return ShowCmd(loc=keyword.loc, expr=self.parse_expr())

    def parse_time_cmd(self):
        keyword = self.advance() # TimeCmd
        return TimeCmd(loc=keyword.loc, command=self.parse_command())

    def parse_fn_cmd(self):
        # Function header
        keyword = self.advance() # FnCmd
        name = self.expect("VARIABLE", ErrorType.EXPECTED_VARIABLE)
        self.expect("LPAREN", ErrorType.EXPECTED_LPAREN)
        bindings = self.parse_comma_list(self.parse_binding, "RPAREN")
        self.expect("COLON", ErrorType.EXPECTED_COLON)
        return_type = self.parse_type() # return type
        self.expect("LCURLY", ErrorType.EXPECTED_LCURLY)
        self.expect("NEWLINE", ErrorType.EXPECTED_NEWLINE)

        # Function body
        statements = []
        while self.peek().type != "RCURLY":
            statements.append(self.parse_statement())
            delimiter = self.advance()
            if delimiter.type != "NEWLINE":
                self.fail(delimiter.loc, ErrorType.EXPECTED_NEWLINE)

        self.expect("RCURLY", ErrorType.EXPECTED_RCURLY)
        return FnCmd(loc=keyword.loc, name=name.substring, params=bindings, return_type=return_type, body=statements)

    def parse_command(self):
        """
        Parses a single command from a list of tokens.
        """
        token = self.peek()
        handler = self._command_parsers.get(token.type)
        if handler is None:
            self.fail(token.loc, ErrorType.UNEXPECTED_TOKEN)
        return handler()

    # ------------------------------------ Type Parsers --------------------------------------
    
    def parse_dimension_cardinality(self):
        """
        Parses the number of dimensions in an array type, 
        e.g. int[,] has 2 dimensions, int[] has 1 
        dimension, and int[,,] has 3 dimensions.
        """
        dims = 1
        while self.peek().type == "COMMA":
            self.advance()
            dims += 1
        self.expect("RSQUARE", ErrorType.EXPECTED_RBRACKET)
        return dims

    def parse_array_type(self, element_type):
        """
        Parses an array type from a list of tokens and returns an ArrayTypeNode.
        """
        if self.peek().type == "LSQUARE":
            loc = self.advance().loc
            rank=self.parse_dimension_cardinality()
            element_type = self.parse_array_type(element_type)
            return ArrayType(loc=loc, element_type=element_type, rank=rank)
        return element_type
 
    def parse_type(self):
        """
        Parses a type from a list of tokens and returns a TypeNode.
        """
        token = self.advance()
        return_type = None

        # Determine the base type (int, bool, float, void, or struct)
        match token.type:
            case "INT":
                return_type = IntType(loc=token.loc)
            case "BOOL":
                return_type = BoolType(loc=token.loc)
            case "FLOAT":
                return_type = FloatType(loc=token.loc)
            case "VOID":
                return_type = VoidType(loc=token.loc)
            case "VARIABLE":
                return_type = StructType(loc=token.loc, name=token.substring)
            case _:
                self.fail(token.loc, ErrorType.EXPECTED_TYPE)

        # Check for postfix array type, e.g. int[]
        while self.peek().type == "LSQUARE":
            self.advance()
            dims = self.parse_dimension_cardinality()
            return_type = ArrayType(loc=token.loc, element_type=return_type, rank=dims)

        return return_type        

    # ---------------------------------- Main parsing loop -----------------------------------

    def parse(self, tokens):
        """
        Takes in a list of token objects and converts
        them into an Abstract Syntax Tree (AST).
        """
        self.tokens = tokens
        commands = []
        while True:
            current_token = self.peek()

            if current_token.type == "END_OF_FILE":
                break
            if current_token.type == "NEWLINE":
                self.advance()
                continue

            commands.append(self.parse_command())

            self.expect_terminator()
        return Program(commands)
