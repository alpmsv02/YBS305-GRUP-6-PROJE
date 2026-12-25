# Sistem Konsepti — DC Planning: Talep Odaklı Depo Yerleşimi ve Dağıtım Planlama Sistemi

YBS305 Grup 6 · Sürüm 1.0 · Aralık 2026

## 1. Tek cümleyle

**DC Planning**, bir perakende dağıtım ağının (merkez hub → 3 bölgesel dağıtım merkezi → 10 mağaza) her hafta verdiği dört kararı
— *ne kadar talep gelecek, ürün depoda nereye konacak, her mağazaya ne kadar gönderilecek, hangi sıklıkla taşınacak* —
tek bir veri hattı ve tek bir karar ekranı üzerinden, veriye dayalı olarak üreten bir karar destek sistemidir.

## 2. Sistemin çözdüğü problem

Bölgesel dağıtım merkezlerinde planlama genellikle üç kopuk tabloyla yapılır: satış geçmişi, depo yerleşim listesi ve nakliye planı.
Sonuç: hızlı dönen ürünler rampadan uzakta durur, bazı mağazalara fazla bazılarına az mal gider, tırlar yarı dolu çıkar.
Sistem bu üç tabloyu **aynı talep sinyalinden** türetir; böylece depo yerleşimi, sevkiyat miktarı ve teslimat sıklığı birbiriyle tutarlı olur.

## 3. Kullanıcılar ve kararları

| Rol | Haftalık sorusu | Sistemin verdiği çıktı | Ekran |
|---|---|---|---|
| **Hub planlamacısı** | Her bölgesel DC'ye bu hafta kaç tır, ne zaman? | Hub → DC ikmal planı: adet, tır sayısı, tedarik süresi, yoldaki stok, maliyet | Lojistik Ağı |
| **Depo (DC) müdürü** | Hangi ürün hangi bölgeye? Toplama sırası ne? | SKU → HOT / WARM / COLD bölgesi, toplama sırası (picking rank), ABC-XYZ sınıfı | Depo Yerleşimi |
| **Mağaza ikmal planlamacısı** | Her mağazaya her üründen kaç adet? | Haftalık sevkiyat emri: ML tahmini + emniyet stoku, Bölüm 1 planıyla fark, CSV/Excel | Tahmin & Sevkiyat Planlama |
| **Nakliye planlamacısı** | Mağazaya haftada kaç kez gidilecek? | Taşıma + stok maliyetini en küçükleyen teslimat sıklığı (1/2/3/5/7) ve program | Lojistik Ağı |
| **Yönetici** | Ağ nasıl gidiyor, model işe yarıyor mu? | KPI'lar, model-vs-baseline etkisi (fill rate, fazla stok, tır sayısı) | Genel Bakış, Model Değerlendirme |

## 4. Karar döngüsü (haftalık)

```
 ┌───────────────┐    ┌────────────────┐    ┌─────────────────┐    ┌──────────────────┐
 │ 1. TALEP      │ →  │ 2. YERLEŞİM    │ →  │ 3. DAĞITIM      │ →  │ 4. TAŞIMA        │
 │ gelecek hafta │    │ ABC × XYZ →    │    │ SKU × mağaza    │    │ hub→DC tır planı │
 │ SKU × mağaza  │    │ HOT/WARM/COLD  │    │ sevkiyat emri   │    │ DC→mağaza sıklık │
 └───────────────┘    └────────────────┘    └─────────────────┘    └──────────────────┘
         ▲                                                                   │
         └──────────── 5. İZLEME: gerçekleşen vs plan, model hatası, KPI ────┘
```

1. **Talep** — LightGBM (Tweedie) modeli 35 özellikle (geçmiş satış, fiyat, SNAP, etkinlik, mevsim, hava) her SKU × mağaza için gelecek haftanın adedini ve P10–P90 aralığını üretir. Yedek: 13 haftalık ortalama (Bölüm 1 yöntemi).
2. **Yerleşim** — Her depo seviyesinde (hub ve üç DC ayrı ayrı) SKU'lar ciro payına göre A/B/C, talep düzensizliğine göre X/Y/Z sınıflanır; AX–AY → HOT (rampaya yakın), AZ/BX/BY → WARM, kalan → COLD. Toplama sırası adede göre verilir.
3. **Dağıtım** — Sevkiyat = tahmin + emniyet stoku (hizmet seviyesi z × talep sapması). Mağaza bazında tüm SKU'lar için emir üretilir.
4. **Taşıma** — Hub → DC: haftalık ihtiyaç / tır kapasitesi; sefer maliyeti = mil × (ATRI maliyet + bölgesel dizel). DC → mağaza: 1/2/3/5/7 teslimat seçeneğinden taşıma + stok maliyeti toplamı en düşük olan seçilir.
5. **İzleme** — Hold-out test ve zamansal çapraz doğrulama ile model hatası; fill rate, fazla stok, tır sayısı KPI'ları; sapmalar bir sonraki haftanın eğitimine girer.

## 5. Mimari (katmanlar)

| Katman | Bileşen | Görev |
|---|---|---|
| Kaynak | Kaggle M5 (Walmart satış), Open-Meteo, OSRM/OpenStreetMap, EIA/FRED, ATRI, Walmart DC listesi | Ham veri ve dış sinyaller |
| Veri hattı | **dbt + DuckDB** — 6 staging, 12 mart, 73 test, dbt docs | Temiz, test edilmiş, belgelenmiş karar tabloları |
| Model | **LightGBM (Tweedie)**, 5 algoritma karşılaştırması, model kartı | Haftalık talep tahmini + aralık + açıklama |
| Karar motoru | `model/logistics.py` ve mart'lar | Emniyet stoku, sevkiyat, teslimat sıklığı, tır planı |
| Sunum | **Apache Superset** (yönetim panosu), **Streamlit** (operasyonel ekran, sevkiyat emri, simülatör), **Leaflet** harita | Rol bazlı ekranlar |
| Asistan | **n8n + Ollama (bge-m3, qwen2.5) + Qdrant** | Proje belgeleri ve karar tabloları üzerinde Türkçe soru-cevap; dış API yok |
| Altyapı | Docker Compose, Caddy (HTTPS), VPS | Tek sunucuda tüm sistem |

Veri akışı: ham CSV/API → `data/raw`, `data/external` → dbt (staging → marts) → `dc_planning.duckdb` → Superset doğrudan okur; `model/export_app_data.py` uygulama özetlerini (parquet/JSON) üretir; `superset/build_map.py` haritayı; `superset/rag_kb/build_kb.py` asistan bilgi tabanını.

## 6. Temel kavramlar (sözlük)

- **Merkez hub**: Tüm ağı besleyen ana depo (Bentonville, AR — varsayım). **Bölgesel DC**: Eyaletteki mağazalara sevkiyat yapan depo (Porterville CA, New Braunfels TX, Beaver Dam WI — gerçek Walmart RDC'leri).
- **ABC sınıfı**: Ciroya katkı. A = ilk %80, B = sonraki %15, C = son %5. **XYZ sınıfı**: Haftalık talebin değişkenlik katsayısı (σ/μ). X < 0,5 düzenli, Y < 1,0 orta, Z ≥ 1,0 düzensiz.
- **Depo bölgesi**: HOT = rampaya yakın, hızlı toplama; WARM = orta; COLD = uzak raf, düşük toplama sıklığı.
- **Toplama sırası (picking rank)**: Depo içinde adede göre sıra; 1 = en hızlı dönen ürün.
- **Emniyet stoku**: Talep belirsizliğine karşı tutulan ek miktar = z × σ (z: hizmet seviyesi, %95 için 1,65).
- **Önerilen sevkiyat**: ⌈tahmin + emniyet stoku⌉. **Teslimat sıklığı**: Haftada kaç kez mağazaya gidileceği.
- **WAPE**: Σ|gerçek − tahmin| / Σ gerçek; perakende tahmininde standart hata ölçüsü. **Fill rate**: Karşılanan talep oranı.
- **SNAP günü**: ABD gıda yardımı ödeme günleri; FOODS talebini belirgin artırır (WI +%33, TX +%17, CA +%10).

## 7. Sınırlar ve varsayımlar

Mağaza şehirleri ve hub konumu varsayımdır; M5 verisi 2014–2016 dönemine aittir; tır kapasitesi 20.000 adet, yakıt 6,5 mil/gal, stok taşıma %25/yıl sektör varsayımlarıdır; stoksuz kalma (satış = 0 ama talep var) veri setinden ayrıştırılamaz. Model otomatik sipariş vermez — insan onayı gerektiren bir karar desteğidir.

## 8. Geliştirme yol haritası

| Öncelik | İyileştirme | Değer |
|---|---|---|
| 1 | Rol bazlı giriş ekranı ("Ben hub planlamacısıyım / depo müdürüyüm / mağaza planlamacısıyım") → doğrudan ilgili karar ekranı | Sistemi teknoloji sekmeleri yerine karar akışı olarak sunar |
| 2 | Haftalık "planlama koşusu": tek tıkla tahmin → emir → tır planı → onay → dışa aktarım (CSV/Excel), koşu geçmişi | Operasyonel ürün hissi |
| 3 | Stoksuz kalma riski sınıflandırması (karar ağacı / lojistik regresyon / random forest, confusion matrix) | Ders 10 yöntemleri, erken uyarı |
| 4 | Birliktelik kuralları (Apriori) ile "birlikte satılan SKU'ları yan yana yerleştir" (affinity slotting) | Ders 11 yöntemleri, depo yerleşimine ikinci kriter |
| 5 | Plan vs gerçekleşen izleme ve otomatik yeniden eğitim (haftalık) | Kapalı döngü |
| 6 | Asistan: FAQ + varlık yönlendirmeli RAG, yapılandırılmış yanıt, çok dilli | Daha doğru, anlaşılır cevaplar |
| 7 | Senaryo kaydetme/karşılaştırma (dizel +%20, hizmet %99, SNAP haftası) | Yönetim sunumu |
