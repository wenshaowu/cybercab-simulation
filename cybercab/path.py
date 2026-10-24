# need to import core data types (cybercab/types.py) - dataclass Edge 
from types import Edge, Location, NodeLoc, EdgeLoc
from dataclasses import dataclass

# path dataclass
#   search algorithms output: Path | None
#                             None = no path, never returns empty Path
#   nodes may contain virtual node ids (-) inside the route planner only
@dataclass
class Path:
    # initializer with five parameters
    def __init__(self, nodes: list[int], edges: list[Edge], 
                 time_s: float, energy_kwh: float, expanded: int):
        self.nodes = nodes
        self.edges = edges
        self.time_s = time_s
        self.energy_kwh = energy_kwh
        self.expanded = expanded

# route dataclass
@dataclass
class Route:
    def __init__(self, steps: list[tuple[Edge, float]], time_s: float, energy_kwh: float):
        self.steps = list[tuple[Edge, float]]       # tuple[street, km]
        self.time_s = time_s
        self.energy_kwh = energy_kwh

# step_cost function
# INPUT: street (edge)
# OUTPUT: time, energy
# PURPOSE: computes the time it takes and the total energy consumed
#          for a cab to travel a street
def step_cost(edge: Edge, km: float) -> tuple[float, float]:
    # time = travel_time *  street_length
    time_cost = edge.travel_time_s * km / edge.length_km
    # energy = energy * street_length
    energy_cost = edge.energy_kwh * km / edge.length_km
    return tuple[time_cost, energy_cost]

# make_route function
# INPUT: all steps of a route
# OUTPUT: a Route -> steps, step_cost
# PURPOSE: instantiates a Route class object
def make_route(steps: list[tuple[Edge, float]]) -> Route:
    # cab is already at destination == no steps
    if steps == []:
        return Route(steps, 0, 0)
    
    cost = 0
    for step in steps:
        cost += step_cost(step[0])
    # return Route(steps, time_s, energy_kwh)
    return Route(steps, cost[0], cost[1])

# path_to_steps function
# INPUT: a Path
# OUTPUT: steps of a Path (Edge, street length in km)
# PURPOSE: converts from Path class object to all steps of that Path
def path_to_steps(path: Path) -> list[tuple[Edge, float]]:
    steps = []
    for e in Path.edges:
        steps.append((e, e.length_km))
    return steps


# step_end function
# INPUT: street, distance (edge, km)
# OUTPUT: Location
# PURPOSE: where a step ends
def step_end(edge: Edge, km: float) -> Location:
    if km == edge.length_km:
        return NodeLoc(edge.v)
    else:
        return EdgeLoc(edge.u, edge.v, km)

# location_xy function
# INPUT: graph, Location
# OUTPUT: x,y coordinates of a location
# PURPOSE: finds a point on a street
def location_xy(graph, loc: Location) -> tuple[float, float]:
    return graph.coords