"""Home Gym PT exercise engine: from a written exercise and a rigged character to a finished, checked, playable exercise.

The parts, in the order they are used (``docs/ARCHITECTURE.md`` explains them, ``tools/dependency_map.py`` lists what each one needs):

* exercise generation     ``press`` (key poses and timing to joint targets and the dumbbell's path), ``a41`` (import of earlier work)
* anatomical solving      ``adapter`` (landmarks of one character), ``thorax``, ``girdle``, ``arm``, ``muscle_layer``, ``ownership``
* deformation solving     ``lattice``, ``tissue``, ``skin_layer``, ``hand_tissue``, ``grip``, ``garment``, ``repair``, ``runtime``
* deformation evaluation  ``deform``, ``stage``, ``case``, ``meshops``, ``regions``, ``diagnosis``, ``axilla``, ``correctives``, ``smoothing``
* verification            ``checks`` and ``coverage`` (what was looked at), ``*_checks``, ``reference`` (independent studies)
* export and playback     ``gltf``, ``export``, ``inspection``, ``player``

``skeleton``, ``rotations``, ``isb``, ``adapt``, ``biomech``, ``contact``, ``ik``, ``exercise``, ``equipment``, ``muscles`` and ``verify`` come from
v0.2 and are unchanged, so that its results can be made again.

The package loads with numpy alone and never imports Blender. It never writes to a character file; everything it produces is a DRAFT until
the owner approves it.
"""

__version__ = "0.3.0-dev"
