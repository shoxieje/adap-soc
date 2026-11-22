"""A model file pinned by run and SHA-256 (D-038), loaded lazily on the first call.

    FRG = PinnedModel.from_registry("FRG-1", onnx_session)  # its run and hash: models.yaml
    session = FRG.get(t)  # the first call checks the hash and loads; later calls reuse it
    FRG.version           # "FRG-1/r03" -> CheckResult.model_version

The load is timed as the `model_load` stage of the check's Timer, so a cold start shows in
`timings_ms` (and the latency figures can leave it out).

The file is `weights_dir()/<model_id>/<run>/<filename>`. A file that cannot be used is a
`CheckFailure`, so the check returns `error`, never a pass: MODEL_MISSING (no file),
MODEL_HASH_MISMATCH (another file; never handed to the loader), MODEL_UNREADABLE (it cannot be
read, or the loader raises). The loader must not execute code from the file (no pickle). Every
pinned model, the #12 XGBoost included, loads through here.
"""

import threading
from collections.abc import Callable
from pathlib import Path

from ekyc.checks.base import CheckFailure
from ekyc.io import file_sha256
from ekyc.registry import MODELS_REGISTRY, active_model
from ekyc.timing import Timer
from ekyc.weights import weights_dir


class PinnedModel[T]:
    def __init__(
        self,
        model_id: str,
        run: str,
        filename: str,
        sha256: str,
        loader: Callable[[Path], T],
        root: Path | None = None,  # tests; the app uses weights_dir()
    ) -> None:
        self.model_id = model_id
        self.run = run
        self.filename = filename
        self.sha256 = sha256
        self._loader = loader
        self._root = root
        self._model: T | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_registry(
        cls,
        model_id: str,
        loader: Callable[[Path], T],
        *,
        filename: str | None = None,  # needed when the model pins more than one file
        path: Path = MODELS_REGISTRY,
        root: Path | None = None,
    ) -> PinnedModel[T]:
        """`filename` of the active run of `model_id` in `models.yaml`, pinned by its hash."""
        entry = active_model(model_id, path=path)
        if filename is None:
            (filename,) = entry.files
        return cls(
            entry.model_id,
            entry.run,
            filename,
            entry.files[filename],
            loader,
            root=root,
        )

    @property
    def version(self) -> str:
        return f"{self.model_id}/{self.run}"

    def get(self, t: Timer) -> T:
        with self._lock:  # two cold requests load the model once
            if self._model is not None:
                return self._model
            root = self._root or weights_dir()
            path = root / self.model_id / self.run / self.filename
            with t.stage("model_load"):  # the hash too: it is part of the cold start
                try:
                    digest = file_sha256(path)
                except FileNotFoundError:
                    raise CheckFailure("MODEL_MISSING") from None
                except OSError:
                    raise CheckFailure("MODEL_UNREADABLE") from None
                if digest != self.sha256:
                    raise CheckFailure("MODEL_HASH_MISMATCH")
                try:
                    self._model = self._loader(path)
                except Exception:  # corrupt file matching its hash, runtime mismatch
                    raise CheckFailure("MODEL_UNREADABLE") from None
            return self._model
