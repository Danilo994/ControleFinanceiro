"""Extrai as palavras do PDF com posição, agrupadas em linhas visuais."""
from __future__ import annotations

import io
import logging

from app.importers.base import Page, StatementParseError, Word

ROW_TOLERANCE = 3.0  # pontos: palavras com 'top' até essa distância formam a mesma linha


def group_rows(words: list[Word], tops: list[float]) -> Page:
    """Agrupa palavras em linhas pela coordenada vertical e ordena cada linha da esquerda p/ direita."""
    order = sorted(range(len(words)), key=lambda i: (tops[i], words[i].x0))
    rows: Page = []
    current: list[Word] = []
    start = None
    for i in order:
        if start is None or tops[i] - start > ROW_TOLERANCE:
            if current:
                rows.append(sorted(current, key=lambda w: w.x0))
            current, start = [], tops[i]
        current.append(words[i])
    if current:
        rows.append(sorted(current, key=lambda w: w.x0))
    return rows


def extract_pages(data: bytes) -> list[Page]:
    import pdfplumber

    logging.getLogger("pdfminer").setLevel(logging.ERROR)
    try:
        pages: list[Page] = []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for page in pdf.pages:
                raw = page.extract_words(keep_blank_chars=False, use_text_flow=False)
                words = [Word(w["x0"], w["x1"], w["text"]) for w in raw]
                pages.append(group_rows(words, [w["top"] for w in raw]))
        return pages
    except Exception as exc:  # PDF corrompido, protegido por senha etc.
        raise StatementParseError(f"Não foi possível ler o PDF: {exc}") from exc
