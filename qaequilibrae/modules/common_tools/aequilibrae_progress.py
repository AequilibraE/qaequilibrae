"""Work around the AequilibraE 2.0rc2 progress bar bug inside QGIS."""


def configure_cython_progress():
    from aequilibrae import __version__
    from aequilibrae.utils.cython import bar
    from aequilibrae.utils.python_signal import PythonSignal
    from qgis.PyQt.QtCore import pyqtSignal

    # Bar is not a QObject. Its constructor calls SIGNAL directly, so a Qt
    # signal descriptor cannot be bound. Leave the library's QObject signals alone.
    if __version__ == "2.0.0rc2" and bar.SIGNAL is pyqtSignal:
        bar.SIGNAL = PythonSignal
