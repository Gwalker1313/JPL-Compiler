from dataclasses import dataclass

@dataclass
class Variable:
    """
    A bound variable. `type` is its type (a TypeNode).
    """
    type: object


@dataclass
class Function:
    """
    A user-defined or built-in function. `params` is the list of parameter
    types, in order, and `return_type` is the type of a call to it.
    """
    params: list
    return_type: object


@dataclass
class Struct:
    """
    A struct type introduced by the `struct` command. `fields` maps each
    field name to its type, in declaration order.
    """
    fields: dict


class Environment:
    """
    Maps every name that is currently visible to what it refers to.

    JPL has no shadowing: binding a name that is already visible is always
    an error. Variables, functions, and struct types also share a single
    namespace. That means a name can never refer to two things at once, so
    one flat dictionary is enough. Instead of a chain of scopes to search,
    each scope just remembers which names it added so they can be removed
    when the scope closes.
    """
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
