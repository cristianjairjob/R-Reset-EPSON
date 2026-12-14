"""Descarga únicamente el ZIP oficial fijado de EWR y verifica su SHA256."""
import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

VERSION = "1.6.2"
URL = f"https://github.com/RxNaison/Epson-Waste-Reset/releases/download/v{VERSION}/EWR-v{VERSION}-win.zip"
EXPECTED = "57f6389c56b97053bde56b02b9a56dfba60502bb5f2627876c3826436beff7e9"
DEST = Path(__file__).resolve().parent

def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "R-Reset-build/1.0"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read()

def main():
    archive = get(URL)
    if hashlib.sha256(archive).hexdigest() != EXPECTED:
        raise RuntimeError("SHA256 del archivo EWR oficial no coincide; se detiene la compilación.")
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for filename in ("ewr.exe", "database.json"):
            matches = [n for n in z.namelist() if not n.endswith("/") and Path(n).name.lower() == filename]
            if len(matches) != 1:
                raise RuntimeError(f"El ZIP oficial no contiene exactamente un {filename}")
            data = z.read(matches[0])
            if not data or (filename == "ewr.exe" and not data.startswith(b"MZ")):
                raise RuntimeError("Archivo EWR incorrecto: " + filename)
            (DEST / filename).write_bytes(data)
        license_files = [n for n in z.namelist() if not n.endswith("/") and Path(n).name.lower() in ("license", "license.txt")]
        if license_files:
            (DEST / "LICENSE.txt").write_bytes(z.read(license_files[0]))
        else:
            license_data = get(f"https://raw.githubusercontent.com/RxNaison/Epson-Waste-Reset/v{VERSION}/LICENSE")
            (DEST / "LICENSE.txt").write_bytes(license_data)
        # Conservar avisos legales adicionales cuando el release los incluya.
        for n in z.namelist():
            if not n.endswith("/") and Path(n).name.lower() in ("notice", "notice.txt", "third-party-notices.txt"):
                (DEST / Path(n).name).write_bytes(z.read(n))
    print("EWR oficial verificado:", EXPECTED)

if __name__ == "__main__":
    main()
