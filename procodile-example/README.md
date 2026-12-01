# Eozilla Procodile Example

An application example that demonstrates the usage of the 
Eozilla Procodile framework.

After installing the example package, load its process registry by name.

```python
from procodile import ProcessRegistry

registry = ProcessRegistry.resolve_reference("procodile-example")
```

The package registers this name in the `eozilla.procodile.process_registries`
entry-point group.

Build and run the image

```commandline
cd ..
docker build -f procodile-example/Dockerfile -t procodile-example-v1 .
docker run procodile-example-v1 procodile-example --help
docker run -it procodile-example-v1 /bin/bash
```
