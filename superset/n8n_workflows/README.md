# n8n RAG iş akışları (Bölüm 2)

Tamamen yerel çalışır; dış LLM API'si kullanılmaz.

| Bileşen | Konteyner | Görev |
|---|---|---|
| n8n | `n8n` → https://n8n.wallmart.duckdns.org | İş akışı motoru (webhook, retrieval, LLM zinciri) |
| Ollama | `ollama` | `bge-m3` (çok dilli embedding, 1024 boyut) + `qwen2.5:3b` (yanıt üretimi, CPU) |
| Qdrant | `qdrant` | Vektör veritabanı, koleksiyon `ybs305_grup6` (72 bölüm) |

**RAG 1 · Bilgi Tabanını Qdrant'a Yükle** — `rag_kb/chunks.jsonl` (README, veri sözlüğü, model kartı, DuckDB plan özetleri) → bge-m3 → Qdrant. Bölme yapılmaz; her bölüm tek vektördür. Belgeler değişince yeniden çalıştırın.

**RAG 2 · Soru-Cevap Webhook** — `POST https://n8n.wallmart.duckdns.org/webhook/rag` `{"question": "..."}` → en yakın 6 bölüm → kapsam kontrolü (benzerlik ≥ 0,50 veya proje anahtar sözcüğü) → qwen2.5:3b yalnızca bağlamdan yanıtlar; bağlam yetersizse "bilgi bulamadım", kapsam dışıysa ret. Yanıt: `{answer, mode, confidence, sources[]}`. Süre: 8–20 sn (2–4 CPU, GPU yok).

Kalibrasyon: 12 proje içi sorunun 12'si doğru bölümü ilk sırada buldu (min 0,40, medyan 0,61); 12 proje dışı sorunun en yükseği 0,49.

İçe aktarma: n8n → Workflows → Import from file → bu klasördeki JSON'lar; Ollama ve Qdrant kimlik bilgilerini (`http://ollama:11434`, `http://qdrant:6333`) oluşturup düğümlere bağlayın.
