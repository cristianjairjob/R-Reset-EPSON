"""Thin frontend adapter for the official EWR v1.6.2 CLI; no printer logic."""
from __future__ import annotations
import codecs
import json
import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.6.2"
MODES = ("list", "status", "info", "dry-run", "reset", "dump", "restore",
         "nozzle-check", "head-clean", "power-clean", "find-addresses", "find-key",
         "help", "restore-all")
MAINTENANCE = ("nozzle-check", "head-clean", "power-clean")
READ_ONLY = ("list", "status", "info", "dry-run", "dump", "find-key", "help")

class EwrError(RuntimeError):
    pass

@dataclass(frozen=True)
class Target:
    transport: str
    locator: str
    model: str = ""
    device_id: str = ""
    index: int = 0

    @property
    def label(self):
        return f"{self.model or 'Modelo no identificado'} | " + (f"USB #{self.index}" if self.transport == "USB" else self.locator)

    def args(self):
        return ["--interface", str(self.index)] if self.transport == "USB" else ["--ip", self.locator]

def parse_targets(data):
    targets = []
    for row in data.get("interfaces") or []:
        if type(row.get("index")) is int and row["index"] > 0:
            targets.append(Target("USB", row.get("path") or "", row.get("model_match") or "", row.get("device_id") or "", row["index"]))
    for row in data.get("network_printers") or []:
        if row.get("address"):
            targets.append(Target("RED", row["address"], row.get("model_match") or row.get("reported_model") or "", row.get("device_id") or ""))
    return targets

@dataclass(frozen=True)
class Request:
    mode: str
    transport: str = "auto"
    locator: str = ""
    model: str = ""
    source: str = ""
    dry: bool = False
    cartridge: bool = False
    full: bool = False
    all_keys: bool = False
    pattern: str = "normal"
    level: str = "normal"
    group: str = "all"
    route: str = "auto"
    soft_reset: bool = False
    offline: bool = True
    native: bool = False
    consent: str = "yes"  # GUI explicitly confirms before requesting yes/force.

    @property
    def interactive(self):
        return self.native or self.transport == "ip-auto" or self.mode == "restore-all"

    @property
    def changes(self):
        return self.mode in (*MAINTENANCE, "find-addresses") or (self.mode in ("reset", "restore", "restore-all") and not self.dry)

    @property
    def can_stop(self):
        return self.mode == "find-key" and not self.soft_reset

    def flags(self):
        if self.mode not in MODES:
            raise EwrError("Modo no reconocido por la interfaz.")
        args = [] if self.mode == "reset" else ["--" + self.mode]
        if self.mode in ("restore", "restore-all"):
            if not self.source.strip():
                raise EwrError("Seleccione el archivo EWR.")
            args.append(str(Path(self.source).expanduser().resolve()))
        if self.mode == "nozzle-check" and self.pattern == "alt":
            args.append("alt")
        if self.mode == "head-clean":
            args.append(self.level)
        if self.mode in ("head-clean", "power-clean") and self.group != "all":
            args += ["--clean-group", self.group]
        if self.mode in MAINTENANCE and self.route != "auto":
            args.append("--" + self.route)
        if self.dry and self.mode != "dry-run":
            args.append("--dry-run")
        if self.cartridge:
            args.append("--cartridge")
        if self.full:
            args.append("--full")
        if self.all_keys:
            args.append("--all-keys")
        if self.soft_reset:
            args.append("--usb-soft-reset")
        if self.transport == "usb":
            if not self.locator.strip().isdigit() or int(self.locator) < 1:
                raise EwrError("Indique el número de interfaz de --list.")
            args += ["--interface", self.locator.strip()]
        elif self.transport in ("ip", "ip-auto"):
            ip = "auto" if self.transport == "ip-auto" else self.locator.strip()
            if not ip or ip.startswith("-"):
                raise EwrError("Indique la dirección IP.")
            args += ["--ip", ip]
        if self.model.strip():
            if self.model.strip().startswith("-"):
                raise EwrError("Nombre de modelo inválido.")
            args += ["--model", self.model.strip()]
        if self.offline:
            args.append("--no-update")
        if not self.interactive:
            args += ["--json", "--json-version", "1"]
        if self.consent == "force":
            if self.transport == "ip-auto" or self.mode == "restore-all":
                raise EwrError("EWR exige teclado para esta opción; use confirmación nativa.")
            args.append("--force-yes")
        elif self.consent == "yes" and self.changes and self.transport != "ip-auto" and self.mode != "restore-all":
            args.append("--yes")
        return args

@dataclass(frozen=True)
class Outcome:
    code: int
    result: dict | None
    native: bool = False
    @property
    def data(self):
        return (self.result or {}).get("data") or {}
    @property
    def ok(self):
        # A text-mode exit is displayed as an exit code, not an inferred result.
        return self.result is not None and self.result.get("ok") is True and self.code == 0
    @property
    def error(self):
        r = self.result or {}
        return " | ".join(str(r[k]) for k in ("error_code", "error") if r.get(k))

class Ewr:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.lock = threading.Lock()
        self.input_lock = threading.Lock()
        self.process = None
        self.request = None

    def check_files(self):
        for name in ("ewr.exe", "database.json"):
            p = self.folder / name
            if not p.is_file() or not p.stat().st_size:
                raise EwrError(f"Falta {p}. Extraiga el ZIP completo.")

    def run(self, request, emit):
        self.check_files()
        flags = request.flags()
        if not self.lock.acquire(blocking=False):
            raise EwrError("Ya existe una ejecución de EWR.")
        try:
            argv = [str(self.folder / "ewr.exe"), *flags]
            emit("log", subprocess.list2cmdline(argv))
            result = None
            hello = None
            sequence = -1
            issues = []
            with subprocess.Popen(argv, cwd=self.folder, shell=False,
                                  stdin=subprocess.PIPE if request.interactive else subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                  env=dict(os.environ, NO_COLOR="1")) as proc:
                with self.input_lock:
                    self.process, self.request = proc, request

                def text_stream(stream, tag):
                    decoder = codecs.getincrementaldecoder("utf-8")("replace")
                    try:
                        while True:
                            raw = stream.read1(4096)
                            if not raw:
                                break
                            s = decoder.decode(raw)
                            if s:
                                emit("text", (tag, s))
                        tail = decoder.decode(b"", final=True)
                        if tail:
                            emit("text", (tag, tail))
                    except Exception as exc:
                        issues.append(f"{tag}: {exc}")

                def json_stream():
                    nonlocal result, hello, sequence
                    try:
                        for raw in proc.stdout:
                            line = raw.decode("utf-8", "replace").rstrip("\r\n")
                            if not line:
                                continue
                            emit("raw", line)
                            try:
                                m = json.loads(line)
                                if not isinstance(m, dict) or m.get("v") != 1 or type(m.get("seq")) is not int or m["seq"] != sequence + 1 or result is not None:
                                    raise ValueError("contrato JSON Lines o secuencia inválidos")
                                sequence = m["seq"]
                                if m.get("type") == "hello" and sequence == 0:
                                    hello = m
                                elif m.get("type") == "event":
                                    emit("event", m)
                                elif m.get("type") == "result":
                                    result = m
                            except (ValueError, TypeError) as exc:
                                issues.append(str(exc))
                    except Exception as exc:
                        issues.append(str(exc))

                readers = [
                    threading.Thread(target=text_stream, args=(proc.stderr, "stderr")),
                    threading.Thread(target=text_stream, args=(proc.stdout, "stdout")) if request.interactive else threading.Thread(target=json_stream)
                ]
                for t in readers:
                    t.start()
                code = proc.wait()
                for t in readers:
                    t.join()
                with self.input_lock:
                    self.process, self.request = None, None
            emit("log", f"EWR: código de salida {code}")
            if request.interactive:
                if issues:
                    emit("log", "Lectura de salida incompleta: " + "; ".join(issues))
                return Outcome(code, None, True)
            if issues or hello is None or result is None:
                if result is not None:
                    emit("log", json.dumps(result, ensure_ascii=False))
                raise EwrError("No se recibió un resultado JSON íntegro: " + ("; ".join(issues) or "falta hello/result") + f". Código de salida: {code}. Consulte la salida original.")
            if result.get("exit") != code or type(result.get("ok")) is not bool or not isinstance(result.get("data"), dict) or hello.get("command") != result.get("command"):
                raise EwrError(f"El resultado JSON y el proceso no coinciden. Código de salida: {code}. Consulte el registro.")
            if hello.get("ewr") != VERSION:
                emit("log", f"Versión del motor: {hello.get('ewr')}; frontend documentado para {VERSION}.")
            return Outcome(code, result)
        finally:
            with self.input_lock:
                self.process, self.request = None, None
            self.lock.release()

    def send(self, text):
        with self.input_lock:
            p = self.process
            if not p or not p.stdin or p.poll() is not None:
                raise EwrError("EWR no está esperando entrada en modo interactivo.")
            p.stdin.write((text + "\n").encode("utf-8"))
            p.stdin.flush()

    def stop_read(self):
        with self.input_lock:
            if not self.process or not self.request or not self.request.can_stop:
                raise EwrError("Solo se permite detener la búsqueda de claves de lectura.")
            self.process.terminate()
