#  Copyright (c) 2025-2026 by the Eozilla team and contributors
#  Permissions are hereby granted under the terms of the Apache 2.0 License:
#  https://opensource.org/license/apache-2-0.

import datetime

from appligator import Generator, __version__
from procodile import ProcessRegistry

from .config import AirflowConfig
from .models import ResourceRequirements

DEFAULT_IMAGE_NAME = "appligator_workflow_image:v1"
"""Default container image for generated DAGs."""


class AirflowGenerator(Generator[AirflowConfig]):
    """
    Generate Airflow 3+ DAGs from the given process registry.

    WARNING: This generator is under development and subject to change anytime.

    Writes one DAG file per registry process to `--dags-folder`.
    With `--no-skip-build`, it also builds the Docker image the DAGs run in.
    """

    config_type = AirflowConfig

    def generate(self, registry: ProcessRegistry, /, config: AirflowConfig) -> None:
        """Write DAG files from the resolved registry and optionally build the image."""
        from .gen_image import gen_image
        from .gen_workflow_dag import gen_workflow_dag

        image = config.image_name or DEFAULT_IMAGE_NAME
        resource_values = {
            "cpu_request": config.cpu_request,
            "memory_request": config.memory_request,
            "cpu_limit": config.cpu_limit,
            "memory_limit": config.memory_limit,
        }
        resources = (
            ResourceRequirements(**resource_values)
            if any(resource_values.values())
            else None
        )

        config.dags_folder.mkdir(exist_ok=True)
        multi = len(registry) > 1
        for process_id in registry:
            file_stem = config.dag_name or process_id
            if config.dag_name and multi:
                file_stem = f"{config.dag_name}_{process_id}"
            workflow_registry = registry.get_workflow(process_id).registry
            # TODO: implement this better later
            if not config.skip_build:
                image = gen_image(
                    workflow_registry,
                    image_name=image,
                    use_local_packages=True,
                )
            dag_code = gen_workflow_dag(
                dag_id=process_id,
                registry=workflow_registry,
                image=image,
                env_from_secrets=config.secret_names or None,
                resources=resources,
                pvc_mounts=config.pvc_mounts or None,
                config_map_mounts=config.config_map_mounts or None,
                node_selector=config.node_selector or None,
                tolerations=config.tolerations or None,
            )
            dag_file = config.dags_folder / f"{file_stem}.py"
            with dag_file.open("w", encoding="utf-8") as stream:
                stream.write(
                    f"# WARNING - THIS IS GENERATED CODE\n"
                    f"#   Generator: Eozilla Appligator v{__version__}\n"
                    f"#        Date: {datetime.datetime.now().isoformat()}\n"
                    f"\n"
                    f"{dag_code}"
                )


generator = AirflowGenerator()
"""The Airflow generator registered with Appligator."""
