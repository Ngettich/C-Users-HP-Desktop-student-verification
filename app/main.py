"""FastAPI application for the student verification system."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
import pandas as pd

from app.dataset import (
    default_dataset_path,
    detect_serial_column,
    load_from_path,
    load_from_upload,
    normalize_serial,
)
from app.db import Database

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "verification.db"

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class AppState:
    def __init__(self) -> None:
        self.db = Database(DB_PATH)
        self.df: Optional[pd.DataFrame] = None
        self.dataset_fp: str = ""
        self.dataset_name: str = ""
        self.serial_column: str = ""
        self.default_path: Path = default_dataset_path()

    def ensure_loaded(self) -> None:
        if self.df is not None:
            return

        path = self.default_path

        if not path.exists():
            self.df = pd.DataFrame()
            self.dataset_fp = "empty"
            self.dataset_name = "(no default file)"
            self.serial_column = ""
            return

        df, fp, name = load_from_path(path)
        self._set_dataframe(df, fp, name)

    def _set_dataframe(self, df: pd.DataFrame, fp: str, name: str) -> None:
        self.df = df
        self.dataset_fp = fp
        self.dataset_name = name

        cols = list(df.columns)

        self.serial_column = detect_serial_column(cols) if cols else ""

    def snapshot(self) -> dict[str, Any]:
        self.ensure_loaded()

        assert self.df is not None

        cols = list(self.df.columns)

        return {
            "dataset_name": self.dataset_name,
            "dataset_fp": self.dataset_fp,
            "row_count": int(len(self.df)),
            "columns": cols,
            "serial_column": self.serial_column,
            "default_path": str(self.default_path),
        }


state = AppState()

app = FastAPI(title="Student Verification System")

app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)


@app.on_event("startup")
def _startup() -> None:
    state.ensure_loaded()


# ============================================
# FIXED TEMPLATE RESPONSE
# ============================================

@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> Any:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "page_title": "Student verification system"
        }
    )


@app.get("/api/bootstrap")
def bootstrap() -> dict[str, Any]:
    snap = state.snapshot()

    return {
        "ok": True,
        **snap,
    }


class SearchBody(BaseModel):
    officer: str = Field(..., min_length=1)
    serial: str = Field(..., min_length=1)


@app.post("/api/search")
def search(body: SearchBody) -> dict[str, Any]:
    state.ensure_loaded()

    if state.df is None or state.df.empty or not state.serial_column:
        raise HTTPException(
            status_code=400,
            detail="No dataset loaded"
        )

    officer = body.officer.strip()
    serial = normalize_serial(body.serial)
    fp = state.dataset_fp

    state.db.append_history(
        dataset_fp=fp,
        dataset_name=state.dataset_name,
        officer=officer,
        serial=serial,
        event="search",
        detail=None,
    )

    issued = state.db.get_issued(fp, serial)

    if issued:
        return {
            "status": "already_issued",
            "issued_by": issued["issued_by"],
            "issued_at": issued["issued_at"],
        }

    col = state.serial_column

    matches = state.df[
        state.df[col].map(normalize_serial) == serial
    ]

    if matches.empty:
        return {
            "status": "not_found"
        }

    row = matches.iloc[0].to_dict()

    for k, v in list(row.items()):

        if pd.isna(v):
            row[k] = ""

        elif hasattr(v, "item"):

            try:
                row[k] = v.item()

            except Exception:
                row[k] = str(v)

        else:
            row[k] = str(v) if v is not None else ""

    return {
        "status": "ok",
        "record": row,
        "columns": list(state.df.columns),
    }


class SubmitBody(BaseModel):
    officer: str = Field(..., min_length=1)
    serial: str = Field(..., min_length=1)
    record: dict[str, Any]


@app.post("/api/submit")
def submit(body: SubmitBody) -> dict[str, Any]:

    state.ensure_loaded()

    if state.df is None or state.df.empty or not state.serial_column:
        raise HTTPException(
            status_code=400,
            detail="No dataset loaded"
        )

    officer = body.officer.strip()
    serial = normalize_serial(body.serial)
    fp = state.dataset_fp

    existing = state.db.get_issued(fp, serial)

    if existing:
        raise HTTPException(
            status_code=409,
            detail="This student was already issued for the current dataset.",
        )

    state.db.record_issued(fp, serial, officer)

    state.db.append_history(
        dataset_fp=fp,
        dataset_name=state.dataset_name,
        officer=officer,
        serial=serial,
        event="submit",
        detail={"record": body.record},
    )

    issued = state.db.get_issued(fp, serial)

    return {
        "ok": True,
        "issued_by": issued["issued_by"] if issued else officer,
        "issued_at": issued["issued_at"] if issued else "",
    }


@app.post("/api/dataset/upload")
async def dataset_upload(
    file: UploadFile = File(...)
) -> dict[str, Any]:

    data = await file.read()

    if not data:
        raise HTTPException(
            status_code=400,
            detail="Empty file"
        )

    try:
        df, fp, name = load_from_upload(
            file.filename or "upload.csv",
            data
        )

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read file: {exc}"
        ) from exc

    state._set_dataframe(df, fp, name)

    state.db.append_history(
        dataset_fp=fp,
        dataset_name=name,
        officer="(system)",
        serial="",
        event="dataset_load",
        detail={"source": "upload"},
    )

    return {
        "ok": True,
        **state.snapshot(),
    }


@app.post("/api/dataset/reload-default")
def dataset_reload_default(
    dataset_path: Optional[str] = Query(None)
) -> dict[str, Any]:

    path = state.default_path

    if dataset_path:
        path = Path(dataset_path).expanduser()

    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"File not found: {path}"
        )

    try:
        df, fp, name = load_from_path(path)

    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read file: {exc}"
        ) from exc

    state.default_path = path

    state._set_dataframe(df, fp, name)

    state.db.append_history(
        dataset_fp=fp,
        dataset_name=name,
        officer="(system)",
        serial="",
        event="dataset_load",
        detail={
            "source": "path",
            "path": str(path)
        },
    )

    return {
        "ok": True,
        **state.snapshot(),
    }


@app.get("/api/history")
def history(limit: int = 200) -> dict[str, Any]:

    items = state.db.list_history(limit=limit)

    return {
        "ok": True,
        "items": items,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host="127.0.0.1",
        port=8000
    )
