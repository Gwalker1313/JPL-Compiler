from tokentype import Type


class Token:
    def __init__(self, substring, enum, loc):
        self.substring = substring
        self.type = Type(enum).name
        self.loc = loc
