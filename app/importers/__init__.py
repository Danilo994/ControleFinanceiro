"""Leitura de extratos bancários em PDF."""
from __future__ import annotations

from app.importers import itau, nubank
from app.importers.base import ParsedStatement, StatementLine, StatementParseError
from app.importers.pdfwords import extract_pages

SUPPORTED = "Itaú (extrato de conta corrente) e Nubank (extrato da conta)"


def parse_pages(pages) -> ParsedStatement:
    if nubank.is_nubank(pages):  # antes do Itaú: o extrato do Nubank cita "ITAÚ" em transferências
        return nubank.parse(pages)
    if itau.is_itau(pages):
        return itau.parse(pages)
    raise StatementParseError(f"Formato de extrato não reconhecido. Suportados: {SUPPORTED}.")


def parse_statement(data: bytes) -> ParsedStatement:
    return parse_pages(extract_pages(data))


__all__ = ["ParsedStatement", "StatementLine", "StatementParseError", "parse_statement", "parse_pages"]
