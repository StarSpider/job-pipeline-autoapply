"""Row storage behind the sheet.

GoogleSheetStore talks to Google Sheets; MemoryStore keeps everything in memory
(used by tests and by --offline runs). Both expose the same small API:

    ensure_tab(tab)              create the tab / missing columns / dropdowns
    rows(tab_name, refresh)      list of dicts, each with "_row" (sheet row number)
    append(tab_name, values)     add a row, returns its row number
    update(tab_name, row, vals)  change only the given columns of one row
    flush()                      send queued writes (Google only)

Writes are queued and sent in one batch per flush() to stay inside Google's
rate limits. Values are written RAW, so text from job pages can never run as
a spreadsheet formula.
"""

from __future__ import annotations

import time
from typing import Any, Protocol

from .schema import Tab


def _col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.1f}" if v != int(v) else str(int(v))
    return str(v)


class Store(Protocol):
    def ensure_tab(self, tab: Tab) -> None: ...
    def rows(self, tab_name: str, refresh: bool = False) -> list[dict]: ...
    def append(self, tab_name: str, values: dict) -> int: ...
    def update(self, tab_name: str, row: int, values: dict) -> None: ...
    def flush(self) -> None: ...


class _Table:
    """In-memory copy of one tab: header + rows (list of string lists)."""

    def __init__(self, header: list[str], data: list[list[str]]):
        self.header = header
        self.data = data

    def col(self, name: str) -> int:
        return self.header.index(name)

    def as_dicts(self) -> list[dict]:
        out = []
        for i, r in enumerate(self.data):
            if not any(c.strip() for c in r):
                continue
            d = {h: (r[j] if j < len(r) else "") for j, h in enumerate(self.header) if h}
            d["_row"] = i + 2
            out.append(d)
        return out


class MemoryStore:
    def __init__(self) -> None:
        self.tables: dict[str, _Table] = {}

    def ensure_tab(self, tab: Tab) -> None:
        t = self.tables.setdefault(tab.name, _Table([], []))
        for c in tab.columns:
            if c not in t.header:
                t.header.append(c)

    def rows(self, tab_name: str, refresh: bool = False) -> list[dict]:
        return self.tables[tab_name].as_dicts()

    def append(self, tab_name: str, values: dict) -> int:
        t = self.tables[tab_name]
        row = [""] * len(t.header)
        for k, v in values.items():
            if k in t.header:
                row[t.col(k)] = _cell(v)
        t.data.append(row)
        return len(t.data) + 1

    def update(self, tab_name: str, row: int, values: dict) -> None:
        t = self.tables[tab_name]
        r = t.data[row - 2]
        r.extend([""] * (len(t.header) - len(r)))
        for k, v in values.items():
            if k in t.header:
                r[t.col(k)] = _cell(v)

    def flush(self) -> None:
        pass


class GoogleSheetStore:
    """Google Sheets backend (gspread). Reads a whole tab at once and caches it."""

    def __init__(self, spreadsheet) -> None:
        self.ss = spreadsheet
        self.tables: dict[str, _Table] = {}
        self.ws: dict[str, Any] = {}
        self.pending: list[dict] = []

    # ---------- setup ----------
    def ensure_tab(self, tab: Tab) -> None:
        import gspread

        try:
            ws = self.ss.worksheet(tab.name)
        except gspread.WorksheetNotFound:
            ws = self.ss.add_worksheet(title=tab.name, rows=1000, cols=max(len(tab.columns), 10))
        self.ws[tab.name] = ws
        header = [h.strip() for h in (ws.row_values(1) or [])]
        missing = [c for c in tab.columns if c not in header]
        if missing:
            header = header + missing
            if ws.col_count < len(header):
                ws.add_cols(len(header) - ws.col_count)
            ws.update(range_name=f"A1:{_col_letter(len(header))}1", values=[header], value_input_option="RAW")
        self._format(ws, tab, header)
        self.tables.pop(tab.name, None)

    def _format(self, ws, tab: Tab, header: list[str]) -> None:
        sid = ws.id
        reqs: list[dict] = [
            {"updateSheetProperties": {
                "properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1}},
                "fields": "gridProperties.frozenRowCount"}},
            {"repeatCell": {
                "range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {"userEnteredFormat": {
                    "textFormat": {"bold": True, "foregroundColor": {"red": 1, "green": 1, "blue": 1}},
                    "backgroundColor": {"red": 0.10, "green": 0.10, "blue": 0.18}}},
                "fields": "userEnteredFormat(textFormat,backgroundColor)"}},
        ]
        for name, values in tab.dropdowns.items():
            if name not in header:
                continue
            ci = header.index(name)
            reqs.append({"setDataValidation": {
                "range": {"sheetId": sid, "startRowIndex": 1, "endRowIndex": 5000,
                          "startColumnIndex": ci, "endColumnIndex": ci + 1},
                "rule": {"condition": {"type": "ONE_OF_LIST",
                                       "values": [{"userEnteredValue": v} for v in values]},
                         "strict": False, "showCustomUi": True}}})
        for name, px in tab.widths.items():
            if name in header:
                ci = header.index(name)
                reqs.append({"updateDimensionProperties": {
                    "range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": ci, "endIndex": ci + 1},
                    "properties": {"pixelSize": px}, "fields": "pixelSize"}})
        self.ss.batch_update({"requests": reqs})

    # ---------- read ----------
    def _ws(self, tab_name: str):
        """Worksheet by name, opened on first use (reads work without ensure_tab)."""
        if tab_name not in self.ws:
            self.ws[tab_name] = self._retry(lambda: self.ss.worksheet(tab_name))
        return self.ws[tab_name]

    def _table(self, tab_name: str, refresh: bool = False) -> _Table:
        if refresh or tab_name not in self.tables:
            self.flush()
            values = self._retry(lambda: self._ws(tab_name).get_all_values())
            header = [h.strip() for h in values[0]] if values else []
            self.tables[tab_name] = _Table(header, [list(r) for r in values[1:]])
        return self.tables[tab_name]

    def rows(self, tab_name: str, refresh: bool = False) -> list[dict]:
        return self._table(tab_name, refresh).as_dicts()

    # ---------- write ----------
    def append(self, tab_name: str, values: dict) -> int:
        t = self._table(tab_name)
        row = [""] * len(t.header)
        t.data.append(row)
        rownum = len(t.data) + 1
        self.update(tab_name, rownum, values)
        return rownum

    def update(self, tab_name: str, row: int, values: dict) -> None:
        t = self._table(tab_name)
        r = t.data[row - 2]
        r.extend([""] * (len(t.header) - len(r)))
        for k, v in values.items():
            if k not in t.header:
                continue
            ci = t.col(k)
            r[ci] = _cell(v)
            self.pending.append({"range": f"'{tab_name}'!{_col_letter(ci + 1)}{row}", "values": [[r[ci]]]})

    def flush(self) -> None:
        if not self.pending:
            return
        batch, self.pending = self.pending, []
        self._retry(lambda: self.ss.values_batch_update(
            {"valueInputOption": "RAW", "data": batch}))

    @staticmethod
    def _retry(fn, tries: int = 5):
        """Back off on Google's per-minute quota (HTTP 429) and brief 5xx errors."""
        import gspread

        for i in range(tries):
            try:
                return fn()
            except gspread.exceptions.APIError as e:
                code = getattr(e.response, "status_code", 0)
                if code in (429, 500, 502, 503) and i < tries - 1:
                    time.sleep(2 ** i * 5)
                    continue
                raise
            except Exception as e:
                # Dropped/stale connections ("Connection reset by peer") and token
                # refresh failures: retry quickly, a fresh connection usually works.
                import requests
                from google.auth.exceptions import TransportError
                if isinstance(e, (requests.exceptions.ConnectionError, TransportError)) and i < tries - 1:
                    time.sleep(1.5 * (i + 1))
                    continue
                raise
