from dataclasses import dataclass, field, fields

def sexp(value):
    """
    Helper function for assisting in printing nodes
    as S-expressions.
    """
    if value is None: # unfilled types print nothing
        return ""
    # Flatten lists by default
    if isinstance(value, (list, tuple)): 
        return " ".join(s for s in map(sexp, value) if s)
    # Nested/children nodes recurse via their own __str__
    return str(value) 

@dataclass
class Node:
    """
    Base class for all nodes in an AST that exists to
    define an inherited to-string method via __str__.
    """
    loc: int = field(compare=False)

    def __str__(self):
        parts = [type(self).__name__]
        for field in fields(self):
            # locations are omitted from output by default
            if field.name != "loc": 
                text = sexp(getattr(self, field.name))
                # Empty lists contribute nothing
                if text: 
                    parts.append(text)
        return "(" + " ".join(parts) + ")"
