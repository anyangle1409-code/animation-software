"""Home Gym PT exercise animation engine.

Layered, model-independent exercise animation and verification engine.

Layers (each module depends only on the ones above it):

1. ``skeleton``     skeleton and rest frames (source of truth), forward kinematics
2. ``isb``          ISB anatomical coordinate systems and joint-angle decompositions
3. ``biomech``      joint limits and the shoulder-girdle rhythm rules
4. ``ik``           constrained inverse kinematics (arm chain + girdle coupling)
5. ``exercise``     JSON exercise definitions -> per-frame poses
6. ``equipment``    equipment and hand/contact constraints
7. ``muscles``      invisible muscle map (origins, insertions, via points, lengths)
8. ``verify``       per-frame verification and validation-status levels

Blender-specific work (bake, mesh checks, GLB export and fidelity) lives in
``engine/tools`` and only talks to this package through JSON files.

The engine never writes to a model checkpoint. It produces motion JSON; the
Blender tools apply that motion to a *copy* under a new name.
"""

__version__ = "0.3.0-dev"
