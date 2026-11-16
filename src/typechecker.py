from ast_nodes import *
from errors import Error, type_checker_error
from errortype import Type as ErrorType

class TypeChecker:
    def __init__(self, source_program):
        self.source_program = source_program
        self.ast = None
        self.current_node = None
        self.errors = []

    def typecheck(self, ast):
        self.ast = ast
        self.current_node = ast.commands[0]
        while True:
            break
        return