"""CLIP-172: el panel solo atiende sin contraseña a la propia computadora, así que las pruebas piden desde ella.
El archivo de acceso apunta a una carpeta temporal: ninguna prueba lee ni toca el del operador."""
import os
import tempfile

os.environ["CLIPEO_ACCESO"] = os.path.join(tempfile.mkdtemp(prefix="clipeo_acceso_"), "acceso.json")
os.environ.pop("PANEL_EXIGIR_ACCESO", None)

try:
    from starlette.testclient import TestClient
except ImportError:      # sin las dependencias del panel, esas pruebas se saltan solas
    pass
else:
    _original = TestClient.__init__

    def _desde_la_pc(self, app, base_url="http://localhost", *args, **kwargs):
        kwargs.setdefault("client", ("127.0.0.1", 50000))
        _original(self, app, base_url, *args, **kwargs)

    TestClient.__init__ = _desde_la_pc
