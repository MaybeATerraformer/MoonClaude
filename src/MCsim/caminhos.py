"""Ensina o Python onde ficam as bibliotecas do projeto.

A PySpace (parameters.py) mora em src/libs/PYanye, fora desta pasta.
Basta fazer "import caminhos" antes de "from parameters import ...".
"""
import sys
from pathlib import Path

LIBS = Path(__file__).resolve().parent.parent / "libs"
PYSPACE = LIBS / "PYanye"

if str(PYSPACE) not in sys.path:
    sys.path.insert(0, str(PYSPACE))    # na frente, para achar a PySpace certa

# nome da biblioteca do C++ em cada sistema: .dll no Windows, .so no Linux
EXTENSOES = (".dll", ".so") if sys.platform == "win32" else (".so", ".dll")
