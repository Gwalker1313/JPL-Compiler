from tokentype import Type

# Precompute type names for performance
_TOKEN_TYPE_NAMES = {member.value: member.name for member in Type}

class Token:
    def __init__(self, substring, enum, loc):
        self.substring = substring
        self.type = _TOKEN_TYPE_NAMES[enum]
        self.loc = loc
