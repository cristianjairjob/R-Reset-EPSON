"""Collect installed package notices and exact versions for distribution."""
from importlib.metadata import distribution
from pathlib import Path
import shutil
import subprocess
import sys

out = Path("dist") / "third-party"
out.mkdir(parents=True, exist_ok=True)
sources = {
    "pywin32": "https://github.com/mhammond/pywin32",
    "Pillow": "https://github.com/python-pillow/Pillow",
    "PyMuPDF": "https://github.com/pymupdf/PyMuPDF",
    "python-docx": "https://github.com/python-openxml/python-docx",
    "olefile": "https://github.com/decalage2/olefile",
    "lxml": "https://github.com/lxml/lxml",
    "pyinstaller": "https://github.com/pyinstaller/pyinstaller",
}
lines = []
for name, source in sources.items():
    dist = distribution(name)
    lines.append(f"{name} {dist.version} | {source}")
    for file in dist.files or ():
        path = Path(str(file))
        if any(part.lower() == "licenses" for part in path.parts) or path.name.lower().startswith(("license", "copying", "notice")):
            src = Path(dist.locate_file(file))
            if src.is_file():
                dest = out / name / path.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest)
lines += ["MuPDF source: https://mupdf.com/releases/", "PyMuPDF: AGPLv3 or commercial license; see https://pymupdf.io/licensing",
          "Application source: https://github.com/cristianjairjob/R-Reset-EPSON"]
(out / "sources.txt").write_text("\n".join(lines)+"\n", encoding="utf-8")
(out / "build-versions.txt").write_bytes(subprocess.check_output([sys.executable, "-m", "pip", "freeze"]))
