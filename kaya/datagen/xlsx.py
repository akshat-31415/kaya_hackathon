"""Render simple synthetic XLSX workbooks with openpyxl."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook

from kaya.datagen import FOOTER


def render_xlsx(path: str | Path, sheets: dict[str, list[list]], footer: bool = True) -> Path:
    """Write one sheet per entry (first row = header). With footer=True, a blank row then the footer note follow."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(title=name[:31])
        for r in rows:
            ws.append(list(r))
        if footer:
            ws.append([])
            ws.append([FOOTER])
    wb.save(p)
    return p
