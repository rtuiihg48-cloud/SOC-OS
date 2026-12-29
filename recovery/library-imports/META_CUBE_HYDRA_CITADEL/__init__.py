"""Python-importable alias for the source-preserving META-CUBE_HYDRA folder."""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

_source_dir = Path(__file__).resolve().parent.parent / "META-CUBE_HYDRA_CITADEL"
_modules = (
    ("distributed_swarm_compute", "01_distributed_swarm_compute.py"),
    ("verified_gossip_mesh", "02_verified_gossip_mesh.py"),
    ("adaptive_resource_scheduler", "03_adaptive_resource_scheduler.py"),
    ("verified_compute_layer", "04_verified_compute_layer.py"),
    ("persistent_intelligence_memory", "05_persistent_intelligence_memory.py"),
)
for _name, _file in _modules:
    _qualified = f"{__name__}.{_name}"
    _spec = spec_from_file_location(_qualified, _source_dir / _file)
    if _spec is None or _spec.loader is None:
        raise ImportError(f"Cannot load recovered source: {_file}")
    _loaded = module_from_spec(_spec)
    sys.modules[_qualified] = _loaded
    _spec.loader.exec_module(_loaded)

del _source_dir, _modules, _name, _file, _qualified, _spec, _loaded
