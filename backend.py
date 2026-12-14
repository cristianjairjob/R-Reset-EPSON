"""R / Reset: adaptador seguro del contrato JSON Lines de EWR v1.6.2."""
from __future__ import annotations
import hashlib
import ipaddress
import json
import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.6.2"
MAINTENANCE = {"nozzle-check": ["--nozzle-check"], "head-clean": ["--head-clean", "normal"], "power-clean": ["--power-clean"]}
class EwrError(RuntimeError):
    pass

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

@dataclass(frozen=True)
class Target:
    transport: str
    locator: str
    model: str
    device_id: str = ""
    index: int = 0
    serial: str = ""
    @property
    def identity(self):
        return (self.transport, self.locator, self.model, self.device_id, self.serial)
    @property
    def label(self):
        return f"{self.model or 'Modelo desconocido'} | " + (f"USB #{self.index}" if self.transport == "USB" else self.locator)
    def args(self):
        if self.transport == "USB":
            if self.index < 1:
                raise EwrError("Interfaz USB inválida.")
            result = ["--interface", str(self.index)]
        else:
            result = ["--ip", str(ipaddress.IPv4Address(self.locator))]
        if self.model:
            result += ["--model", self.model]
        return result

@dataclass(frozen=True)
class Outcome:
    command: str
    version: str
    code: int
    result: dict
    @property
    def ok(self):
        return self.code == 0 and self.result.get("ok") is True
    @property
    def data(self):
        return self.result["data"]
    def require(self):
        if not self.ok:
            raise EwrError(f"{self.result.get('error_code') or 'error'}: {self.result.get('error') or 'Sin detalle'}")
        return self

def parse_targets(data):
    out = []
    for row in data.get("interfaces") or []:
        n, p = row.get("index"), row.get("path")
        if type(n) is int and n > 0 and isinstance(p, str) and p:
            out.append(Target("USB", p, row.get("model_match") or "", row.get("device_id") or "", n))
    for row in data.get("network_printers") or []:
        try:
            address = str(ipaddress.IPv4Address(row.get("address")))
        except (ValueError, TypeError):
            continue
        out.append(Target("RED", address, row.get("model_match") or "", row.get("device_id") or ""))
    return out

def command_flags(command, target=None, *, authorized=False, backup=None, dry=False):
    if command == "list":
        if target is not None:
            raise EwrError("La detección no usa una selección.")
        return ["--list", "--json", "--no-update"]
    if target is None:
        raise EwrError("Seleccione una impresora.")
    if command in ("status", "info", "dry-run"):
        flags = ["--" + command]
    elif command == "reset":
        if not authorized:
            raise EwrError("Reset no autorizado.")
        flags = ["--yes"]
    elif command == "restore":
        if not backup or (not dry and not authorized):
            raise EwrError("Restauración no autorizada o sin respaldo.")
        flags = ["--restore", str(Path(backup).resolve()), "--dry-run" if dry else "--yes"]
    elif command in MAINTENANCE:
        if not authorized:
            raise EwrError("Mantenimiento no autorizado.")
        flags = MAINTENANCE[command] + ["--yes"]
    else:
        raise EwrError("Comando no permitido.")
    return flags + ["--json", "--no-update"] + target.args()

def check_outcome(command, code, hello, result):
    if not hello or not result:
        raise EwrError("Salida EWR incompleta: falta hello o result.")
    if hello.get("command") != command or result.get("command") != command:
        raise EwrError("EWR respondió a un comando diferente.")
    if hello.get("ewr") != VERSION:
        raise EwrError(f"Se requiere EWR {VERSION}; se recibió {hello.get('ewr')}.")
    if type(result.get("exit")) is not int or result["exit"] != code or type(result.get("ok")) is not bool or result["ok"] != (code == 0) or not isinstance(result.get("data"), dict):
        raise EwrError("Resultado EWR incoherente.")
    return Outcome(command, VERSION, code, result)

def writes(data):
    result = []
    rows = data.get("planned_writes")
    if not isinstance(rows, list) or not rows:
        raise EwrError("No existe un plan explícito de escritura compatible.")
    for row in rows:
        a, v = row.get("address"), row.get("value")
        if type(a) is not int or a < 0 or type(v) is not int or not 0 <= v <= 255:
            raise EwrError("Plan de escritura inválido.")
        result.append((a, v))
    if len({a for a, _ in result}) != len(result):
        raise EwrError("Plan con direcciones repetidas.")
    return tuple(result)

def load_backup(path):
    try:
        raw = Path(path).read_bytes()
        obj = json.loads(raw)
        if not isinstance(obj, dict) or obj.get("format") != "ewr-backup" or obj.get("version") != 1 or obj.get("complete") is not True or obj.get("target") not in ("waste", "restore"):
            raise ValueError("No es un respaldo EWR completo de almohadillas.")
        serial = (obj.get("printer") or {}).get("serial")
        if not isinstance(serial, str) or not serial.strip() or not obj.get("model"):
            raise ValueError("El respaldo no identifica inequívocamente la unidad.")
        writes({"planned_writes": obj.get("bytes")})
        return obj, hashlib.sha256(raw).hexdigest()
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        raise EwrError(f"Respaldo rechazado: {exc}") from exc

@dataclass(frozen=True)
class Plan:
    target: Target
    serial: str
    db: str
    pairs: tuple
    data: dict
    source: str = ""
    source_hash: str = ""
    @property
    def fingerprint(self):
        return (self.target.identity, self.serial, self.db, self.pairs, self.source, self.source_hash)

def verified_write(outcome, target="waste"):
    d = outcome.data
    w, v, b = d.get("writes") or {}, d.get("verification") or {}, d.get("backup") or {}
    total = w.get("total")
    if not (outcome.ok and d.get("phase") == "done" and d.get("target") == target and d.get("overrides") == [] and type(total) is int and total >= 0):
        return False
    if target == "restore" and total == 0:
        return w.get("verified") == 0
    return (total > 0 and w.get("verified") == total and v.get("ran") is True and v.get("mismatches") == 0 and v.get("unread") == 0 and b.get("complete") is True and bool(b.get("file")))

def verified_maintenance(outcome):
    d = outcome.data
    return outcome.ok and d.get("phase") == "done" and d.get("action") == outcome.command and d.get("sent") is True and d.get("started") is True and d.get("overrides") == []

class Ewr:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.lock = threading.Lock()

    def check_files(self):
        for name in ("ewr.exe", "database.json"):
            p = self.folder / name
            if not p.is_file() or not p.stat().st_size:
                raise EwrError(f"Falta {p}. Extraiga todo el ZIP, incluida engine.")
    def run(self, command, emit, target=None, *, authorized=False, backup=None, dry=False):
        self.check_files()
        flags = command_flags(command, target, authorized=authorized, backup=backup, dry=dry)
        if not self.lock.acquire(blocking=False):
            raise EwrError("Ya hay una operación activa.")
        try:
            return self._run(command, flags, emit)
        finally:
            self.lock.release()
    def _run(self, command, flags, emit):
        argv = [str(self.folder / "ewr.exe"), *flags]
        emit("log", subprocess.list2cmdline(argv))
        state = {"seq": -1, "hello": None, "result": None}
        errors = []
        with subprocess.Popen(argv, cwd=self.folder, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False,
                              env=dict(os.environ, NO_COLOR="1"),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            def stdout():
                try:
                    for raw in proc.stdout:
                        line = raw.decode("utf-8", "replace").strip()
                        if not line:
                            continue
                        try:
                            m = json.loads(line)
                            if not isinstance(m, dict) or m.get("v") != 1 or type(m.get("seq")) is not int or m["seq"] != state["seq"] + 1 or state["result"] is not None:
                                raise ValueError("secuencia o contrato inválido")
                            state["seq"] = m["seq"]
                            kind = m.get("type")
                            if state["seq"] == 0 and kind != "hello":
                                raise ValueError("falta hello inicial")
                            if kind == "hello":
                                if state["seq"] != 0:
                                    raise ValueError("hello duplicado")
                                state["hello"] = m
                                emit("log", f"EWR {m.get('ewr')} | {m.get('command')}")
                            elif kind == "event":
                                emit("event", m)
                            elif kind == "result":
                                state["result"] = m
                        except (ValueError, TypeError) as exc:
                            errors.append(str(exc))
                            emit("log", "[JSON inválido] " + line[:500])
                except Exception as exc:
                    errors.append(str(exc))
            def stderr():
                try:
                    for raw in proc.stderr:
                        emit("log", "[EWR] " + raw.decode("utf-8", "replace").rstrip())
                except Exception as exc:
                    emit("log", "[stderr] " + str(exc))
            threads = [threading.Thread(target=stdout), threading.Thread(target=stderr)]
            for t in threads:
                t.start()
            code = proc.wait()
            for t in threads:
                t.join()
        if errors:
            raise EwrError("Salida incompleta; no se confirma el resultado: " + errors[0])
        out = check_outcome(command, code, state["hello"], state["result"])
        emit("log", "Resultado: " + json.dumps(out.result, ensure_ascii=False))
        return out

    def discover(self, emit):
        out = self.run("list", emit)
        if not out.ok and out.result.get("error_code") == "device_not_found":
            return []
        return parse_targets(out.require().data)

    def manual(self, ip, emit):
        t = Target("IP", str(ipaddress.IPv4Address(ip)), "")
        d = self.run("status", emit, t).require().data
        model = d.get("detected_model")
        if not model or d.get("model") != model or not isinstance(d.get("printer"), dict):
            raise EwrError("No se pudo identificar una Epson compatible en esa IP.")
        t = Target("IP", t.locator, model)
        serial = self.serial(t, d, emit)
        return Target("IP", t.locator, model, serial=serial)

    def refresh(self, target, emit):
        if target.transport == "IP":
            fresh = self.manual(target.locator, emit)
            if fresh.identity != target.identity:
                raise EwrError("La identidad de la IP cambió; vuelva a conectar.")
            return fresh
        hits = [t for t in self.discover(emit) if t.identity == target.identity]
        if len(hits) != 1:
            raise EwrError("La impresora cambió o no responde; vuelva a detectar.")
        return hits[0]

    def serial(self, target, status, emit):
        serial = (status.get("printer") or {}).get("serial")
        if serial:
            return str(serial)
        out = self.run("info", emit, target)
        return str(out.data.get("serial") or "") if out.ok and out.data.get("model") == target.model else ""

    def status(self, target, emit):
        t = self.refresh(target, emit)
        status = self.run("status", emit, t).require().data
        if not status.get("detected_model") or (t.model and status.get("detected_model") != t.model):
            raise EwrError("La lectura no confirma el modelo seleccionado.")
        info = self.run("info", emit, t)
        if not info.ok:
            emit("log", "Información técnica no disponible: " + str(info.result.get("error")))
        return status, info.data if info.ok and info.data.get("model") == status.get("model") else {}

    def prepare(self, target, emit, source=""):
        t = self.refresh(target, emit)
        if not t.model or not (t.device_id or t.serial):
            raise EwrError("No hay identidad y modelo confirmados para escribir.")
        db = digest(self.folder / "database.json")
        if source:
            obj, source_hash = load_backup(source)
            if obj["model"] != t.model:
                raise EwrError("El respaldo pertenece a otro modelo.")
            status = self.run("status", emit, t).require().data
            if status.get("detected_model") != t.model:
                raise EwrError("Modelo diferente.")
            serial = self.serial(t, status, emit)
            if not serial or serial != obj["printer"]["serial"]:
                raise EwrError("El respaldo no corresponde a la serie de esta impresora.")
            data = self.run("restore", emit, t, backup=source, dry=True).require().data
            if data.get("model") != t.model or (data.get("printer") or {}).get("truncated") is True:
                raise EwrError("Lectura de restauración incompleta.")
            if digest(source) != source_hash:
                raise EwrError("El archivo de respaldo cambió.")
        else:
            data = self.run("dry-run", emit, t).require().data
            if data.get("model") != t.model or data.get("detected_model") != t.model or not isinstance(data.get("printer"), dict) or data["printer"].get("truncated") is True:
                raise EwrError("No se confirmó el modelo en la simulación.")
            serial = self.serial(t, data, emit)
            source_hash = ""
        if t.serial and t.serial != serial:
            raise EwrError("La serie cambió.")
        if digest(self.folder / "database.json") != db:
            raise EwrError("La base de datos cambió; repita la simulación.")
        return Plan(t, serial, db, writes(data), data, source, source_hash)

    def execute(self, plan, emit):
        fresh = self.prepare(plan.target, emit, plan.source)
        if fresh.fingerprint != plan.fingerprint:
            raise EwrError("El plan, respaldo o identidad cambió. No se escribió.")
        if plan.source:
            return self.run("restore", emit, fresh.target, authorized=True, backup=plan.source)
        return self.run("reset", emit, fresh.target, authorized=True)

    def maintain(self, target, action, emit):
        if action not in MAINTENANCE:
            raise EwrError("Acción de mantenimiento inválida.")
        t = self.refresh(target, emit)
        if not t.model or not (t.device_id or t.serial):
            raise EwrError("Identidad de impresora no confirmada.")
        d = self.run("status", emit, t).require().data
        if d.get("detected_model") != t.model or not isinstance(d.get("printer"), dict) or d["printer"].get("truncated") is True:
            raise EwrError("Estado o modelo no confirmado.")
        return self.run(action, emit, t, authorized=True)
