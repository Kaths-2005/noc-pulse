"""Load the cleaned readings from SQLite into aligned numpy matrices.

Matrix shape = (n_cells, n_intervals). Missing readings are NaN / present=False,
so "no reading" can never be confused with "down" (R4).
"""
import sqlite3
from dataclasses import dataclass

import numpy as np
import pandas as pd

import config


@dataclass
class Dataset:
    cells: pd.DataFrame          # cell_id, site_id, vendor, status, decommissioned_ts (epoch or NaN)
    t0: int                      # epoch of first interval
    n_int: int
    present: np.ndarray          # bool
    avail: np.ndarray            # float, NaN where missing
    dl: np.ndarray               # raw running counter
    prb_raw: np.ndarray
    rrc: np.ndarray
    drops: np.ndarray
    attempts: np.ndarray

    @property
    def n_cells(self):
        return len(self.cells)

    def ts_of(self, idx):
        return self.t0 + int(idx) * config.INTERVAL_SEC

    @property
    def intervals_per_day(self):
        return 86400 // config.INTERVAL_SEC


def load_cells(path=None):
    df = pd.read_csv(path or config.CELLS_CSV)
    dec = pd.to_datetime(df["decommissioned_at"], utc=True, errors="coerce")
    df["decommissioned_ts"] = dec.map(lambda x: x.timestamp() if pd.notna(x) else np.nan)
    return df


def load_dataset(db_path=None, cells_path=None):
    cells = load_cells(cells_path)
    conn = sqlite3.connect(db_path or config.DB_PATH)
    df = pd.read_sql_query("SELECT cell_id, ts, dl_bytes_total, prb_raw, rrc_conn, drop_calls, "
                           "call_attempts, avail_sec FROM readings", conn)
    conn.close()
    t0, t1 = int(df.ts.min()), int(df.ts.max())
    n_int = (t1 - t0) // config.INTERVAL_SEC + 1
    ci = df.cell_id.map({c: i for i, c in enumerate(cells.cell_id)})
    keep = ci.notna()
    df, ci = df[keep], ci[keep].astype(int).to_numpy()
    ti = ((df.ts.to_numpy() - t0) // config.INTERVAL_SEC).astype(int)

    def mat(col):
        m = np.full((len(cells), n_int), np.nan)
        m[ci, ti] = df[col].to_numpy(dtype=float)
        return m
    present = np.zeros((len(cells), n_int), dtype=bool)
    present[ci, ti] = True
    return Dataset(cells, t0, n_int, present, mat("avail_sec"), mat("dl_bytes_total"),
                   mat("prb_raw"), mat("rrc_conn"), mat("drop_calls"), mat("call_attempts"))
