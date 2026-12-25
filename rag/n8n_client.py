"""n8n üzerinden çalışan tamamen yerel RAG (Ollama bge-m3 + qwen2.5 + Qdrant) için ince istemci.
Streamlit uygulaması N8N_RAG_URL tanımlıysa bu kanalı kullanır; hata/zaman aşımında yerel BM25 motoruna döner.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

import requests

DEFAULT_URL = os.getenv("N8N_RAG_URL", "").strip()  # ör. http://n8n:5678/webhook/rag (Docker ağı)
PUBLIC_URL = "https://n8n.wallmart.duckdns.org/webhook/rag"


def ask_n8n(question: str, url: Optional[str] = None, timeout: int = 240) -> Dict[str, Any]:
    """Döndürür: {answer, mode, confidence, sources[{source, section, score, preview}]} ya da {'error': ...}."""
    target = (url or DEFAULT_URL or PUBLIC_URL).strip()
    try:
        r = requests.post(target, json={"question": question}, timeout=timeout)
        r.raise_for_status()
        data = r.json()
    except Exception as exc:  # ağ, zaman aşımı, JSON
        return {"error": f"{type(exc).__name__}: {exc}"}
    sources: List[Dict[str, Any]] = []
    for s in data.get("sources") or []:
        sources.append({"source": s.get("source", ""), "section": s.get("section", ""), "score": s.get("score", 0), "preview": ""})
    return {
        "answer": (data.get("answer") or "").strip(),
        "mode": data.get("mode", "n8n_ollama"),
        "confidence": float(data.get("confidence") or 0.0),
        "sources": sources,
        "model": data.get("model", "qwen2.5:3b"),
    }
