from dataclasses import dataclass

@dataclass
class Variable:
    type: object

@dataclass
class Function:
    params: list
    return_type: object

@dataclass
class Struct:
    fields: dict

class Environment:
    def __init__(self):
        self.entries = {}
        self._scopes = [[]]     # names added by each open scope, innermost last

    def push(self):
        """
        Opens a new scope, e.g. for a function body or a loop body.
        """
        self._scopes.append([])

    def pop(self):
        """
        Closes the innermost scope, removing every name it added.
        """
        for name in self._scopes.pop():
            del self.entries[name]

    def lookup(self, name):
        """
        Returns the entry a name refers to, or None if it is not bound.
        """
        return self.entries.get(name)

    def bind(self, name, entry):
        """
        Binds a name in the innermost scope. The caller is responsible for
        having checked that the name is not already bound.
        """
        self.entries[name] = entry
        self._scopes[-1].append(name)
