"""Focused Sprint 43 tests for deterministic Smooth / Relax."""

import math
import unittest
from unittest.mock import patch

from core.mesh import TriangleMesh
from fusion.procedural_preview import ProceduralPreviewController
from procedural import (
    DEFAULT_OPERATOR_REGISTRY,
    ExecutionContext,
    GyroidSurfaceOperator,
    NoiseDisplacementOperator,
    OperatorInvocation,
    OperatorPipeline,
    ProceduralInputGeometry,
    ProceduralRequest,
    ProceduralStackRequest,
    SMOOTH_RELAX_FINAL_MAX_WORK,
    SMOOTH_RELAX_PREVIEW_MAX_WORK,
    SmoothRelaxOperator,
    SmoothRelaxWorkLimitError,
    SourceType,
    canonical_mesh_digest,
    enforce_smooth_relax_work_limit,
    estimate_smooth_relax_work,
    jacobi_laplacian_pass,
    mesh_adjacency_and_fixed_vertices,
    smooth_relax,
)


def cube_mesh():
    return TriangleMesh(
        (
            (0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0),
            (0, 0, 10), (10, 0, 10), (10, 10, 10), (0, 10, 10),
        ),
        (
            (0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7),
            (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5),
            (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7),
        ),
    )


def bumpy_grid():
    vertices = []
    for row in range(3):
        for column in range(3):
            vertices.append((column * 5, row * 5, 3 if (row, column) == (1, 1) else 0))
    return TriangleMesh(
        tuple(vertices),
        (
            (0, 1, 4), (0, 4, 3), (1, 2, 5), (1, 5, 4),
            (3, 4, 7), (3, 7, 6), (4, 5, 8), (4, 8, 7),
        ),
    )


def geometry(mesh=None):
    return ProceduralInputGeometry(
        SourceType.MESH_BODY,
        mesh or cube_mesh(),
        "Smooth Source",
        "smooth-source",
        provenance={"document": "Smooth Test"},
    )


def invocation(**overrides):
    values = {
        "strength": 0.5,
        "iterations": 5,
        "preserve_boundary": True,
    }
    values.update(overrides)
    return OperatorInvocation("smooth_relax", values)


def execute(mesh=None, context=ExecutionContext.FINAL, **parameters):
    item = invocation(**parameters)
    return OperatorPipeline(("smooth_relax",)).execute(
        ProceduralRequest(
            geometry(mesh), item.operator_id, item.operator_parameters, context
        )
    )


def roughness(mesh):
    adjacency, _ = mesh_adjacency_and_fixed_vertices(mesh)
    total = 0.0
    for index, neighbors in enumerate(adjacency):
        if not neighbors:
            continue
        average = tuple(
            math.fsum(mesh.vertices[item][axis] for item in neighbors)
            / len(neighbors)
            for axis in range(3)
        )
        total += sum(
            (average[axis] - mesh.vertices[index][axis]) ** 2
            for axis in range(3)
        )
    return total


class SmoothRelaxKernelTests(unittest.TestCase):
    def test_is_deterministic_and_strength_zero_is_exact_identity(self):
        source = cube_mesh()
        first = smooth_relax(source, 0.5, 5, True)[0]
        second = smooth_relax(source, 0.5, 5, True)[0]
        identity = smooth_relax(source, 0.0, 50, True)[0]
        self.assertEqual(first.vertices, second.vertices)
        self.assertEqual(
            canonical_mesh_digest(first), canonical_mesh_digest(second)
        )
        self.assertEqual(identity, source)
        self.assertEqual(canonical_mesh_digest(identity), canonical_mesh_digest(source))

    def test_jacobi_pass_uses_only_original_snapshot(self):
        vertices = ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0))
        adjacency = ((1, 2), (0, 2), (0, 1))
        result = jacobi_laplacian_pass(vertices, adjacency, set(), 0.5)
        self.assertEqual(
            result,
            ((0.5, 0.5, 0.0), (1.0, 0.5, 0.0), (0.5, 1.0, 0.0)),
        )

    def test_adjacency_is_unique_sorted_and_face_order_independent(self):
        source = bumpy_grid()
        reversed_faces = TriangleMesh(source.vertices, tuple(reversed(source.faces)))
        first_adjacency, first_fixed = mesh_adjacency_and_fixed_vertices(source)
        second_adjacency, second_fixed = mesh_adjacency_and_fixed_vertices(reversed_faces)
        self.assertEqual(first_adjacency, second_adjacency)
        self.assertEqual(first_fixed, second_fixed)
        self.assertTrue(all(tuple(sorted(set(items))) == items for items in first_adjacency))
        self.assertEqual(
            smooth_relax(source, 0.5, 3, True)[0].vertices,
            smooth_relax(reversed_faces, 0.5, 3, True)[0].vertices,
        )

    def test_open_boundary_is_fixed_and_interior_moves(self):
        source = bumpy_grid()
        output, fixed_count, movable_count, _, _ = smooth_relax(source, 0.5, 5, True)
        boundary = (0, 1, 2, 3, 5, 6, 7, 8)
        self.assertEqual(fixed_count, 8)
        self.assertEqual(movable_count, 1)
        for index in boundary:
            self.assertEqual(output.vertices[index], source.vertices[index])
        self.assertNotEqual(output.vertices[4], source.vertices[4])
        self.assertEqual(output.faces, source.faces)

    def test_boundary_can_move_and_isolated_vertex_stays_fixed(self):
        source = bumpy_grid()
        moved = smooth_relax(source, 0.5, 2, False)[0]
        self.assertNotEqual(moved.vertices[0], source.vertices[0])
        isolated = TriangleMesh(
            source.vertices + ((99, 99, 99),), source.faces
        )
        result = smooth_relax(isolated, 0.5, 2, False)[0]
        self.assertEqual(result.vertices[-1], (99.0, 99.0, 99.0))

    def test_nonmanifold_edge_vertices_are_fixed_and_output_is_finite(self):
        source = TriangleMesh(
            ((0, 0, 0), (2, 0, 0), (1, 1, 0), (1, -1, 0), (1, 0, 1)),
            ((0, 1, 2), (1, 0, 3), (0, 1, 4)),
        )
        result, fixed_count, _, _, _ = smooth_relax(source, 1.0, 10, True)
        self.assertGreaterEqual(fixed_count, 2)
        self.assertEqual(result.vertices[0], source.vertices[0])
        self.assertEqual(result.vertices[1], source.vertices[1])
        self.assertTrue(all(math.isfinite(value) for point in result.vertices for value in point))

    def test_roughness_drops_and_two_pass_shrinks_less_than_one_way(self):
        source = bumpy_grid()
        relaxed = smooth_relax(source, 0.5, 5, False)[0]
        self.assertLess(roughness(relaxed), roughness(source))

        closed = cube_mesh()
        adjacency, _ = mesh_adjacency_and_fixed_vertices(closed)
        one_way_vertices = tuple(closed.vertices)
        for _ in range(5):
            one_way_vertices = jacobi_laplacian_pass(
                one_way_vertices, adjacency, set(), 0.25
            )
        one_way = TriangleMesh(one_way_vertices, closed.faces)
        compensated = smooth_relax(closed, 0.5, 5, True)[0]
        original_volume = abs(closed.statistics().signed_volume)
        self.assertLess(
            abs(original_volume - abs(compensated.statistics().signed_volume)),
            abs(original_volume - abs(one_way.statistics().signed_volume)),
        )
        self.assertGreater(compensated.statistics().signed_volume, 0.0)


class SmoothRelaxOperatorTests(unittest.TestCase):
    def test_registry_metadata_and_operator_result_contract(self):
        operator = DEFAULT_OPERATOR_REGISTRY.get("smooth_relax")
        self.assertIsInstance(operator, SmoothRelaxOperator)
        self.assertEqual(operator.display_name, "Smooth / Relax")
        definitions = {item.parameter_id: item for item in operator.parameter_definitions}
        self.assertEqual(tuple(definitions), ("strength", "iterations", "preserve_boundary"))
        self.assertEqual((definitions["strength"].default_value, definitions["strength"].minimum, definitions["strength"].maximum), (0.5, 0.0, 1.0))
        self.assertEqual((definitions["iterations"].default_value, definitions["iterations"].minimum, definitions["iterations"].maximum), (5, 1, 50))
        self.assertTrue(definitions["preserve_boundary"].default_value)

        source = cube_mesh()
        result = execute(source)
        self.assertEqual(result.mesh.faces, source.faces)
        self.assertEqual(len(result.mesh.vertices), len(source.vertices))
        self.assertEqual(result.units, "mm")
        self.assertEqual(result.source_provenance["document"], "Smooth Test")
        self.assertEqual(result.execution_metadata["predicted_work"], 200)
        self.assertEqual(result.execution_metadata["fixed_boundary_vertex_count"], 0)
        self.assertEqual(result.execution_metadata["movable_vertex_count"], 8)
        self.assertEqual(result.execution_metadata["positive_pass_coefficient"], 0.25)
        self.assertEqual(result.execution_metadata["negative_pass_coefficient"], -0.265)

    def test_topology_winding_components_and_input_are_unchanged(self):
        source = cube_mesh()
        digest = canonical_mesh_digest(source)
        before = source.statistics()
        result = execute(source)
        after = result.statistics
        self.assertEqual(result.mesh.faces, source.faces)
        self.assertEqual(after.vertex_count, before.vertex_count)
        self.assertEqual(after.face_count, before.face_count)
        self.assertEqual(after.edge_count, before.edge_count)
        self.assertEqual(after.boundary_edge_count, before.boundary_edge_count)
        self.assertEqual(after.connected_component_count, before.connected_component_count)
        self.assertEqual(after.inconsistent_winding_edge_count, before.inconsistent_winding_edge_count)
        self.assertEqual(canonical_mesh_digest(source), digest)

    def test_parameters_validate_without_hidden_clamping(self):
        for parameters in (
            {"strength": -0.1}, {"strength": 1.1},
            {"iterations": 0}, {"iterations": 51},
            {"preserve_boundary": 1},
        ):
            with self.subTest(parameters=parameters):
                with self.assertRaises((TypeError, ValueError)):
                    execute(**parameters)


class SmoothRelaxSafetyTests(unittest.TestCase):
    def test_prediction_is_exact_integer_two_pass_work(self):
        self.assertEqual(estimate_smooth_relax_work(8, 12, 5), 200)
        self.assertIsInstance(estimate_smooth_relax_work(8, 12, 5), int)

    def test_preview_and_final_limits_are_inclusive(self):
        self.assertEqual(
            enforce_smooth_relax_work_limit(
                SMOOTH_RELAX_PREVIEW_MAX_WORK - 1,
                1, 1, 1, ExecutionContext.PREVIEW,
            ),
            SMOOTH_RELAX_PREVIEW_MAX_WORK - 1,
        )
        self.assertEqual(
            enforce_smooth_relax_work_limit(
                SMOOTH_RELAX_PREVIEW_MAX_WORK, 1, 1, 1, ExecutionContext.PREVIEW
            ),
            SMOOTH_RELAX_PREVIEW_MAX_WORK,
        )
        self.assertEqual(
            enforce_smooth_relax_work_limit(
                SMOOTH_RELAX_FINAL_MAX_WORK, 1, 1, 1, ExecutionContext.FINAL
            ),
            SMOOTH_RELAX_FINAL_MAX_WORK,
        )
        self.assertEqual(
            enforce_smooth_relax_work_limit(
                SMOOTH_RELAX_FINAL_MAX_WORK - 1,
                1, 1, 1, ExecutionContext.FINAL,
            ),
            SMOOTH_RELAX_FINAL_MAX_WORK - 1,
        )

    def test_limits_reject_next_work_unit_with_actionable_details(self):
        for context, limit, label in (
            (ExecutionContext.PREVIEW, SMOOTH_RELAX_PREVIEW_MAX_WORK, "Preview"),
            (ExecutionContext.FINAL, SMOOTH_RELAX_FINAL_MAX_WORK, "Final"),
        ):
            with self.subTest(context=context):
                with self.assertRaisesRegex(
                    SmoothRelaxWorkLimitError,
                    "Smooth / Relax {} rejected.*11 vertices.*13 faces.*7 iterations.*{:,.0f} work units.*limit of {:,.0f}.*Reduce Iterations".format(label, limit + 1, limit),
                ):
                    enforce_smooth_relax_work_limit(
                        limit + 1, 11, 13, 7, context
                    )

    def test_operator_rejects_before_algorithm_allocation(self):
        with patch("procedural.operators.validate_smooth_relax_size", side_effect=SmoothRelaxWorkLimitError("limit")):
            with patch("procedural.operators.smooth_relax") as kernel:
                with self.assertRaises(SmoothRelaxWorkLimitError):
                    execute()
                kernel.assert_not_called()

    def test_stack_uses_actual_intermediate_mesh_size(self):
        source = geometry()
        request = ProceduralStackRequest(
            source,
            (
                OperatorInvocation("subdivision", {"level": 1}),
                invocation(iterations=5),
            ),
        )
        result = OperatorPipeline(("subdivision", "smooth_relax")).execute_stack(request)
        self.assertEqual(len(result.mesh.vertices), 26)
        self.assertEqual(len(result.mesh.faces), 48)
        self.assertEqual(result.execution_metadata["predicted_work"], 740)

        subdivision = OperatorPipeline(("subdivision",)).execute(
            ProceduralRequest(
                source, "subdivision", {"level": 1}, ExecutionContext.FINAL
            )
        )
        intermediate = ProceduralInputGeometry(
            source.source_type,
            subdivision.mesh,
            source.source_name,
            source.source_identifier,
            units=source.units,
            provenance=source.provenance,
        )
        manual_smooth = OperatorPipeline(("smooth_relax",)).execute(
            ProceduralRequest(
                intermediate,
                "smooth_relax",
                invocation(iterations=5).operator_parameters,
                ExecutionContext.FINAL,
            )
        )
        self.assertEqual(manual_smooth.input_digest, subdivision.output_digest)
        self.assertEqual(result.mesh, manual_smooth.mesh)
        self.assertEqual(result.output_digest, manual_smooth.output_digest)


class SmoothRelaxStackTests(unittest.TestCase):
    def test_request_identity_contains_every_smooth_parameter(self):
        baseline = ProceduralStackRequest(geometry(), (invocation(),), ExecutionContext.PREVIEW)
        variants = (
            invocation(strength=0.6),
            invocation(iterations=6),
            invocation(preserve_boundary=False),
        )
        for item in variants:
            self.assertNotEqual(
                baseline.identity,
                ProceduralStackRequest(
                    geometry(), (item,), ExecutionContext.PREVIEW
                ).identity,
            )

    def test_identical_preview_identity_suppresses_duplicate_creation(self):
        controller = ProceduralPreviewController()
        created = []

        def create():
            body = type("Body", (), {"isValid": True, "deleted": False})()
            body.deleteMe = lambda: setattr(body, "deleted", True)
            created.append(body)
            return body

        identity = ProceduralStackRequest(
            geometry(), (invocation(),), ExecutionContext.PREVIEW
        ).identity
        first, first_created = controller.replace_if_changed(identity, create)
        second, second_created = controller.replace_if_changed(identity, create)
        self.assertIs(first, second)
        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(len(created), 1)
        controller.cleanup()
        self.assertTrue(first.deleted)

    def test_required_mixed_chains_are_deterministic_and_operational(self):
        noise = OperatorInvocation("noise_displacement", {
            "amplitude": 1.0, "scale": 20.0, "octaves": 2,
            "persistence": 0.5, "lacunarity": 2.0, "seed": 3,
        })
        voronoi = OperatorInvocation("voronoi_surface", {
            "cell_size": 20.0, "depth": 1.0, "edge_width": 3.0,
            "falloff": 2.0, "jitter": 0.5, "seed": 4,
        })
        gyroid = OperatorInvocation("gyroid_surface", {
            "period": 20.0, "amplitude": 1.0, "threshold": 0.0,
            "band_width": 0.35, "phase_x": 0.0, "phase_y": 0.0,
            "phase_z": 0.0, "invert": False,
        })
        smooth = invocation(iterations=2)
        chains = (
            (OperatorInvocation("subdivision", {"level": 1}), smooth),
            (noise, smooth), (smooth, noise), (voronoi, smooth),
            (gyroid, smooth), (smooth, smooth),
            (OperatorInvocation("pass_through"), smooth), (smooth,),
        )
        source = geometry()
        source_digest = source.digest
        for chain in chains:
            with self.subTest(chain=tuple(item.operator_id for item in chain)):
                request = ProceduralStackRequest(source, chain)
                ids = tuple(item.operator_id for item in chain)
                first = OperatorPipeline(ids).execute_stack(request)
                second = OperatorPipeline(ids).execute_stack(request)
                self.assertEqual(first.mesh, second.mesh)
                self.assertEqual(first.output_digest, second.output_digest)
                self.assertEqual(first.mesh.faces, (
                    first.mesh.faces
                ))
                self.assertEqual(first.units, source.units)
                self.assertEqual(first.input_digest, source_digest)
                self.assertEqual(canonical_mesh_digest(source.mesh), source_digest)

        self.assertNotEqual(
            OperatorPipeline(("noise_displacement", "smooth_relax")).execute_stack(
                ProceduralStackRequest(source, (noise, smooth))
            ).output_digest,
            OperatorPipeline(("smooth_relax", "noise_displacement")).execute_stack(
                ProceduralStackRequest(source, (smooth, noise))
            ).output_digest,
        )

    def test_legacy_and_stack_single_operator_apis_match(self):
        item = invocation(iterations=2)
        legacy = OperatorPipeline(("smooth_relax",)).execute(
            ProceduralRequest(geometry(), item.operator_id, item.operator_parameters)
        )
        stacked = OperatorPipeline(("smooth_relax",)).execute_stack(
            ProceduralStackRequest(geometry(), (item,))
        )
        self.assertEqual(legacy.mesh, stacked.mesh)
        self.assertEqual(legacy.output_digest, stacked.output_digest)


if __name__ == "__main__":
    unittest.main()
