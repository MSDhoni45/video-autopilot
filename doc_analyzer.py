"""
Document / email analyzer — turn uploaded text content into creative briefs.

Accepts:
  - Plain .txt
  - .eml (parsed via stdlib email module)
  - .pdf (via pypdf)
  - .md, .rtf (treated as text)

Usage:
    from doc_analyzer import briefs_from_document
    briefs = briefs_from_document(path, user_note="", n_briefs=4)
"""
import email
import os
import re

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

from brief_generator import briefs_from_text


def _read_text_file(path: str) -> str:
    with open(path, "r", errors="ignore") as f:
        return f.read()


def _read_eml(path: str) -> str:
    with open(path, "rb") as f:
        msg = email.message_from_bytes(f.read())
    parts = [
        f"From: {msg.get('From','')}",
        f"To: {msg.get('To','')}",
        f"Subject: {msg.get('Subject','')}",
        f"Date: {msg.get('Date','')}",
        "",
    ]
    body = ""
    if msg.is_multipart():
        for p in msg.walk():
            ctype = p.get_content_type()
            if ctype == "text/plain":
                try:
                    body += p.get_payload(decode=True).decode(errors="ignore") + "\n"
                except Exception:
                    continue
        if not body:  # fallback: html stripped
            for p in msg.walk():
                if p.get_content_type() == "text/html":
                    raw = p.get_payload(decode=True).decode(errors="ignore")
                    body += re.sub(r"<[^>]+>", " ", raw)
                    break
    else:
        try:
            body = msg.get_payload(decode=True).decode(errors="ignore")
        except Exception:
            body = str(msg.get_payload())
    parts.append(body)
    return "\n".join(parts)


def _read_pdf(path: str) -> str:
    from pypdf import PdfReader
    r = PdfReader(path)
    return "\n\n".join((p.extract_text() or "") for p in r.pages)


def extract_text(path: str) -> str:
    """Dispatch on extension. Returns cleaned text (max ~15k chars to fit context)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        text = _read_pdf(path)
    elif ext == ".eml":
        text = _read_eml(path)
    else:
        text = _read_text_file(path)

    # Clean + clip
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.strip()
    if len(text) > 15000:
        text = text[:15000] + "\n\n[...truncated...]"
    return text


def briefs_from_document(path: str, user_note: str = "", n_briefs: int = 4) -> list[dict]:
    text = extract_text(path)
    if not text:
        raise RuntimeError(f"No text extracted from {path}")

    framing = (
        f"The user uploaded a document (email / pdf / text) as the source material.\n"
        f"Distill its core idea, offer, product, or narrative.\n"
        f"Then generate {n_briefs} distinct creative briefs for a short-form video that "
        f"communicates it visually.\n\n"
    )
    if user_note:
        framing += f"User note: {user_note}\n\n"
    framing += f"Document:\n---\n{text}\n---"

    return briefs_from_text(framing, n=n_briefs)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: doc_analyzer.py <path> [note]")
        sys.exit(1)
    path = sys.argv[1]
    note = " ".join(sys.argv[2:])
    for i, b in enumerate(briefs_from_document(path, note, n_briefs=3), 1):
        print(f"\n--- Brief {i}: {b.get('title')} ---")
        print(f"Hook: {b.get('hook')}")
        print(f"Treatment: {b.get('treatment')}")
