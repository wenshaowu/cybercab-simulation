from dataclasses import dataclass

@dataclass
class Assign:
    cab: int
    passenger: int

@dataclass
class Charge:
    cab: int
    station: int
    target_frac: float

@dataclass
class Reposition:
    cab: int
    node: int

# i'm not sure if we need this below
# Action = Assign | Charge | Reposition