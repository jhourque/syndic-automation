"""Recherche documentaire : noms et contenu texte (.txt/.md). Les PDF ne sont pas lus (aucune dépendance)."""
from __future__ import annotations

import unicodedata

from syndic.adapters.base import DocumentRepository

TEXT_EXT = (".txt", ".md")


def _n(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s.lower()) if not unicodedata.combining(c))


def search_documents(docs: DocumentRepository, folder: str, query: str, max_snippets: int = 3) -> dict:
    q = _n(query)
    hits, unreadable = [], []
    for m in docs.list_files(folder, {"recursive": True}):
        snippets = []
        if m.name.lower().endswith(TEXT_EXT):
            text = docs.read_file(m.path).decode("utf-8", errors="replace")
            snippets = [ln.strip()[:240] for ln in text.splitlines() if q in _n(ln)][:max_snippets]
        else:
            unreadable.append(m.path)
        by_name = q in _n(m.name)
        if by_name or snippets:
            hits.append({"path": m.path, "sha256": m.sha256, "match": "nom" if by_name and not snippets else "contenu",
                         "snippets": snippets})
    return {"query": query, "folder": folder, "hits": hits,
            "not_searchable_by_content": unreadable,
            "note": "Seuls les .txt/.md sont lus ; les autres formats ne sont cherchés que par leur nom."}
