"""How much could any model win? The ceiling in several fake worlds, side by side.

    python scripts/run_ceiling.py 1 2 3          # one process per seed, about 2 minutes

Writes data/processed/ceiling.csv (fake data only), which notebooks/05_prognostics.ipynb shows.
"""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pofp.sim.ceiling import ceiling_of_seed  # noqa: E402

if __name__ == "__main__":
    seeds = [int(a) for a in sys.argv[1:]] or [1, 2, 3]
    with ProcessPoolExecutor(max_workers=min(3, len(seeds))) as pool:
        table = pd.DataFrame(pool.map(ceiling_of_seed, seeds)).set_index("seed")
    table.to_csv(ROOT / "data" / "processed" / "ceiling.csv")
    print(table.round(4).to_string())
