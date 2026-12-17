"""Gera dist/Instalar Conversor de Processos.exe, com Python, Tesseract e português embutidos.

Preparar: python -m venv _build/venv; _build/venv/Scripts/pip install -r requirements.txt pyinstaller
          e o Inno Setup 6 em _build/inno
Rodar:    _build/venv/Scripts/python gerar_exe.py
"""
import subprocess
import zipfile
from pathlib import Path

import pefile
import PyInstaller.__main__

AQUI = Path(__file__).parent
TESS = Path(r"C:\Program Files\Tesseract-OCR")


def dependencias(exe):
    """O executável e só as DLLs da pasta do Tesseract que ele usa."""
    pasta = {f.name.lower(): f for f in TESS.glob("*.dll")}
    feitos, fila = {}, [TESS / exe]
    while fila:
        f = fila.pop()
        if f.name in feitos:
            continue
        feitos[f.name] = f
        for e in getattr(pefile.PE(str(f)), "DIRECTORY_ENTRY_IMPORT", []):
            if e.dll.decode().lower() in pasta:
                fila.append(pasta[e.dll.decode().lower()])
    return feitos.values()


if __name__ == "__main__":
    fontes = ["app.pyw", "motor.py", "leitor.py", "teste.py", "gerar_exe.py", "instalador.iss", "README.md", "LICENSE", "requirements.txt"]
    codigo = AQUI / "_build" / "codigo-fonte.zip"
    with zipfile.ZipFile(codigo, "w", zipfile.ZIP_DEFLATED) as z:  # a licença AGPL do PyMuPDF pede o código junto
        for f in [AQUI / x for x in fontes] + sorted((AQUI / "prompts").glob("*.txt")) + [AQUI / "tessdata" / "por.traineddata"]:
            z.write(f, f.relative_to(AQUI))
    args = ["--onedir", "--windowed", "--noconfirm", "--clean", "--name", "Conversor de Processos",
            "--distpath", str(AQUI / "_build" / "app"), "--workpath", str(AQUI / "_build" / "work"), "--specpath", str(AQUI / "_build"),
            "--collect-all", "pymupdf", "--collect-all", "pymupdf4llm",
            "--add-data", f"{AQUI / 'tessdata'};tessdata", "--add-data", f"{AQUI / 'prompts'};prompts"]
    for f in dependencias("tesseract.exe"):  # como dado, para o PyInstaller não misturar com as DLLs do Python
        args += ["--add-data", f"{f};tesseract"]
    PyInstaller.__main__.run([*args, str(AQUI / "app.pyw")])
    subprocess.run([AQUI / "_build" / "inno" / "ISCC.exe", "/Q", AQUI / "instalador.iss"], check=True)
