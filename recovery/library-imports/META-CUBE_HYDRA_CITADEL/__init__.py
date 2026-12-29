"""Load numbered, provenance-preserving HYDRA source files as package modules.

Original Library filenames retain their numeric prefixes. This loader exposes
stable Python module names while preserving those source filenames verbatim.
"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_MODULE_FILES = (
    ("distributed_swarm_compute", "01_distributed_swarm_compute.py"),
    ("verified_gossip_mesh", "02_verified_gossip_mesh.py"),
    ("adaptive_resource_scheduler", "03_adaptive_resource_scheduler.py"),
    ("verified_compute_layer", "04_verified_compute_layer.py"),
    ("persistent_intelligence_memory", "05_persistent_intelligence_memory.py"),
)

_package_dir = Path(__file__).resolve().parent
for _module_name, _filename in _MODULE_FILES:
    _qualified_name = f"{__name__}.{_module_name}"
    _spec = spec_from_file_location(_qualified_name, _package_dir / _filename)
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Cannot load recovered module: {_filename}")
    _module = module_from_spec(_spec)
    sys.modules[_qualified_name] = _module
    _spec.loader.exec_module(_module)

del _module_name, _filename, _qualified_name, _spec, _module, _package_dir
