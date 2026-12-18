#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import ast
import inspect
import unittest

from gavicore.models.core import ProcessDescription
from procodile import (
    FromMain,
    ProcessRegistry,
    Workflow,
    WorkflowStep,
    WorkflowStepRegistry,
)

from .test_workflow_step import f1, f2, f3, f4, f4_fail_ctx


class TestProcessRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = ProcessRegistry()

        @self.registry.main(
            id="first_step",
            inputs={"id": None},
            outputs={"a": None},
        )
        def first_step(id: str) -> str:
            return id

        @first_step.step(
            id="second_step",
            inputs={"id": FromMain(output="a")},
        )
        def second_step(id: str) -> str:
            return id

        self.first_step = first_step
        self.second_step = second_step

    def test_process_is_alias_for_main(self):
        self.assertIs(ProcessRegistry.process, ProcessRegistry.main)
        self.assertTrue(ProcessRegistry.main.__doc__)
        self.assertEqual(ProcessRegistry.process.__doc__, ProcessRegistry.main.__doc__)

    def test_process_has_its_own_attribute_docstring(self):
        [registry_class] = ast.parse(inspect.getsource(ProcessRegistry)).body
        assert isinstance(registry_class, ast.ClassDef)
        statements = registry_class.body

        # An attribute docstring is a string literal immediately after its assignment.
        for assignment, following in zip(statements, statements[1:], strict=False):
            match assignment, following:
                case (
                    ast.Assign(targets=[ast.Name(id="process")]),
                    ast.Expr(value=ast.Constant(value=str() as docstring)),
                ):
                    docstring = inspect.cleandoc(docstring)
                    self.assertTrue(docstring)
                    self.assertNotEqual(docstring, inspect.getdoc(ProcessRegistry.main))
                    break
        else:
            self.fail("ProcessRegistry.process is missing its attribute docstring")

    def test_len_and_contains(self):
        self.assertEqual(len(self.registry), 1)
        self.assertIn("first_step", self.registry)
        self.assertNotIn("missing", self.registry)

    def test_getitem_returns_workflow_description(self):
        description = self.registry["first_step"]

        self.assertIsInstance(description, ProcessDescription)
        self.assertEqual(description.id, "first_step")
        self.assertEqual(set(description.inputs or {}), {"id"})
        self.assertEqual(set(description.outputs or {}), {"return_value"})

    def test_get_method(self):
        description = self.registry.get("first_step")
        missing = self.registry.get("missing")

        self.assertIsInstance(description, ProcessDescription)
        self.assertIsNone(missing)

    def test_get_workflows(self):
        wfs = self.registry.workflows()

        self.assertEqual(list(wfs), ["first_step"])
        workflow = wfs["first_step"]
        self.assertIs(workflow, self.registry.get_workflow("first_step"))
        with self.assertRaises(TypeError):
            wfs["other"] = workflow
        self.assertIsInstance(workflow.registry, WorkflowStepRegistry)
        self.assertIsInstance(workflow.registry.main["first_step"], WorkflowStep)
        self.assertIsInstance(
            workflow.registry.steps["second_step"]["step"], WorkflowStep
        )
        self.assertEqual(
            workflow.registry.steps["second_step"]["dependencies"],
            {"id": {"output": "a", "type": "from_main"}},
        )

    def test_iteration_yields_keys(self):
        keys = list(self.registry)
        self.assertEqual(keys, ["first_step"])

    def test_values_yield_process_descriptions(self):
        values = list(self.registry.values())

        self.assertEqual(len(values), 1)
        self.assertIsInstance(values[0], ProcessDescription)

    def test_items_yield_process_id_and_description(self):
        items = list(self.registry.items())

        self.assertEqual(len(items), 1)
        process_id, description = items[0]

        self.assertEqual(process_id, "first_step")
        self.assertIsInstance(description, ProcessDescription)

    def test_get_workflow_returns_workflow(self):
        wf = self.registry.get_workflow("first_step")

        self.assertIsInstance(wf, Workflow)
        self.assertEqual(wf.id, "first_step")

    def test_workflow_without_steps_returns_main_interface(self):
        registry = ProcessRegistry()

        @registry.process(id="main")
        def main(x: int) -> int:
            return x

        self.assertEqual(registry["main"], main.main_step.description)

    def test_description_reflects_late_step_registration(self):
        registry = ProcessRegistry()

        @registry.main(id="pipeline", outputs={"initial": None})
        def main(value: int) -> int:
            return value

        before = registry["pipeline"]

        @main.step(id="double", inputs={"value": FromMain(output="initial")})
        def double(value: int) -> int:
            return value * 2

        self.assertEqual(set(before.outputs or {}), {"initial"})
        self.assertEqual(set(registry["pipeline"].outputs or {}), {"return_value"})

    def test_description_does_not_share_mutable_step_metadata(self):
        description = self.registry["first_step"]
        assert description.inputs is not None
        assert description.outputs is not None
        description.inputs["id"].title = "modified input"
        description.outputs["return_value"].title = "modified output"

        fresh = self.registry["first_step"]
        assert fresh.inputs is not None
        assert fresh.outputs is not None
        self.assertNotEqual(fresh.inputs["id"].title, "modified input")
        self.assertNotEqual(fresh.outputs["return_value"].title, "modified output")

    def test_description_validates_step_dependencies(self):
        @self.first_step.step(id="invalid", inputs={"value": FromMain("missing")})
        def invalid(value: str) -> str:
            return value

        with self.assertRaisesRegex(ValueError, "missing"):
            _ = self.registry["first_step"]

    def test_register(self):
        registry = ProcessRegistry()

        self.assertEqual(None, registry.get("f1"))
        self.assertEqual([], list(registry.keys()))

        # use as no-arg decorator
        registry.process(f1)
        self.assertEqual(1, len(registry))
        self.assertEqual(["tests.test_workflow_step:f1"], list(registry.keys()))

        # use as decorator with args
        registry.process(id="f2")(f2)
        self.assertEqual(2, len(registry))
        self.assertEqual(["tests.test_workflow_step:f1", "f2"], list(registry.keys()))

        # use as function
        registry.process(f3, id="my_fn3")
        self.assertEqual(3, len(registry))
        self.assertEqual(
            ["tests.test_workflow_step:f1", "f2", "my_fn3"], list(registry.keys())
        )

        # use JobContext
        registry.process(f4, id="func4_with_job_ctx")
        self.assertEqual(4, len(registry))
        self.assertEqual(
            ["tests.test_workflow_step:f1", "f2", "my_fn3", "func4_with_job_ctx"],
            [description.id for description in registry.values()],
        )

        # use 2 JobContext
        with self.assertRaises(ValueError):
            registry.process(f4_fail_ctx, id="f4_fail_ctx_with_2_job_ctx")
        self.assertEqual(4, len(registry))

        with self.assertRaises(KeyError):
            _ = registry["f4_fail_ctx_with_2_job_ctx"]

        self.assertEqual(
            ["tests.test_workflow_step:f1", "f2", "my_fn3", "func4_with_job_ctx"],
            list(registry.keys()),
        )
