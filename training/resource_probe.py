"""Wrap actual training with measure_training; CLI only runs a tiny CPU diagnostic."""
from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from backend.app.resource_metrics import ResourceMonitor, compute_task_cost
except ModuleNotFoundError as error:
    if error.name not in {'backend', 'backend.app', 'backend.app.resource_metrics'}:
        raise
    from training.resource_metrics_runtime import ResourceMonitor, compute_task_cost


class measure_training:
    """Context/hook helper; call start/finish from trainer lifecycle callbacks.

    Training exceptions propagate unchanged. Monitoring and report emission are
    best effort, with fixed unavailable reasons retained in the in-memory report.
    No commands are executed.
    The supplied Torch module is optional and is never imported by this helper.
    """
    def __init__(self, output=None, *, torch_module=None, pid=None, cost_config=None,
                 label="actual training supplied by caller", metadata=None):
        self.output = Path(output) if output is not None else None
        self._reasons = []
        self._started = False
        self.monitor = None
        try:
            self.monitor = ResourceMonitor(pid=pid, torch_module=torch_module)
        except Exception:
            self._reasons.append("monitor_initialization_unavailable")
        self.cost_config = cost_config
        self.usage = None
        self.report = None
        self.label = str(label)
        self.metadata = metadata or {}

    def start(self):
        if not self._started and self.monitor is not None:
            self._started = True
            try:
                self.monitor.start()
            except Exception:
                self._reasons.append("monitor_start_unavailable")
        return self

    def finish(self, error=None):
        if self.report is not None:
            return self.report
        resources = None
        if self.monitor is not None:
            try:
                # Cleanup is still necessary when start partially initialized.
                resources = self.monitor.stop()
            except Exception:
                self._reasons.append("monitor_stop_unavailable")
        monitor_failed = bool(self._reasons)
        if monitor_failed:
            resources = {"available": False, "reason": self._reasons[0],
                         "duration_seconds": None,
                         "energy": {"kwh": None, "coverage": None,
                                    "reason": "measurement_unavailable"}}
        self.report = {"schema_version": 1, "label": self.label,
                       "metadata": self.metadata,
                       "status": "error" if error is not None else "completed",
                       "error_type": type(error).__name__ if error is not None else None,
                       "resources": resources,
                       "reporting": {"available": not self._reasons, "reasons": self._reasons}}
        if monitor_failed:
            self.report["cost"] = {"available": False, "reason": "measurement_unavailable"}
        else:
            try:
                # Support the colleague's extended API without retrying a call
                # after TypeError (which could come from inside cost calculation).
                parameters = inspect.signature(compute_task_cost).parameters
                kwargs = {}
                if "energy_coverage" in parameters:
                    # The cost API needs completeness and missing intervals /
                    # devices as well as the per-device coverage list.
                    kwargs["energy_coverage"] = resources["energy"]
                self.report["cost"] = compute_task_cost(resources["duration_seconds"], self.usage,
                    resources["energy"]["kwh"], self.cost_config, **kwargs)
            except Exception:
                self._reasons.append("cost_calculation_unavailable")
                self.report["reporting"]["available"] = False
                self.report["cost"] = {"available": False, "reason": "cost_calculation_unavailable"}
        try:
            payload = json.dumps(self.report, indent=2, allow_nan=False)
        except Exception:
            self._reasons.append("report_serialization_unavailable")
            self.report["reporting"]["available"] = False
            return self.report
        try:
            if self.output is None:
                print(payload)
            else:
                self.output.write_text(payload + "\n", encoding="utf-8")
        except Exception:
            self._reasons.append("report_write_unavailable")
            self.report["reporting"]["available"] = False
        return self.report

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, traceback):
        self.finish(error=exc)
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpu-diagnostic", action="store_true", required=True,
                        help="Run 20 tiny synthetic CPU training steps, not a model benchmark")
    parser.add_argument("--output", type=Path, help="JSON report path; default stdout")
    args = parser.parse_args(argv)
    with measure_training(args.output, label="diagnostic only: 20 synthetic CPU Linear(8,1) SGD steps") as measurement:
        # Deliberately local import: backend/module users never load Torch implicitly.
        import torch
        if measurement.monitor is not None:
            measurement.monitor.torch_module = torch
        model = torch.nn.Linear(8, 1, device="cpu")
        optimizer = torch.optim.SGD(model.parameters(), lr=0.01)
        for _ in range(20):
            optimizer.zero_grad()
            loss = model(torch.ones(4, 8, device="cpu")).square().mean()
            loss.backward()
            optimizer.step()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
