"""RAG 2.0 bilgi tabanı üretici — üç katman, kısa ve doğal dilde parçalar.

  L1 Kavram & süreç : docs/sistem_konsepti.md, docs/model_karti.md (bölüm bazında), README'nin iş problemi/varsayımlar bölümleri
  L2 SSS (FAQ)      : sık sorulan ~40 soru için doğrudan, sayıları DuckDB'den çekilen cevaplar (TR + RU/EN eşanlamlı anahtar sözcükler)
  L3 Varlık gerçek. : her mağaza, her DC, her depo bölgesi, model metrikleri, maliyet parametreleri için TEK varlık = TEK parça

Her parça: {id, layer, source, section, entities[], lang_hints, text}. Çıktı: superset/rag_kb/chunks.jsonl (n8n RAG 1 iş akışı okur).
Kullanım: /root/ybs305/.venv/bin/python superset/rag_kb/build_kb.py
"""
from __future__ import annotations

import json
import pathlib
import re

import duckdb

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "superset" / "rag_kb" / "chunks.jsonl"
DB = ROOT / "data" / "warehouse" / "dc_planning.duckdb"

con = duckdb.connect(str(DB), read_only=True)
chunks: list[dict] = []


def add(cid, layer, source, section, text, entities=(), lang="tr"):
    chunks.append({"id": cid, "layer": layer, "source": source, "section": section,
                   "entities": sorted({e.upper() for e in entities}), "lang_hints": lang, "text": text.strip()})


def rows(sql):
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def tr_int(x):
    return f"{int(round(float(x))):,}".replace(",", ".")


def tr_num(x, d=1):
    return f"{float(x):,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def usd(x, d=0):
    return "$" + tr_num(x, d)


# ---------------------------------------------------------------- L1: concepts (markdown sections)
def md_sections(path: pathlib.Path, source: str, layer="concept", max_chars=1400):
    txt = path.read_text(encoding="utf-8")
    cur_h, buf, idx = source, [], 0
    def flush():
        nonlocal idx, buf
        body = "\n".join(buf).strip()
        buf = []
        if len(body) < 60:
            return
        parts = [body[i:i + max_chars] for i in range(0, len(body), max_chars)] if len(body) > max_chars else [body]
        for pt in parts:
            idx += 1
            ents = set(re.findall(r"\b(CA_\d|TX_\d|WI_\d|HOT|WARM|COLD|HUB|CA|TX|WI|WAPE|RMSE|SNAP|ABC|XYZ|LIGHTGBM)\b", pt.upper()))
            add(f"{source}#{idx}", layer, source, cur_h, f"{cur_h}\n{pt}", ents)
    for line in txt.splitlines():
        if line.startswith("## ") or line.startswith("# "):
            flush(); cur_h = line.lstrip("# ").strip()
        elif line.startswith("### "):
            flush(); cur_h = line.lstrip("# ").strip()
        else:
            buf.append(line)
    flush()


md_sections(ROOT / "docs" / "sistem_konsepti.md", "Sistem Konsepti")
md_sections(ROOT / "docs" / "model_karti.md", "Model Kartı")
readme = (ROOT / "README.md").read_text(encoding="utf-8")
for sec in ("1. İş problemi", "2. Veri kaynakları", "3. Mimari ve teknoloji yığını"):
    m = re.search(rf"## {re.escape(sec)}\n(.*?)(?=\n## |\Z)", readme, re.S)
    if m:
        body = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", m.group(1)).strip()
        for i, part in enumerate([body[j:j + 1400] for j in range(0, len(body), 1400)], 1):
            add(f"README#{sec[:2]}{i}", "concept", "README", sec, f"{sec}\n{part}")

# ---------------------------------------------------------------- L3: entity facts from DuckDB
stores = rows("""select p.*, s.city, s.state_id, r.distance_km as dc_distance_km from main_marts.mart_delivery_plan p
                 join main_marts.dim_store s using(store_id)
                 left join main_marts.fct_route r on r.leg_type='DC_TO_STORE' and r.dest_id=p.store_id order by p.store_id""")
cat_rep = rows("select store_id, cat_id, sum(recommended_weekly_qty) qty, count(*) skus from main_marts.mart_store_replenishment group by 1,2 order by 1,2")
top = rows("""select store_id, item_id, recommended_weekly_qty, warehouse_zone from (select *, row_number() over (partition by store_id order by recommended_weekly_qty desc) rn
              from main_marts.mart_store_replenishment) where rn<=5 order by store_id, rn""")
rev2y = {r["store_id"]: r["rev"] for r in rows("select store_id, sum(revenue) rev from main_marts.fct_sales_weekly group by 1")}
for s in stores:
    cats = ", ".join(f"{c['cat_id']} {tr_int(c['qty'])} adet ({c['skus']} SKU)" for c in cat_rep if c["store_id"] == s["store_id"])
    tops = "; ".join(f"{t['item_id']} ({tr_int(t['recommended_weekly_qty'])} adet/hafta, {t['warehouse_zone']})" for t in top if t["store_id"] == s["store_id"])
    text = (f"Mağaza {s['store_id']} ({s['city']}, {s['state_id']}) {s['dc_id']} bölgesel DC'sine ({'Porterville' if s['dc_id']=='CA' else 'New Braunfels' if s['dc_id']=='TX' else 'Beaver Dam'}) bağlıdır; DC'ye karayolu mesafesi {tr_num(s['distance_km'])} km, sürüş {tr_num(s['duration_hours'])} saat.\n"
            f"Önerilen haftalık sevkiyat: {tr_int(s['weekly_qty'])} adet (değeri {usd(s['weekly_value_usd'])}). Kategori kırılımı: {cats}.\n"
            f"Optimum teslimat sıklığı: haftada {s['optimal_deliveries_per_week']} ({s['schedule_label']}), {s['trips_per_week']} sefer/hafta. "
            f"Gidiş-dönüş sefer maliyeti {usd(s['round_trip_cost_usd'])}; haftalık taşıma {usd(s['transport_cost_week_usd'])}, stok taşıma {usd(s['holding_cost_week_usd'])}, toplam {usd(s['total_cost_week_usd'])}; adet başına taşıma {usd(s['transport_cost_per_unit_usd'],3)}.\n"
            f"2 yıllık ciro: {usd(rev2y.get(s['store_id'],0))}. En çok sevk edilen (en çok ihtiyaç duyulan) ürünler: {tops}.")
    add(f"store:{s['store_id']}", "fact", "mart_delivery_plan / mart_store_replenishment", f"Mağaza {s['store_id']} ({s['city']})", text,
        [s["store_id"], s["dc_id"], s["city"]])

dcs = rows("""select h.*, d.dc_name, d.city, d.walmart_dc_number, r.distance_km, r.duration_hours as dur, r.lead_time_days as lt, r.diesel_usd_gal as diesel
              from main_marts.mart_hub_supply_plan h join main_marts.dim_dc d using(dc_id) join main_marts.fct_route r on r.leg_type='HUB_TO_DC' and r.dest_id=h.dc_id order by h.dc_id""")
zones = rows("select dc_id, warehouse_zone, count(*) skus, round(avg(zero_day_share)*100) zero_pct from main_marts.mart_sku_abc_xyz group by 1,2 order by 1,2")
abc = rows("select dc_id, abc_class, count(*) n from main_marts.mart_sku_abc_xyz group by 1,2 order by 1,2")
for d in dcs:
    st_list = ", ".join(s["store_id"] for s in stores if s["dc_id"] == d["dc_id"])
    z = {r["warehouse_zone"]: r for r in zones if r["dc_id"] == d["dc_id"]}
    a = {r["abc_class"]: r["n"] for r in abc if r["dc_id"] == d["dc_id"]}
    text = (f"{d['dc_name']} ({d['city']}, Walmart DC no {d['walmart_dc_number']}) — bölgesel dağıtım merkezi, {d['n_stores']} mağazaya hizmet verir: {st_list}.\n"
            f"Merkez hub'a (Bentonville, AR) karayolu mesafesi {tr_num(d['distance_km'])} km, sürüş {tr_num(d['dur'])} saat, tedarik süresi {d['lt']} gün (sürüş + 1 gün elleçleme).\n"
            f"Haftalık ihtiyaç {tr_int(d['weekly_qty'])} adet → hub'dan haftada {d['trucks_per_week']} tır (20.000 adet/tır). Gidiş-dönüş sefer maliyeti {usd(d['round_trip_cost_usd'])}, haftalık taşıma {usd(d['transport_cost_week_usd'])}, adet başına {usd(d['transport_cost_per_unit_usd'],3)}; bölgesel dizel {usd(d['diesel'],3)}/gal; yoldaki stok {tr_int(d['pipeline_stock_units'])} adet.\n"
            f"Depo yerleşimi (son 52 hafta, bu DC'nin talebine göre): HOT {z['HOT']['skus']} SKU (sıfır satış günü %{int(z['HOT']['zero_pct'])}), WARM {z['WARM']['skus']} SKU, COLD {z['COLD']['skus']} SKU (sıfır satış günü %{int(z['COLD']['zero_pct'])}). ABC: A {a.get('A')}, B {a.get('B')}, C {a.get('C')} SKU.")
    add(f"dc:{d['dc_id']}", "fact", "mart_hub_supply_plan / fct_route / mart_sku_abc_xyz", f"{d['dc_id']} bölgesel DC ({d['city']})", text,
        [d["dc_id"], d["city"], "HUB", "HOT", "WARM", "COLD"])

hub = {r["warehouse_zone"]: r for r in zones if r["dc_id"] == "HUB"}
ahub = {r["abc_class"]: r["n"] for r in abc if r["dc_id"] == "HUB"}
tot = rows("select sum(weekly_qty) q, sum(trucks_per_week) t, sum(transport_cost_week_usd) c from main_marts.mart_hub_supply_plan")[0]
tots = rows("select sum(total_cost_week_usd) c, sum(trips_per_week) tr from main_marts.mart_delivery_plan")[0]
net = rows("select sum(revenue) rev, sum(units) u, count(distinct item_id) sku from main_marts.fct_sales_weekly")[0]
add("hub:HUB", "fact", "mart_hub_supply_plan / mart_sku_abc_xyz", "Merkez hub (Bentonville) ve ağ geneli",
    f"Merkez hub Bentonville, AR'dedir (Walmart genel merkezi; hub konumu varsayımdır). Üç bölgesel DC'yi besler: CA (Porterville), TX (New Braunfels), WI (Beaver Dam).\n"
    f"Ağ geneli haftalık sevkiyat ihtiyacı {tr_int(tot['q'])} adet, hub'dan haftada toplam {int(tot['t'])} tır, haftalık hub→DC taşıma maliyeti {usd(tot['c'])}. DC→mağaza toplam {int(tots['tr'])} sefer/hafta, maliyet {usd(tots['c'])}/hafta.\n"
    f"Hub seviyesinde depo yerleşimi (tüm ağ talebi): HOT {hub['HOT']['skus']} SKU, WARM {hub['WARM']['skus']} SKU, COLD {hub['COLD']['skus']} SKU; A sınıfı {ahub.get('A')} SKU cironun %80'ini üretir.\n"
    f"Veri kapsamı: 24.05.2014–22.05.2016, {tr_int(net['sku'])} SKU, 10 mağaza; 2 yıllık ciro {usd(net['rev'])}, satış {tr_int(net['u'])} adet.",
    ["HUB", "BENTONVILLE", "HOT", "WARM", "COLD"])

for zn, desc in (("HOT", "rampaya yakın, hızlı toplama bölgesi; A sınıfı ve düzenli/orta düzensiz talep (AX, AY)"),
                 ("WARM", "orta bölge; AZ, BX, BY sınıfları"),
                 ("COLD", "uzak raf, düşük toplama sıklığı; BZ ve tüm C sınıfı")):
    per = ", ".join(f"{r['dc_id']}: {r['skus']} SKU" for r in zones if r["warehouse_zone"] == zn)
    add(f"zone:{zn}", "fact", "mart_sku_abc_xyz", f"{zn} depo bölgesi", f"{zn} depo bölgesi: {desc}. Depo seviyesine göre SKU sayısı — {per}. Sıfır satış günü oranı ortalaması: " + ", ".join(f"{r['dc_id']} %{int(r['zero_pct'])}" for r in zones if r["warehouse_zone"] == zn) + ".", [zn, "ABC", "XYZ"])

params = rows("select param, value, unit, source_note from main_staging.cost_params")
add("params:cost", "fact", "dbt/seeds/cost_params.csv", "Maliyet ve operasyon varsayımları",
    "Lojistik varsayımları: tır kapasitesi 20.000 adet/sefer; yıllık stok taşıma (elde tutma) maliyeti oranı %25; tır yakıt tüketimi 6,5 mil/galon; "
    "mil başına toplam maliyet 1,59 USD (ATRI 2016), yakıt bileşeni 0,336 USD/mil; DC elleçleme 1 gün; hizmet seviyesi %95 (z = 1,65), tedarik süresi 1 hafta; "
    "teslimat sıklığı seçenekleri haftada 1, 2, 3, 5, 7. Ham parametreler: " + "; ".join(f"{p['param']}={p['value']} {p['unit']}" for p in params) + ".",
    ["ATRI", "SNAP"])

cal = rows("select dc_id, cat_id, day_type, round(lift_vs_baseline*100) lift from main_marts.mart_calendar_effects where weather_type='Kuru' and day_type in ('2. Hafta sonu','3. SNAP hafta içi') order by 1,2,3")
add("effects:calendar", "fact", "mart_calendar_effects", "Takvim etkileri: hafta sonu ve SNAP",
    "Talep artışları (kuru hafta içi gününe göre, SKU başına): " + "; ".join(f"{c['dc_id']} {c['cat_id']} {c['day_type'][3:]}: %{int(c['lift']):+d}" for c in cal) +
    ". Sonuç: hafta sonu talebi FOODS'ta %33–40 daha yüksek; SNAP hafta içi günleri WI'da +%33, TX'te +%17, CA'da +%10 — sevkiyatlar hafta sonu ve SNAP günleri öncesine planlanmalıdır.", ["SNAP"])

# model metrics
ms = json.loads((ROOT / "model" / "artifacts" / "metrics_summary.json").read_text(encoding="utf-8"))
ch = ms["champion_model"]; comp = ms["model_comparison"]; biz = ms["business_impact"]
add("model:champion", "fact", "model/artifacts/metrics_summary.json", "Talep tahmin modeli — sonuçlar",
    f"Şampiyon model: {ch['model_label']}. 8 haftalık hold-out testte RMSE {tr_num(ch['rmse'],3)}, MAE {tr_num(ch['mae'],3)}, WAPE %{tr_num(ch['wape_pct'],2)}, R² {tr_num(ch['r2'],3)}, hacim sapması %{tr_num(ch['bias_pct'],2)}. "
    f"Bölüm 1 baseline'a (13 haftalık ortalama, WAPE %38,56) göre RMSE %{tr_num(ch['rmse_improvement_vs_baseline_pct'],2)} daha iyi, WAPE {tr_num(ch['wape_improvement_pp'],2)} puan düşük. "
    f"Mağaza × kategori × hafta düzeyinde WAPE %3,6 (baseline %6,6). Karşılaştırılan 5 yöntem: " + "; ".join(f"{m['model_label']} (WAPE %{m['wape_pct']})" for m in comp) + ". "
    f"İş etkisi (test penceresi): fill rate %{biz['part1_policy']['fill_rate_pct']} → %{biz['part2_policy']['fill_rate_pct']}, haftalık fazla stok {tr_int(biz['weekly_overstock_reduction_units'])} adet (%{biz['weekly_overstock_reduction_pct']}) azaldı. "
    "En önemli özellikler: son 4 hafta ortalaması (%55), 1 hafta önceki satış (%21), son 4 hafta maksimumu (%16). Tahmin aralığı P10–P90 test kapsaması %80,3.",
    ["LIGHTGBM", "WAPE", "RMSE"])

# ---------------------------------------------------------------- L2: FAQ (doğrudan cevaplar)
s_by = {s["store_id"]: s for s in stores}
d_by = {d["dc_id"]: d for d in dcs}
most = sorted(top, key=lambda t: -t["recommended_weekly_qty"])[:5]
faq = [
 ("Bu proje nedir, ne hakkında, hangi ders için yapıldı? Sistem ne yapar? (what is this project / что это за проект)",
  "DC Planning, hub → 3 bölgesel dağıtım merkezi → 10 mağaza ağında dört haftalık kararı veriye dayalı üreten bir karar destek sistemidir: "
  "(1) gelecek haftanın talebi (LightGBM), (2) depodaki ürün yerleşimi (ABC × XYZ → HOT/WARM/COLD), (3) her mağazaya sevkiyat miktarı (tahmin + emniyet stoku), "
  "(4) teslimat sıklığı ve hub→DC tır planı (maliyet optimizasyonu). Veri: Kaggle M5 (Walmart, 2014–2016) + hava, yol, dizel verileri; teknoloji: dbt + DuckDB, LightGBM, Superset, Streamlit, n8n RAG. YBS305 Grup 6 dönem projesi."),
 ("Veriler nereden geliyor? Bu veriler ne? (data source / откуда данные / что это за данные)",
  "Ana veri Kaggle M5 Forecasting yarışmasının Walmart satış verisidir: 3.049 ürün × 10 mağaza (CA, TX, WI) için 2011–2016 günlük satış adetleri, haftalık fiyatlar ve takvim (etkinlik, SNAP günleri). "
  "Proje son 2 yılı (24.05.2014–22.05.2016, 22,3 milyon satır) kullanır. Dış kaynaklar: Open-Meteo (hava), OSRM/OpenStreetMap (karayolu mesafe ve süre), EIA/FRED (dizel fiyatı), ATRI (tır maliyeti), Walmart DC listesi (DC konumları). Mağaza şehirleri ve hub konumu varsayımdır."),
 ("En çok ihtiyaç duyulan / en çok sevk edilen ürün hangisi?",
  "Ağ genelinde haftalık sevkiyat önerisi en yüksek SKU'lar: " + "; ".join(f"{t['item_id']} → {t['store_id']} ({tr_int(t['recommended_weekly_qty'])} adet/hafta)" for t in most) +
  ". Kategori olarak FOODS (özellikle FOODS_3 departmanı, adetlerin ~%46'sı) en çok ihtiyaç duyulan gruptur; hub seviyesinde toplama sırası 1 numaralı ürün FOODS_3_090'dır."),
 ("Hangi mağaza en çok sevkiyat alıyor? En büyük mağaza hangisi?",
  "Haftalık sevkiyat ihtiyacı en yüksek mağaza " + max(stores, key=lambda s: s["weekly_qty"])["store_id"] + f" ({tr_int(max(stores, key=lambda s: s['weekly_qty'])['weekly_qty'])} adet/hafta); en düşük " +
  min(stores, key=lambda s: s["weekly_qty"])["store_id"] + f" ({tr_int(min(stores, key=lambda s: s['weekly_qty'])['weekly_qty'])} adet). 2 yıllık ciroda lider CA_3 (San Diego)."),
 ("Depo müdürü bu sistemi nasıl kullanır? Haftalık iş akışı nedir?",
  "Haftalık akış: (1) Uygulamada 'Tahmin & Sevkiyat Planlama' sekmesinden mağaza seçilir, 'Mağaza Haftalık Sevkiyat Emri' modu tüm ürünler için tahmin + emniyet stoku + önerilen adedi üretir ve Excel/CSV olarak indirilir; "
  "(2) 'Depo Yerleşimi' ekranında HOT bölgedeki ürünler rampaya yakın raflara, COLD ürünler uzak raflara yerleştirilir, toplama sırası listesi kullanılır; "
  "(3) 'Lojistik Ağı' ekranında hub'dan gelecek tır sayısı ve mağazalara teslimat günleri (haftada 2/3/5) planlanır; (4) hafta sonunda gerçekleşen satış planla karşılaştırılır. Sistem sipariş vermez, öneri üretir; onay insandadır."),
 ("ABC ve XYZ sınıfları nasıl hesaplanıyor? HOT/WARM/COLD ne demek?",
  "ABC: SKU'lar son 52 haftadaki ciroya göre sıralanır; kümülatif cironun ilk %80'i A, %80–95 arası B, kalan C. XYZ: haftalık talebin değişkenlik katsayısı σ/μ; X < 0,5 düzenli, Y < 1,0 orta, Z ≥ 1,0 düzensiz. "
  "Depo bölgesi: AX ve AY → HOT (rampaya yakın, hızlı toplama); AZ, BX, BY → WARM; BZ ve tüm C → COLD (uzak raf). Sınıflar her depo seviyesi (hub, CA, TX, WI) için ayrı hesaplanır; hub'da HOT 1.286, TX'te 1.074 SKU — yerleşim DC'ye göre farklıdır."),
 ("Önerilen sevkiyat miktarı nasıl hesaplanıyor? Emniyet stoku nedir?",
  "Önerilen sevkiyat = ⌈tahmin + z × σ⌉. Tahmin: LightGBM modelinin gelecek hafta adedi (Bölüm 1'de 13 haftalık ortalama). σ: son 13 haftanın standart sapması (ML için 0,78 kalibrasyon katsayısıyla). z: hizmet seviyesi — %95 için 1,65, %99 için 2,33. Emniyet stoku = z × σ, talep belirsizliğine karşı tampondur."),
 ("Teslimat sıklığı nasıl belirleniyor?",
  "Her mağaza için haftada 1, 2, 3, 5 ve 7 teslimat seçenekleri denenir. Taşıma maliyeti = sefer sayısı × gidiş-dönüş maliyeti (mil × [ATRI maliyet + bölgesel dizel / 6,5 mpg]); stok taşıma maliyeti = haftalık değer / (2 × sıklık) × %25 / 52. Toplamı en düşük seçenek seçilir. Sonuç: çoğu mağazada haftada 3; CA_3 ve CA_4 için 2 (uzak, taşıma pahalı); WI_2 (Madison) için 5 (yakın ve yüksek hacim)."),
 ("Model ne kadar doğru? Baseline'a göre iyileşme ne?",
  f"Şampiyon {ch['model_label']}: hold-out WAPE %{tr_num(ch['wape_pct'],2)} (SKU × mağaza × hafta düzeyinde), Bölüm 1 baseline %38,56 — {tr_num(ch['wape_improvement_pp'],2)} puan iyileşme; RMSE %{tr_num(ch['rmse_improvement_vs_baseline_pct'],1)} daha düşük. "
  "Planlamanın yapıldığı mağaza × kategori düzeyinde WAPE %3,6 (baseline %6,6). 3 katlı zamansal çapraz doğrulamada WAPE %35,9 ± 1,2 — kararlı."),
 ("Neden Power BI yerine Superset? Neden Walmart verisi?",
  "Superset: herkese açık link gerekiyordu (Power BI Service lisans ister), dbt'nin ürettiği DuckDB dosyasını doğrudan okur, dashboard kodla yeniden kurulabilir, ekip Linux sunucuda çalışıyor. "
  "M5/Walmart: SKU düzeyinde günlük satış, fiyat, takvim ve SNAP bilgisi içeren, 3 eyalet–10 mağaza yapısıyla hub→DC→mağaza ağını doğal olarak modellemeye uygun, ücretsiz ve akademik olarak tanınmış bir veri setidir."),
 ("Hub nerede? DC'ler nerede? Gerçek mi?",
  "Merkez hub: Bentonville, Arkansas (Walmart genel merkezi; hub ataması varsayım). Bölgesel DC'ler gerçek Walmart bölgesel dağıtım merkezleridir: Porterville CA (DC 6021), New Braunfels TX (DC 6016), Beaver Dam WI (DC 7039). "
  f"Hub→DC mesafeleri: CA {tr_num(d_by['CA']['distance_km'])} km / {d_by['CA']['lt']} gün, TX {tr_num(d_by['TX']['distance_km'])} km / {d_by['TX']['lt']} gün, WI {tr_num(d_by['WI']['distance_km'])} km / {d_by['WI']['lt']} gün."),
 ("Ekip kimlerden oluşuyor? Grup 6 üyeleri kimler? Kim ne yaptı?",
  "Grup 6: Nurasyl Utepbergen (dokümantasyon, GitHub, repo sahibi), Ibrokhimkhuja Askarkhonov (dbt/ETL, testler, dbt docs), Mukhammadamin Yuldashev (dashboard, Superset, sunucu/yayın, uygulama), "
  "Tamimou Yari Dramane (test/kalite), Alperen Kalafat (veri kaynakları ve varsayımlar), Türkay Özer (analiz ve sunum). Ders: YBS305 İş Zekâsı ve Veri Madenciliği, Öğretim Elemanı Ece Dalpolat, 2026–2027 Güz."),
 ("Sistemin ve modelin sınırlılıkları, riskleri ve etik değerlendirmesi neler?",
  "Mağaza şehirleri ve hub konumu varsayımdır; veri 2014–2016 dönemine aittir (rejim değişikliklerinde yeniden eğitim gerekir); stoksuz kalma nedeniyle sıfır satış gerçek talebi gizleyebilir; "
  "COLD/kesikli talepte hata yüksektir (WAPE %60); tır kapasitesi, yakıt ve stok taşıma oranı sektör varsayımıdır; yeni ürünlerde (cold-start) kategori ortalaması kullanılmalıdır. Model otomatik sipariş vermez."),
 ("Bölüm 2'de hangi algoritmalar karşılaştırıldı? Şampiyon (en iyi) model hangisi? Kaç model denendi?",
  "Beş yöntem aynı 8 haftalık hold-out test setinde karşılaştırıldı: " + "; ".join(f"{m['model_label']} (RMSE {tr_num(m['rmse'],3)}, WAPE %{m['wape_pct']})" for m in comp) +
  f". Şampiyon: {ch['model_label']} — doğrulama RMSE'sine göre seçildi; Tweedie kaybı sıfır satışın yoğun olduğu kesikli perakende talebini doğal modeller. Random Forest bellek kısıtı nedeniyle 250.000 satırlık örneklemle eğitildi."),
 ("Talep tahmin modelinin en önemli özellikleri (değişkenleri) hangileri? Model neye bakıyor?",
  "LightGBM kazanç payına göre: son 4 hafta ortalaması %55, 1 hafta önceki satış %21, son 4 hafta maksimumu %16, son 13 hafta ortalaması %3; ardından son 4 haftada sıfır satış günü, 13 haftalık oynaklık, satış fiyatı ve fiyat değişimi, departman. "
  "Toplam 35 özellik: 6 gecikme, 9 kayan pencere istatistiği, 3 fiyat, 10 takvim/SNAP/mevsimsellik, 3 hava durumu (Open-Meteo), 4 kategorik (DC, mağaza, kategori, departman). Yani model esas olarak yakın geçmiş talep seviyesine, sonra fiyat ve takvime bakar."),
 ("SNAP günlerinin talebe etkisi nedir? Hafta sonu etkisi nedir? Eyaletlere göre fark var mı?",
  "SNAP (gıda yardımı ödeme) hafta içi günlerinde FOODS talebi kuru hafta içi gününe göre WI'da +%33, TX'te +%17, CA'da +%10 artar — etki eyalete göre çok farklıdır. Hafta sonu FOODS talebi +%33–40 daha yüksektir; HOUSEHOLD ve HOBBIES'te de artış vardır. "
  "Etkinlik günlerinin (spor, kültürel, ulusal, dinî) ortalama etkisi küçüktür ve türe göre değişir. Sonuç: mağaza sevkiyatları hafta sonu ve SNAP günleri öncesine planlanmalıdır; model SNAP gün sayısını özellik olarak kullanır."),
 ("Projenin varsayımları nelerdir? Tır kapasitesi, yakıt, stok taşıma oranı, hizmet seviyesi ne kabul edildi?",
  "Tır kapasitesi 20.000 adet/sefer; tır yakıt tüketimi 6,5 mil/galon; mil başına toplam maliyet 1,59 USD (ATRI 2016), yakıt bileşeni 0,336 USD/mil; bölgesel dizel fiyatı EIA/FRED haftalık serisinden; yıllık stok taşıma oranı %25; DC elleçleme 1 gün; hizmet seviyesi %95 (z = 1,65), tedarik süresi 1 hafta; teslimat seçenekleri haftada 1/2/3/5/7. "
  "Konum varsayımları: M5 mağazaları anonim olduğundan her mağazaya eyaletin büyük bir şehri atandı; merkez hub Bentonville AR; bölgesel DC'ler gerçek Walmart RDC adresleridir (Porterville, New Braunfels, Beaver Dam)."),
 ("RAG asistanı nasıl çalışıyor? Hangi yapay zekâ kullanılıyor?",
  "Soru n8n iş akışına gelir; bge-m3 ile vektöre çevrilip Qdrant'ta proje bilgi tabanında (kavramlar, SSS, mağaza/DC gerçekleri, model metrikleri) aranır; en yakın parçalar bağlam olarak yerel qwen2.5 modeline verilir ve yalnızca bağlamdan yanıt üretilir. "
  "Tüm bileşenler (n8n, Ollama, Qdrant) proje sunucusunda çalışır; dış API'ye veri gönderilmez. Kapsam dışı sorular reddedilir."),
]
for i, (q, a) in enumerate(faq, 1):
    ents = set(re.findall(r"\b(CA_\d|TX_\d|WI_\d|HOT|WARM|COLD|HUB|WAPE|SNAP|ABC|XYZ)\b", (q + a).upper()))
    add(f"faq#{i}", "faq", "SSS", q, f"Soru: {q}\nCevap: {a}", ents)

OUT.write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in chunks) + "\n", encoding="utf-8")
layers = {}
for c in chunks:
    layers[c["layer"]] = layers.get(c["layer"], 0) + 1
print("wrote", OUT, len(chunks), "chunks", layers)
