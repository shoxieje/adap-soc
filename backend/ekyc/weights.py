"""Where trained model weights live (D-038).

`WEIGHTS_DIR` from the environment, else `data/weights/` at the repo root. In the backend
container that default is `/app/data/weights`, the read-only mount in `compose.yml`.
"""

import os
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]


def weights_dir() -> Path:
    return Path(os.environ.get("WEIGHTS_DIR") or _REPO_ROOT / "data" / "weights")
