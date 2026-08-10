"""Deterministic topology-preserving Taubin-style mesh relaxation."""

import math
from typing import List, Sequence, Set, Tuple

from core.mesh import Point3, TriangleMesh


POSITIVE_COEFFICIENT_SCALE = 0.50
NEGATIVE_COEFFICIENT_SCALE = -0.53


def mesh_adjacency_and_fixed_vertices(
    mesh: TriangleMesh,
) -> Tuple[Tuple[Tuple[int, ...], ...], frozenset]:
    """Return stable unique adjacency and vertices on non-two-use edges."""

    if not isinstance(mesh, TriangleMesh):
        raise TypeError("mesh must be a TriangleMesh")
    neighbors: List[Set[int]] = [set() for _ in mesh.vertices]
    edge_incidence = {}
    for first, second, third in mesh.faces:
        for start, end in (
            (first, second), (second, third), (third, first)
        ):
            neighbors[start].add(end)
            neighbors[end].add(start)
            edge = (start, end) if start < end else (end, start)
            edge_incidence[edge] = edge_incidence.get(edge, 0) + 1
    fixed = set()
    for edge, incidence in edge_incidence.items():
        if incidence != 2:
            fixed.update(edge)
    return tuple(tuple(sorted(items)) for items in neighbors), frozenset(fixed)


def jacobi_laplacian_pass(
    vertices: Sequence[Point3],
    adjacency: Sequence[Sequence[int]],
    fixed_vertices: Set[int],
    coefficient: float,
) -> Tuple[Point3, ...]:
    """Apply one Jacobi pass using only the immutable input snapshot."""

    output = []
    for index, position in enumerate(vertices):
        neighbors = adjacency[index]
        if index in fixed_vertices or not neighbors or coefficient == 0.0:
            output.append(position)
            continue
        count = len(neighbors)
        average = tuple(
            math.fsum(vertices[item][axis] for item in neighbors) / count
            for axis in range(3)
        )
        updated = tuple(
            position[axis]
            + coefficient * (average[axis] - position[axis])
            for axis in range(3)
        )
        if not all(math.isfinite(value) for value in updated):
            raise ValueError("Smooth / Relax produced a non-finite vertex")
        output.append(updated)
    return tuple(output)


def smooth_relax(
    mesh: TriangleMesh,
    strength: float,
    iterations: int,
    preserve_boundary: bool = True,
) -> Tuple[TriangleMesh, int, int, float, float]:
    """Return an immutable two-pass relaxation and measured vertex counts."""

    if not isinstance(mesh, TriangleMesh):
        raise TypeError("mesh must be a TriangleMesh")
    if isinstance(strength, bool) or not isinstance(strength, (int, float)):
        raise TypeError("strength must be numeric")
    strength_value = float(strength)
    if not math.isfinite(strength_value) or not 0.0 <= strength_value <= 1.0:
        raise ValueError("strength must be between 0 and 1")
    if isinstance(iterations, bool) or not isinstance(iterations, int):
        raise TypeError("iterations must be an integer")
    if not 1 <= iterations <= 50:
        raise ValueError("iterations must be between 1 and 50")
    if not isinstance(preserve_boundary, bool):
        raise TypeError("preserve_boundary must be boolean")

    adjacency, detected_fixed = mesh_adjacency_and_fixed_vertices(mesh)
    fixed = set(detected_fixed) if preserve_boundary else set()
    movable_count = sum(
        bool(neighbors) and index not in fixed
        for index, neighbors in enumerate(adjacency)
    )
    positive = POSITIVE_COEFFICIENT_SCALE * strength_value
    negative = NEGATIVE_COEFFICIENT_SCALE * strength_value
    vertices = tuple(mesh.vertices)
    if strength_value != 0.0:
        for _ in range(iterations):
            vertices = jacobi_laplacian_pass(
                vertices, adjacency, fixed, positive
            )
            vertices = jacobi_laplacian_pass(
                vertices, adjacency, fixed, negative
            )
    output = TriangleMesh(vertices, tuple(mesh.faces))
    return output, len(fixed), movable_count, positive, negative
