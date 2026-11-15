# need to import core data types (cybercab/types.py) - dataclass Edge
from cybercab.types import Edge, Location, NodeLoc, EdgeLoc
from dataclasses import dataclass

# path dataclass
#   search algorithms output: Path | None
#                             None = no path, never returns empty Path
@dataclass
class Path:
    # five parameters
    nodes: list[int]
    edges: list[Edge]
    time_s: float
    energy_kwh: float
    expanded: int

# route dataclass
@dataclass
class Route:
    steps: list[tuple[Edge, float]]       # tuple[street, mi]
    time_s: float
    energy_kwh: float

# step_cost function
# INPUT: street (edge)
# OUTPUT: time, energy
# PURPOSE: computes the time it takes and the total energy consumed
#          for a cab to travel a street
def step_cost(edge: Edge, mi: float) -> tuple[float, float]:
    # time = travel_time *  street_length
    time_cost = edge.travel_time_s * mi / edge.length_mi
    # energy = energy * street_length
    energy_cost = edge.energy_kwh * mi / edge.length_mi
    return (time_cost, energy_cost)

# make_route function
# INPUT: all steps of a route
# OUTPUT: a Route -> steps, step_cost
# PURPOSE: instantiates a Route class object
def make_route(steps: list[tuple[Edge, float]]) -> Route:
    # cab is already at destination == no steps
    if steps == []:
        return Route(steps, 0, 0)

    time_s = 0
    energy_kwh = 0
    for step in steps:
        t, e = step_cost(step[0], step[1])
        time_s += t
        energy_kwh += e
    # return Route(steps, time_s, energy_kwh)
    return Route(steps, time_s, energy_kwh)

# path_to_steps function
# INPUT: a Path
# OUTPUT: steps of a Path (Edge, street length in mi)
# PURPOSE: converts from Path class object to all steps of that Path
def path_to_steps(path: Path) -> list[tuple[Edge, float]]:
    steps = []
    for e in path.edges:
        steps.append((e, e.length_mi))
    return steps


# step_end function
# INPUT: street, distance (edge, mi)
# OUTPUT: Location
# PURPOSE: where a step ends
def step_end(edge: Edge, mi: float) -> Location:
    if mi >= edge.length_mi - 1e-9: # to solve floating point precision issues
        return NodeLoc(edge.v)
    elif edge.u < edge.v: # cab from different direction, so we need to reverse the edge
        return EdgeLoc(edge.u, edge.v, mi)
    else:
        return EdgeLoc(edge.v, edge.u, edge.length_mi - mi)

# location_xy function
# INPUT: graph, Location
# OUTPUT: x,y coordinates of a location
# PURPOSE: finds a point on a street
def location_xy(graph, loc: Location) -> tuple[float, float]:
    if isinstance(loc, NodeLoc):
        return graph.coords(loc.node)
    x_u, y_u = graph.coords(loc.u) # start
    x_v, y_v = graph.coords(loc.v) # end
    f = loc.s_mi / graph.edge(loc.u, loc.v).length_mi # fraction of distance
    return (x_u + (x_v - x_u) * f, y_u + (y_v - y_u) * f) # actual coordinates