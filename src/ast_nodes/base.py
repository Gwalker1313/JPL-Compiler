from dataclasses import dataclass, fields

def _sexp(value):
    """
    Helper function (that we don't want to inherit)
    for assisting in printing nodes as S-Expressions.
    """
    # Flatten lists by default
    if isinstance(value, (list, tuple)): 
        return " ".join(s for s in map(_sexp, value) if s)
    # Nested/children nodes recurse via their own __str__
    return str(value) 

@dataclass
class Node:
    """
    Base class for all nodes in an AST that exists to
    define an inherited to-string method via __str__.
    """
    loc: int

    def __str__(self):
        parts = [type(self).__name__]
        for f in fields(self):
            # locations are omitted from output by default
            if f.name != "loc": 
                text = _sexp(getattr(self, f.name))
                # Empty lists contribute nothing
                if text: 
                    parts.append(text)
        return "(" + " ".join(parts) + ")"
