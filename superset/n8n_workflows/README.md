# n8n RAG 2.0 iş akışları (Bölüm 2)

Tamamen yerel çalışır; dış LLM API'si kullanılmaz. Bileşenler: **n8n** (iş akışı) · **Ollama** (`bge-m3` çok dilli embedding, `qwen2.5` yanıt üretimi, CPU) · **Qdrant** (vektör DB, koleksiyon `ybs305_grup6`).

## Bilgi tabanı — üç katman (`superset/rag_kb/build_kb.py` → `chunks.jsonl`)
| Katman | İçerik | Amaç |
|---|---|---|
| **concept** | `docs/sistem_konsepti.md`, `docs/model_karti.md`, README'nin iş problemi/varsayım bölümleri | "Bu sistem ne, nasıl kullanılır" türü kavramsal sorular |
| **faq** | 14 sık sorulan soru → doğrudan cevap (sayılar DuckDB'den üretilir; TR + RU/EN anahtar sözcükler) | Belirsiz/bütünleşik sorular ("en çok ihtiyaç olan ürün?") |
| **fact** | Her mağaza, her DC, hub, her depo bölgesi, model sonuçları, maliyet parametreleri, takvim etkileri — **bir varlık = bir parça**, doğal dil cümleleri | Sayısal sorular; tablo yerine cümle okumak küçük modeller için çok daha güvenilir |

Her parçanın `entities` (CA_3, PORTERVILLE, HOT, WAPE …) ve `layer` meta verisi vardır. Belgeler/mart'lar değişince: `python superset/rag_kb/build_kb.py` → n8n'de **RAG 1** iş akışını çalıştır (koleksiyonu önce sil).

## RAG 2 · Soru-Cevap (`POST https://n8n.wallmart.duckdns.org/webhook/rag`, `{"question": "..."}`)
1. **Qdrant Ara** — bge-m3 ile en yakın 12 parça.
2. **Sırala ve Bağlam Kur** (Code) — dil tespiti (tr/en/ru), sorudaki varlıkları çıkarır (mağaza, DC, şehir, bölge, metrik), varlık eşleşmesine +0,12 ve SSS/gerçek katmanına küçük bonus verir, başka mağazanın gerçeklerini cezalandırır, tekilleştirir, ilk 5'i bağlam yapar. Kapsam: benzerlik ≥ 0,50 veya proje anahtar sözcüğü (TR/EN/RU).
3. **Yerel LLM** — qwen2.5 yalnızca bağlamdan, sorunun dilinde, sabit biçimde yanıtlar: *Kısa cevap* → *Ayrıntılar* (madde, [n] kaynak) → *Nerede görülür* (uygulama ekranı). Tablo adları yalnızca teknik soruda; aritmetik yasak.
4. **Doğrula ve Biçimlendir** (Code) — cevaptaki her sayının bağlamda geçtiğini kontrol eder; geçmeyenleri ⚠ ile işaretler; kaynak satırını ekler. Yanıt: `{answer, mode, lang, confidence, verified, unverified_numbers, entities, sources[]}`.

Kalibrasyon (bge-m3, 24 soru): proje içi 12/12 doğru bölüm ilk sırada; proje dışı en yüksek benzerlik 0,49. Süre: 50–110 sn (2–4 CPU, GPU yok); kapsam dışı ret < 5 sn.

## Yerel çalıştırma
`superset/docker-compose.yml` içindeki `n8n`, `ollama`, `qdrant` servisleri; `ollama pull bge-m3 qwen2.5:3b`; n8n'de Ollama (`http://ollama:11434`) ve Qdrant (`http://qdrant:6333`) kimlik bilgileri; JSON'ları içe aktar; RAG 1'i çalıştır; RAG 2'yi etkinleştir. Streamlit uygulaması `N8N_RAG_URL=http://n8n:5678/webhook/rag` ile bu kanalı kullanır.
