"""Bounded, best-effort host measurements and explicitly configured costs.

No Torch import, shell commands, default tariffs, or whole-machine energy claims.
"""
from __future__ import annotations

import csv
import json
import math
import os
import shutil
import subprocess
import threading
import time
from collections.abc import Mapping

try:
    import psutil
except ImportError:
    psutil = None


def _number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite nonnegative number")
    try:
        value = float(value)
    except (OverflowError, ValueError):
        raise ValueError(f"{name} must be a finite nonnegative number") from None
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{name} must be a finite nonnegative number")
    return value


def compute_task_cost(duration_seconds, usage=None, energy_kwh=None, config=None,
                      energy_coverage=None):
    """Return priced components; available means all configured terms priced.

    A partial subtotal remains useful but is never represented as a full total.
    None config reads FORGE_COST_CONFIG; an explicit empty dict overrides it.
    Monitor callers MUST pass energy_coverage=resources["energy"]. Partial
    coverage prices measured energy in subtotal only. Omitted coverage preserves
    the legacy external numeric-energy contract; completeness is then unchecked.
    """
    duration = _number(duration_seconds, "duration_seconds")
    if config is None:
        try:
            config = json.loads(os.environ.get("FORGE_COST_CONFIG", "{}"))
        except (ValueError, TypeError) as exc:
            raise ValueError("FORGE_COST_CONFIG must contain a JSON object") from exc
    if not isinstance(config, Mapping):
        raise ValueError("config must be an object")
    rates = {"electricity_per_kwh", "amortization_per_hour", "cloud_per_hour",
             "input_per_million_tokens", "output_per_million_tokens"}
    if set(config) - rates - {"currency"}:
        raise ValueError("unknown cost config fields")
    config = dict(config)
    for name in rates & config.keys():
        config[name] = _number(config[name], name)
    currency = config.get("currency")
    if currency is not None and (not isinstance(currency, str) or len(currency) != 3
                                 or not currency.isascii() or not currency.isalpha()
                                 or currency != currency.upper()):
        raise ValueError("currency must be a three-letter uppercase currency code")
    if usage is None:
        usage = {}
    if not isinstance(usage, Mapping):
        raise ValueError("usage must be an object")
    tokens = {}
    for key in ("input_tokens", "output_tokens"):
        if key in usage and usage[key] is not None:
            tokens[key] = _number(usage[key], key)
    if energy_kwh is not None:
        energy_kwh = _number(energy_kwh, "energy_kwh")
    energy_complete = True
    energy_scope = "energy input retains caller measurement scope (coverage not supplied)"
    if energy_coverage is not None:
        if not isinstance(energy_coverage, Mapping) or type(energy_coverage.get("complete")) is not bool:
            raise ValueError("energy_coverage must be an object with a boolean complete flag")
        energy_coverage = dict(energy_coverage)
        energy_complete = energy_coverage["complete"]
        energy_scope = energy_coverage.get("scope", "energy measurement scope unspecified")
        if not isinstance(energy_scope, str):
            raise ValueError("energy_coverage.scope must be a string")
        for field in ("coverage", "missing_intervals", "missing_devices"):
            if not isinstance(energy_coverage.get(field, []), list):
                raise ValueError(f"energy_coverage.{field} must be a list")
        if any(not isinstance(uuid, str) for uuid in energy_coverage.get("missing_devices", [])):
            raise ValueError("energy_coverage.missing_devices must contain device IDs")
        if energy_coverage.get("missing_devices"):
            energy_complete = False
        for interval in energy_coverage.get("missing_intervals", []):
            if not isinstance(interval, Mapping):
                raise ValueError("missing intervals must be objects")
            if _number(interval.get("seconds"), "missing interval seconds") > 0:
                energy_complete = False
        for device in energy_coverage.get("coverage", []):
            if not isinstance(device, Mapping):
                raise ValueError("device coverage must be an object")
            fraction = _number(device.get("fraction"), "coverage fraction")
            if fraction > 1:
                raise ValueError("coverage fraction must not exceed 1")
            if fraction < 1:
                energy_complete = False
            if "seconds" in device and _number(device["seconds"], "coverage seconds") < duration:
                energy_complete = False
    missing = []
    components = {}
    if currency is None:
        missing.append("currency")
    if not (rates & config.keys()):
        missing.append("pricing_rates")
    if "electricity_per_kwh" in config and not energy_complete:
        missing.append("energy_coverage")
    terms = (("electricity", "electricity_per_kwh", energy_kwh, "energy_kwh"),
             ("amortization", "amortization_per_hour", duration / 3600, None),
             ("cloud", "cloud_per_hour", duration / 3600, None),
             ("input_tokens", "input_per_million_tokens", tokens.get("input_tokens"), "input_tokens"),
             ("output_tokens", "output_per_million_tokens", tokens.get("output_tokens"), "output_tokens"))
    for label, rate, quantity, required in terms:
        if rate not in config:
            continue
        if quantity is None:
            components[label] = None
            missing.append(required)
        else:
            amount = quantity * config[rate] / (1e6 if label.endswith("tokens") else 1)
            components[label] = _number(amount, f"computed {label}")
    subtotal = _number(sum(v for v in components.values() if v is not None), "subtotal")
    available = not missing
    return {"available": available, "currency": currency, "components": components,
            "subtotal": subtotal if components else None,
            "total": subtotal if available else None, "missing_inputs": missing,
            "subtotal_scope": ("measured energy only plus other priced components"
                               if "electricity_per_kwh" in config and not energy_complete
                               else "priced configured components only"),
            "energy_coverage": energy_coverage,
            "scope": f"configured components only; {energy_scope}"}


def _optional_number(value):
    try:
        return _number(float(value), "sensor")
    except (ValueError, TypeError, OverflowError):
        return None


class ResourceMonitor:
    """One-shot monitor. start/stop return JSON-safe snapshots; stop is idempotent.

    Own process is always measured; explicit pid adds that process and its tree.
    Torch peaks are read without reset, so they may predate the monitor.
    """
    interval_seconds = 0.5
    subprocess_timeout_seconds = 1.0

    def __init__(self, pid=None, torch_module=None):
        if pid is not None and (isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0):
            raise ValueError("pid must be a positive integer")
        self.pid = pid
        self.torch_module = torch_module
        self._halt = threading.Event()
        self._thread = None
        self._result = None
        self._process_objects = {}
        self._processes = {}
        self._gpu_devices = {}
        self._gpu_previous = {}
        self._system = {}
        self._reasons = set()
        self._samples = 0
        self._smi = None

    def start(self):
        if self._thread is not None:
            raise RuntimeError("ResourceMonitor is one-shot; create a new instance")
        self._started = time.monotonic()
        self._smi = shutil.which("nvidia-smi")
        if not self._smi:
            self._reasons.add("GPU unavailable: nvidia-smi executable not found; AMD/Apple GPU unsupported")
        if psutil is None:
            self._reasons.add("CPU/RAM unavailable: install psutil")
        else:
            self._system_cpu = psutil.cpu_times()
        self._sample()
        self._thread = threading.Thread(target=self._run, name="forge-resource-monitor", daemon=True)
        self._thread.start()
        return {"started": True, "pid": os.getpid(), "model_server_pid": self.pid}

    def _run(self):
        while not self._halt.wait(self.interval_seconds):
            self._sample()

    def _sample(self):
        self._samples += 1
        try:
            if psutil is not None:
                self._sample_host()
        except Exception as exc:
            self._reasons.add(f"Host sampling unavailable: {type(exc).__name__}")
        if self._smi:
            try:
                self._sample_gpu()
            except Exception as exc:
                self._gpu_previous.clear()
                self._reasons.add(f"GPU sampling unavailable: {type(exc).__name__}")

    def _sample_host(self):
        targets = {os.getpid()}
        if self.pid is not None:
            targets.add(self.pid)
            try:
                targets.update(p.pid for p in psutil.Process(self.pid).children(recursive=True))
            except psutil.Error as exc:
                self._reasons.add(f"Model-server process tree unavailable: {type(exc).__name__}")
        active_keys = set()
        for pid in targets:
            try:
                candidate = psutil.Process(pid)
                key = (pid, candidate.create_time())
                active_keys.add(key)
                process = self._process_objects.get(key)
                first = process is None
                if first:
                    process = candidate
                    self._process_objects[key] = process
                cpu = process.cpu_percent(interval=None)
                rss = process.memory_info().rss
                record = self._processes.setdefault(key, {"pid": pid, "create_time": key[1],
                    "role": "own" if pid == os.getpid() else "model_server_or_child",
                    "peak_rss_bytes": rss, "cpu_percent": None, "peak_cpu_percent": None})
                record.update(rss_bytes=rss, peak_rss_bytes=max(record["peak_rss_bytes"], rss))
                if not first:
                    record["cpu_percent"] = cpu
                    record["peak_cpu_percent"] = max(record["peak_cpu_percent"] or 0, cpu)
            except psutil.Error as exc:
                self._reasons.add(f"Process {pid} unavailable: {type(exc).__name__}")
        # Do not retain handles to exited processes (PID reuse is keyed by creation time).
        self._process_objects = {k: v for k, v in self._process_objects.items() if k in active_keys}
        memory = psutil.virtual_memory()
        current = psutil.cpu_times()
        deltas = {field: max(0, getattr(current, field) - getattr(self._system_cpu, field))
                  for field in current._fields if field not in ("guest", "guest_nice")}
        total = sum(deltas.values())
        busy = total - deltas.get("idle", 0) - deltas.get("iowait", 0)
        self._system_cpu = current
        self._system.update(cpu_percent=100 * busy / total if total else None,
                            ram_used_bytes=memory.used, ram_total_bytes=memory.total,
                            ram_available_bytes=memory.available,
                            peak_ram_used_bytes=max(self._system.get("peak_ram_used_bytes", 0), memory.used))

    def _query(self, query):
        result = subprocess.run([self._smi, query, "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=self.subprocess_timeout_seconds,
            check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return list(csv.reader(result.stdout.splitlines(), skipinitialspace=True))

    def _sample_gpu(self):
        rows = self._query("--query-gpu=uuid,name,memory.used,memory.total,power.draw")
        devices = []
        for row in rows:
            if len(row) != 5:
                raise ValueError("unexpected GPU query shape")
            used, total, power = map(_optional_number, row[2:])
            devices.append({"uuid": row[0].strip(), "name": row[1].strip(),
                "used_vram_bytes": None if used is None else int(used * 1024**2),
                "total_vram_bytes": None if total is None else int(total * 1024**2),
                "power_watts": power})
        self._record_gpu(devices, time.monotonic())
        if not devices:
            self._reasons.add("GPU unavailable: nvidia-smi returned no devices")
        try:
            rows = self._query("--query-compute-apps=gpu_uuid,pid,used_gpu_memory")
            pids = {key[0] for key in self._process_objects}
            pids.add(os.getpid())
            if self.pid is not None:
                pids.add(self.pid)
            for device in self._gpu_devices.values():
                device["process_vram"] = []
            for row in rows:
                if len(row) != 3 or int(row[1]) not in pids:
                    continue
                value = _optional_number(row[2])
                device = self._gpu_devices.get(row[0].strip())
                if device is not None:
                    device["process_vram"].append({"pid": int(row[1]),
                        "used_vram_bytes": None if value is None else int(value * 1024**2)})
            self._gpu_process_reason = "Compute processes only; empty list does not prove zero VRAM (e.g. WDDM)"
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            self._gpu_process_reason = f"Process VRAM unavailable: {type(exc).__name__}"
            for device in self._gpu_devices.values():
                device["process_vram"] = None

    def _record_gpu(self, devices, timestamp):
        previous = self._gpu_previous
        self._gpu_previous = {}
        for sample in devices:
            uuid = sample["uuid"]
            device = self._gpu_devices.setdefault(uuid, {"uuid": uuid,
                "peak_used_vram_bytes": None, "peak_power_watts": None,
                "energy_joules": None, "power_coverage_seconds": 0.0})
            device.update(sample)
            for field, peak in (("used_vram_bytes", "peak_used_vram_bytes"),
                                ("power_watts", "peak_power_watts")):
                value = sample.get(field)
                if value is not None:
                    device[peak] = max(device[peak] or 0, value)
            power = sample.get("power_watts")
            if power is None:
                self._reasons.add(f"GPU {uuid}: power sensor unsupported/unavailable")
                continue
            self._gpu_previous[uuid] = (timestamp, power)
            if uuid in previous:
                old_time, old_power = previous[uuid]
                delta = timestamp - old_time
                if 0 < delta <= self.interval_seconds + 2 * self.subprocess_timeout_seconds + 0.5:
                    device["energy_joules"] = (device["energy_joules"] or 0) + (old_power + power) * delta / 2
                    device["power_coverage_seconds"] += delta

    def _torch_peaks(self):
        if self.torch_module is None:
            return {"available": False, "reason": "Torch module not supplied", "devices": []}
        try:
            cuda = self.torch_module.cuda
            if not cuda.is_available():
                return {"available": False, "reason": "Torch CUDA unavailable", "devices": []}
            devices = [{"index": index,
                        "peak_allocated_bytes": int(cuda.max_memory_allocated(index)),
                        "peak_reserved_bytes": int(cuda.max_memory_reserved(index))}
                       for index in range(cuda.device_count())]
            return {"available": bool(devices), "scope": "current process; since last external Torch peak reset",
                    "devices": devices}
        except Exception as exc:
            return {"available": False, "reason": f"Torch peaks unavailable: {type(exc).__name__}", "devices": []}

    def stop(self):
        if self._result is not None:
            return self._result
        if self._thread is None:
            raise RuntimeError("start() must be called before stop()")
        self._halt.set()
        self._thread.join()
        self._sample()
        elapsed = time.monotonic() - self._started
        devices = list(self._gpu_devices.values())
        measured = [d["energy_joules"] for d in devices if d["energy_joules"] is not None]
        coverage = [{"uuid": d["uuid"], "seconds": d["power_coverage_seconds"],
                     "fraction": min(1.0, d["power_coverage_seconds"] / elapsed)} for d in devices]
        missing_intervals = [{"uuid": d["uuid"],
                              "seconds": max(0.0, elapsed - d["power_coverage_seconds"])}
                             for d in devices if d["power_coverage_seconds"] < elapsed]
        missing_devices = [d["uuid"] for d in devices if d["energy_joules"] is None]
        complete = bool(devices) and not missing_intervals and not missing_devices
        energy = {"available": bool(measured), "scope": "observed whole GPU devices, including other workloads; excludes CPU/RAM/host",
                  "complete": complete,
                  "kwh": sum(measured) / 3_600_000 if measured else None,
                  "reason": ("No consecutive valid GPU power samples" if not measured else
                             None if complete else "Partial GPU energy: missing device measurements or intervals"),
                  "coverage": coverage, "missing_devices": missing_devices,
                  "missing_intervals": missing_intervals,
                  "device_scope": "observed GPU inventory only; undiscovered devices cannot be enumerated"}
        self._result = {"schema_version": 1, "duration_seconds": elapsed, "sample_count": self._samples,
            "processes": list(self._processes.values()), "system": self._system,
            "gpu": {"available": bool(devices), "source": "nvidia-smi", "devices": devices,
                    "process_vram_reason": getattr(self, "_gpu_process_reason", "GPU query unavailable")},
            "torch": self._torch_peaks(), "energy": energy, "limitations": sorted(self._reasons)}
        return self._result
