"""Load tabular datasets with pandas and detect a serial column."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
from typing import Optional

import pandas as pd

SERIAL_CANDIDATES = (
    "studentID",
    "StudentID",
    "serial",
    "Serial",
    "SERIAL",
    "Roll No",
    "RollNo",
    "roll_no",
    "student_id",
    "Student_ID",
    "id",
    "ID",
)


def _fingerprint_for_path(path: Path) -> str:
    st = path.stat()
    raw = f"{path.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8", errors="replace")
    return hashlib.sha256(raw).hexdigest()[:24]


def _fingerprint_for_bytes(filename: str, data: bytes) -> str:
    sample = data[: min(len(data), 50_000)]
    raw = f"upload:{filename}|{len(data)}|".encode() + sample
    return hashlib.sha256(raw).hexdigest()[:24]


def detect_serial_column(columns: list[str]) -> str:
    lowered = {c.lower(): c for c in columns}
    for cand in SERIAL_CANDIDATES:
        if cand in columns:
            return cand
        key = cand.lower()
        if key in lowered:
            return lowered[key]
    return columns[0]


def _read_dataframe(path: Path) -> pd.DataFrame:
    suffix = path.suffix.lower()
    if suffix == ".csv" or suffix == ".tsv":
        sep = "\t" if suffix == ".tsv" else ","
        return pd.read_csv(path, sep=sep)
    if suffix in (".xlsx", ".xlsm", ".xls"):
        return pd.read_excel(path)
    if suffix == ".json":
        return pd.read_json(path)
    if suffix == ".parquet":
        return pd.read_parquet(path)
    if suffix in (".feather",):
        return pd.read_feather(path)
    raise ValueError(f"Unsupported file extension: {suffix}")


def _read_dataframe_from_bytes(filename: str, data: bytes) -> pd.DataFrame:
    suffix = Path(filename).suffix.lower()
    bio = io.BytesIO(data)
    if suffix == ".csv" or suffix == ".tsv":
        sep = "\t" if suffix == ".tsv" else ","
        return pd.read_csv(bio, sep=sep)
    if suffix in (".xlsx", ".xlsm"):
        return pd.read_excel(bio)
    if suffix == ".json":
        return pd.read_json(bio)
    if suffix == ".parquet":
        return pd.read_parquet(bio)
    if suffix in (".feather",):
        return pd.read_feather(bio)
    raise ValueError(f"Unsupported upload type: {suffix}")


def normalize_serial(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    s = str(value).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        return s[:-2]
    return s


def load_from_path(path: Path) -> tuple[pd.DataFrame, str, str]:
    if not path.exists():
        raise FileNotFoundError(str(path))
    df = _read_dataframe(path)
    df = df.fillna("")
    fp = _fingerprint_for_path(path)
    return df, fp, path.name


def load_from_upload(filename: str, data: bytes) -> tuple[pd.DataFrame, str, str]:
    df = _read_dataframe_from_bytes(filename, data)
    df = df.fillna("")
    fp = _fingerprint_for_bytes(filename, data)
    return df, fp, filename


def default_dataset_path() -> Path:
    raw = os.environ.get(
        "DEFAULT_DATASET_PATH",
        r"C:\Users\HP\Desktop\students.csv",
    )
    return Path(raw).expanduser()
