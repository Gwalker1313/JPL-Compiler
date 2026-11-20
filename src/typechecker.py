from ast_nodes import *
from errors import Error, type_checker_error
from errortype import Type as ErrorType
from environment import Environment, Variable, Function, Struct
from jpl_builtins import INT, BOOL, FLOAT, VOID, RGBA_IMAGE, install_builtins

class TypeChecker:
    """
    Checks that a program is well typed and records the type of every
    expression on its AST node, so later passes can rely on `node.type`.

    The checker is one recursive pass over the tree, in program order.
    Because a name has to be bound before it is used, checking in order
    gives that rule for free. It follows the same conventions as the parser:
      - `check_*` methods for expressions return the type of the expression
        (which `check_expr` also stores on the node), and the methods for
        statements and commands return nothing.
      - Every error is reported through `fail`, which prints it and exits,
        so checking stops at the first error.
    Types are the AST's own type nodes, compared with `==`, which ignores
    source positions.
    """
    NUMERIC = (INT, FLOAT)
    ARITHMETIC = frozenset(("+", "-", "*", "/", "%"))
    COMPARISON = frozenset(("<", ">", "<=", ">="))
    EQUALITY = frozenset(("==", "!="))
    LOGICAL = frozenset(("&&", "||"))

    def __init__(self, source_program):
        """
        Takes in the SourceFile being checked, which is only used to turn
        a position into a line and column when an error is reported.
        """
        self.source_program = source_program
        self.errors = []
        self.env = Environment()
        install_builtins(self.env)
        # Details of the function whose body is being checked (None at top level).
        self.return_type = None
        self.saw_return = False
        # Offloads dispatch on the kind of node to dictionaries.
        self._command_checkers = {
            ReadCmd: self.check_read_cmd,
            WriteCmd: self.check_write_cmd,
            StructCmd: self.check_struct_cmd,
            LetCmd: self.check_let,
            AssertCmd: self.check_assert,
            PrintCmd: self.check_print_cmd,
            ShowCmd: self.check_show_cmd,
            TimeCmd: self.check_time_cmd,
            FnCmd: self.check_fn_cmd,
        }
        self._statement_checkers = {
            LetStmt: self.check_let,
            AssertStmt: self.check_assert,
            ReturnStmt: self.check_return_stmt,
        }
        self._expr_checkers = {
            IntExpr: self.check_int_expr,
            FloatExpr: self.check_float_expr,
            TrueExpr: self.check_bool_expr,
            FalseExpr: self.check_bool_expr,
            VoidExpr: self.check_void_expr,
            VarExpr: self.check_var_expr,
            StructLiteralExpr: self.check_struct_literal_expr,
            ArrayLiteralExpr: self.check_array_literal_expr,
            UnopExpr: self.check_unop_expr,
            BinopExpr: self.check_binop_expr,
            DotExpr: self.check_dot_expr,
            ArrayIndexExpr: self.check_array_index_expr,
            IfExpr: self.check_if_expr,
            ArrayLoopExpr: self.check_array_loop_expr,
            SumLoopExpr: self.check_sum_loop_expr,
            CallExpr: self.check_call_expr,
        }

    # ------------------------- Error reporting and name binding -------------------------

    def fail(self, loc, error_code):
        """
        Reports a type error at an absolute position in the program, then
        exits.
        """
        line, col = self.source_program.locate(loc)
        self.errors.append(Error(self.source_program.name,
                                 self.source_program.line_text(line),
                                 error_code.value, col, line))
        type_checker_error(self.errors)

    def bind(self, name, entry, loc):
        """
        Binds a new name in the current scope. JPL has no shadowing, so it
        is an error to bind a name that is already visible, whether it is a
        variable, a function, a struct, or a built-in.
        """
        if self.env.lookup(name) is not None:
            self.fail(loc, ErrorType.REDEFINED_NAME)
        self.env.bind(name, entry)

    def bind_lvalue(self, lvalue, value_type):
        """
        Binds the names an lvalue introduces, given the type of the value
        it receives. `x` binds x to that type. `x[H, W]` also binds each
        dimension name to int, and needs the value to be an array whose
        rank equals the number of names (only the outermost array of a
        nested array can have its dimensions bound).
        """
        if isinstance(lvalue, ArrayLValue):
            if not isinstance(value_type, ArrayType):
                self.fail(lvalue.loc, ErrorType.NOT_AN_ARRAY)
            if len(lvalue.dims) != value_type.rank:
                self.fail(lvalue.loc, ErrorType.RANK_MISMATCH)
            self.bind(lvalue.name, Variable(value_type), lvalue.loc)
            for dimension in lvalue.dims:
                self.bind(dimension, Variable(INT), lvalue.loc)
        else:
            self.bind(lvalue.name, Variable(value_type), lvalue.loc)

    def check_type(self, type_node):
        """
        Checks that a type written in the source only refers to struct
        types that exist.
        """
        if isinstance(type_node, ArrayType):
            self.check_type(type_node.element_type)
        elif isinstance(type_node, StructType):
            entry = self.env.lookup(type_node.name)
            if entry is None:
                self.fail(type_node.loc, ErrorType.UNDEFINED_NAME)
            if not isinstance(entry, Struct):
                self.fail(type_node.loc, ErrorType.NOT_A_STRUCT_TYPE)

    # --------------------------------- Expression checkers ----------------------------------

    def check_expr(self, node):
        """
        Checks an expression, records its type on the node, and returns
        that type.
        """
        node.type = self._expr_checkers[type(node)](node)
        return node.type

    def check_int_expr(self, node):
        return INT

    def check_float_expr(self, node):
        return FLOAT

    def check_bool_expr(self, node):
        return BOOL

    def check_void_expr(self, node):
        return VOID

    def check_var_expr(self, node):
        entry = self.env.lookup(node.name)
        if entry is None:
            self.fail(node.loc, ErrorType.UNDEFINED_NAME)
        if not isinstance(entry, Variable):
            self.fail(node.loc, ErrorType.NOT_A_VARIABLE)
        return entry.type

    def check_struct_literal_expr(self, node):
        """
        `S { a, b }` needs S to be a struct, one value per field, and each
        value to have the type of the field in the same position.
        """
        entry = self.env.lookup(node.struct_name)
        if entry is None:
            self.fail(node.loc, ErrorType.UNDEFINED_NAME)
        if not isinstance(entry, Struct):
            self.fail(node.loc, ErrorType.NOT_A_STRUCT_TYPE)
        field_types = list(entry.fields.values())
        if len(node.fields) != len(field_types):
            self.fail(node.loc, ErrorType.WRONG_FIELD_COUNT)
        for value, field_type in zip(node.fields, field_types):
            if self.check_expr(value) != field_type:
                self.fail(value.loc, ErrorType.FIELD_TYPE_MISMATCH)
        return StructType(loc=node.loc, name=node.struct_name)

    def check_array_literal_expr(self, node):
        """
        An array literal is a rank-1 array whose elements all share one
        type. An empty one has no element type, so it is invalid.
        """
        if not node.elements:
            self.fail(node.loc, ErrorType.EMPTY_ARRAY_LITERAL)
        element_type = self.check_expr(node.elements[0])
        for element in node.elements[1:]:
            if self.check_expr(element) != element_type:
                self.fail(element.loc, ErrorType.ARRAY_ELEMENT_MISMATCH)
        return ArrayType(loc=node.loc, element_type=element_type, rank=1)

    def check_unop_expr(self, node):
        operand_type = self.check_expr(node.operand)
        if node.op == "-" and operand_type in self.NUMERIC:
            return operand_type
        if node.op == "!" and operand_type == BOOL:
            return BOOL
        self.fail(node.loc, ErrorType.INVALID_OPERAND_TYPE)

    def check_binop_expr(self, node):
        """
        Both operands must have the same type. Arithmetic takes ints or
        floats and gives that type, comparisons take ints or floats and
        give a bool, equality also accepts bools, and `&&` and `||` take
        bools.
        """
        left = self.check_expr(node.left)
        right = self.check_expr(node.right)
        if left != right:
            self.fail(node.loc, ErrorType.MIXED_OPERAND_TYPES)
        if node.op in self.ARITHMETIC:
            if left in self.NUMERIC:
                return left
        elif node.op in self.COMPARISON:
            if left in self.NUMERIC:
                return BOOL
        elif node.op in self.EQUALITY:
            if left in self.NUMERIC or left == BOOL:
                return BOOL
        elif node.op in self.LOGICAL:
            if left == BOOL:
                return BOOL
        self.fail(node.loc, ErrorType.INVALID_OPERAND_TYPE)

    def check_dot_expr(self, node):
        struct_type = self.check_expr(node.struct_expr)
        if not isinstance(struct_type, StructType):
            self.fail(node.loc, ErrorType.NOT_A_STRUCT_VALUE)
        field_types = self.env.lookup(struct_type.name).fields
        if node.field not in field_types:
            self.fail(node.loc, ErrorType.NO_SUCH_FIELD)
        return field_types[node.field]

    def check_array_index_expr(self, node):
        """
        Indexing needs one int per dimension of the array, and gives the
        type of the array's elements.
        """
        array_type = self.check_expr(node.array_expr)
        if not isinstance(array_type, ArrayType):
            self.fail(node.loc, ErrorType.NOT_AN_ARRAY)
        for index in node.indices:
            if self.check_expr(index) != INT:
                self.fail(index.loc, ErrorType.EXPECTED_INT)
        if len(node.indices) != array_type.rank:
            self.fail(node.loc, ErrorType.RANK_MISMATCH)
        return array_type.element_type

    def check_if_expr(self, node):
        if self.check_expr(node.condition) != BOOL:
            self.fail(node.condition.loc, ErrorType.EXPECTED_BOOL)
        then_type = self.check_expr(node.then_branch)
        if self.check_expr(node.else_branch) != then_type:
            self.fail(node.loc, ErrorType.BRANCH_TYPE_MISMATCH)
        return then_type

    def check_loop_body(self, node):
        """
        Checks the parts of an `array` or `sum` loop that are the same for
        both, and returns the type of the body. Each bound must be an int
        and is checked in the surrounding scope. The loop variables are
        then bound to int in a scope of their own, which only the body sees.
        """
        if not node.bindings:
            self.fail(node.loc, ErrorType.EMPTY_LOOP_BINDINGS)
        for binding in node.bindings:
            if self.check_expr(binding.bound) != INT:
                self.fail(binding.bound.loc, ErrorType.EXPECTED_INT)
        self.env.push()
        for binding in node.bindings:
            self.bind(binding.name, Variable(INT), binding.loc)
        body_type = self.check_expr(node.body)
        self.env.pop()
        return body_type

    def check_array_loop_expr(self, node):
        """
        An array loop gives an array of the body's type, with one dimension
        per binding.
        """
        body_type = self.check_loop_body(node)
        return ArrayType(loc=node.loc, element_type=body_type,
                         rank=len(node.bindings))

    def check_sum_loop_expr(self, node):
        body_type = self.check_loop_body(node)
        if body_type not in self.NUMERIC:
            self.fail(node.body.loc, ErrorType.INVALID_OPERAND_TYPE)
        return body_type

    def check_call_expr(self, node):
        """
        A call needs a function (defined earlier, or built in), as many
        arguments as it has parameters, and each of the right type. It has
        the function's return type.
        """
        entry = self.env.lookup(node.function_name)
        if entry is None:
            self.fail(node.loc, ErrorType.UNDEFINED_NAME)
        if not isinstance(entry, Function):
            self.fail(node.loc, ErrorType.NOT_A_FUNCTION)
        if len(node.args) != len(entry.params):
            self.fail(node.loc, ErrorType.WRONG_ARGUMENT_COUNT)
        for argument, param_type in zip(node.args, entry.params):
            if self.check_expr(argument) != param_type:
                self.fail(argument.loc, ErrorType.ARGUMENT_TYPE_MISMATCH)
        return entry.return_type

    # ------------------------- Statements and commands that are shared ------------------------

    def check_let(self, node):
        """
        Checks both the `let` command and the `let` statement. The value is
        checked first, so a variable is not visible in its own definition.
        """
        value_type = self.check_expr(node.expr)
        self.bind_lvalue(node.lvalue, value_type)

    def check_assert(self, node):
        """
        Checks both the `assert` command and the `assert` statement.
        """
        if self.check_expr(node.expr) != BOOL:
            self.fail(node.expr.loc, ErrorType.EXPECTED_BOOL)

    # ----------------------------------- Statement checkers -----------------------------------

    def check_return_stmt(self, node):
        if self.check_expr(node.expr) != self.return_type:
            self.fail(node.loc, ErrorType.RETURN_TYPE_MISMATCH)
        self.saw_return = True

    # ----------------------------------- Command checkers -------------------------------------

    def check_read_cmd(self, node):
        """
        `read image <string> to <argument>` binds an image, so an argument
        that binds dimensions must name exactly two.
        """
        self.bind_lvalue(node.argument, RGBA_IMAGE)

    def check_write_cmd(self, node):
        if self.check_expr(node.expr) != RGBA_IMAGE:
            self.fail(node.expr.loc, ErrorType.EXPECTED_IMAGE)

    def check_struct_cmd(self, node):
        """
        A struct's name is bound after its fields are checked, so a struct
        cannot contain itself, and its field types must already exist.
        """
        if self.env.lookup(node.name) is not None:
            self.fail(node.loc, ErrorType.REDEFINED_NAME)
        field_types = {}
        for field_name, field_type in node.fields:
            if field_name in field_types:
                self.fail(field_type.loc, ErrorType.DUPLICATE_FIELD)
            self.check_type(field_type)
            field_types[field_name] = field_type
        self.env.bind(node.name, Struct(field_types))

    def check_print_cmd(self, node):
        pass

    def check_show_cmd(self, node):
        self.check_expr(node.expr)

    def check_time_cmd(self, node):
        self.check_command(node.command)

    def check_fn_cmd(self, node):
        """
        The function's name is bound before its body is checked, so it can
        call itself. Its parameters and everything bound in its body live
        in a scope that is removed afterwards. Unless the function returns
        void, it must contain at least one return.
        """
        if self.env.lookup(node.name) is not None:
            self.fail(node.loc, ErrorType.REDEFINED_NAME)
        for param in node.params:
            self.check_type(param.type)
        self.check_type(node.return_type)
        self.env.bind(node.name, Function([param.type for param in node.params],
                                          node.return_type))

        self.env.push()
        for param in node.params:
            self.bind_lvalue(param.lvalue, param.type)
        self.return_type = node.return_type
        self.saw_return = False
        for statement in node.body:
            self._statement_checkers[type(statement)](statement)
        if self.return_type != VOID and not self.saw_return:
            self.fail(node.loc, ErrorType.MISSING_RETURN)
        self.return_type = None
        self.env.pop()

    def check_command(self, node):
        """
        Checks a single top-level command.
        """
        self._command_checkers[type(node)](node)

    # ---------------------------------------- Entry point -------------------------------------

    def typecheck(self, ast):
        """
        Takes in the Program produced by the parser and checks every command
        in order. The tree is annotated in place, and is returned for
        convenience.
        """
        for command in ast.commands:
            self.check_command(command)
        return ast
