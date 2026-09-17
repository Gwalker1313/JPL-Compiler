from dataclasses import dataclass
from ast_nodes.commands import Command

@dataclass
class Program:
    commands: list[Command]