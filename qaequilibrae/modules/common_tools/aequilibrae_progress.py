"""Temporary QGIS workaround for AequilibraE 2.0.0rc2's Cython Bar."""


def patch_aequilibrae2_progress_bar():
    from aequilibrae import __version__

    if __version__ != "2.0.0rc2":
        return

    from aequilibrae.utils.cython import bar
    from aequilibrae.utils.python_signal import PythonSignal
    from qgis.PyQt.QtCore import pyqtSignal

    # Bar constructs an unbound pyqtSignal and crashes on its first emit().
    # Use console progress for Bar only; leave QObject signals alone.
    # TODO(progress rework): remove this shim once Bar(total=1).finish() works
    # in a fresh QGIS process without importing the plugin.
    if bar.SIGNAL is pyqtSignal:
        bar.SIGNAL = PythonSignal
