"""The $40M question again on the corrected problem (``corrections.py``). Same search and tests as ``opt_dollars``.

    OMP_NUM_THREADS=2 .venv/bin/python -m atx_bike.packages.opt_final

Writes to ``data/outputs/packages/opt_final/``.
"""

from __future__ import annotations

import pandas as pd

from atx_bike.packages import corrections, opt_dollars

if __name__ == "__main__":
    opt_dollars._load_published = opt_dollars.load
    opt_dollars.load = corrections.load
    opt_dollars.OUT = opt_dollars.ROOT / "opt_final"
    opt_dollars.PATH_PER_MILE = corrections.PATH_PER_MILE
    pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 200)
    for k, v in opt_dollars.run().items():
        print(f"\n== {k}\n{v.round(3).to_string() if hasattr(v, 'to_string') else v}", flush=True)
