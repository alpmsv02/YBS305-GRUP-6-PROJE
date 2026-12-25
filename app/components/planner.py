"""Toplu "Haftalık Sevkiyat Emri": seçilen mağaza/kategori için tüm SKU'lara vektörel tahmin,
emniyet stoku, önerilen sevkiyat, Bölüm 1 karşılaştırması ve CSV/Excel dışa aktarma."""
from __future__ import annotations

import io
import math
from typing import Dict

import numpy as np
import pandas as pd

from model.features import FEATURE_COLS

# Son veri haftası 2016-05-14 (tam hafta) → hedef hafta 2016-05-21: Mayıs, yılın 21. haftası
DEFAULT_MONTH, DEFAULT_WOY = 5, 21


def build_batch_matrix(state: pd.DataFrame, scenario: Dict) -> pd.DataFrame:
    """sku_latest_state satırlarını (lag'ler 1 hafta kaydırılarak) model özellik matrisine çevirir — build_inference_row'un vektörel eşdeğeri."""
    s = state
    price = s["sell_price"].astype(float) * (1.0 + scenario.get("price_chg_pct", 0.0) / 100.0)
    base_p = s["sell_price"].astype(float).clip(lower=0.01)
    rm4, rm13, rs13 = s["roll_mean_4w"].astype(float), s["roll_mean_13w"].astype(float), s["roll_std_13w"].astype(float)
    month, woy = scenario.get("month_num", DEFAULT_MONTH), scenario.get("week_of_year", DEFAULT_WOY)
    ev_days, ev_type = int(scenario.get("event_days", 0)), scenario.get("event_type", "Yok")
    X = pd.DataFrame({
        "dc_id": s["dc_id"].astype(str), "store_id": s["store_id"].astype(str), "cat_id": s["cat_id"].astype(str), "dept_id": s["dept_id"].astype(str),
        "lag_1w": s["next_lag_1w"].astype(float), "lag_2w": s["lag_1w"].astype(float), "lag_3w": s["lag_2w"].astype(float), "lag_4w": s["lag_3w"].astype(float),
        "lag_8w": s["lag_8w"].astype(float), "lag_13w": s["lag_13w"].astype(float),
        "roll_mean_4w": rm4, "roll_std_4w": s["roll_std_4w"].astype(float), "roll_max_4w": s["roll_max_4w"].astype(float),
        "roll_mean_13w": rm13, "roll_std_13w": rs13, "roll_zero_days_4w": s["roll_zero_days_4w"].astype(float), "roll_zero_weeks_13w": s["roll_zero_weeks_13w"].astype(float),
        "trend_4w_vs_13w": (rm4 + 0.1) / (rm13 + 0.1), "cv_13w": rs13 / (rm13 + 0.1),
        "sell_price": price, "price_change_pct": (price - base_p) / base_p, "price_rel_13w": price / base_p,
        "snap_days": float(scenario["snap_days"]) if scenario.get("snap_days") is not None else s["snap_days"].astype(float),
        "event_days": float(ev_days),
        "has_sporting": 1.0 if ev_type == "Sporting" and ev_days > 0 else 0.0, "has_cultural": 1.0 if ev_type == "Cultural" and ev_days > 0 else 0.0,
        "has_national": 1.0 if ev_type == "National" and ev_days > 0 else 0.0, "has_religious": 1.0 if ev_type == "Religious" and ev_days > 0 else 0.0,
        "month_sin": math.sin(2 * math.pi * month / 12), "month_cos": math.cos(2 * math.pi * month / 12),
        "week_sin": math.sin(2 * math.pi * woy / 52), "week_cos": math.cos(2 * math.pi * woy / 52),
        "avg_temp_c": float(scenario["avg_temp_c"]) if scenario.get("avg_temp_c") is not None else s["avg_temp_c"].astype(float),
        "total_precip_mm": float(scenario["total_precip_mm"]) if scenario.get("total_precip_mm") is not None else s["total_precip_mm"].astype(float),
        "rainy_days": float(scenario["rainy_days"]) if scenario.get("rainy_days") is not None else s["rainy_days"].astype(float),
    }, index=s.index)
    return X[FEATURE_COLS]


def order_sheet(state: pd.DataFrame, preds: np.ndarray, z: float, resid_scale: float = 0.78) -> pd.DataFrame:
    """SKU bazında sevkiyat emri satırları."""
    s = state.reset_index(drop=True).copy()
    ml = np.clip(np.asarray(preds, dtype=float), 0, None)
    base = s["roll_mean_13w"].astype(float).values
    sd = s["roll_std_13w"].astype(float).clip(lower=0).values
    ss_ml = np.ceil(z * sd * resid_scale)
    ss_b = np.ceil(z * sd)
    out = pd.DataFrame({
        "store_id": s["store_id"], "item_id": s["item_id"], "dept_id": s["dept_id"], "cat_id": s["cat_id"],
        "warehouse_zone": s["warehouse_zone"], "abc_xyz": s["abc_class"].astype(str) + s["xyz_class"].astype(str),
        "last_week_units": s["next_lag_1w"].astype(float).round(0).astype(int),
        "ml_forecast": ml.round(1),
        "baseline_13w": base.round(1),
        "delta_pct": np.where(base > 0.1, (ml - base) / np.maximum(base, 0.1) * 100, 0.0).round(1),
        "safety_stock": ss_ml.astype(int),
        "recommended_qty": np.ceil(ml + ss_ml).astype(int),
        "baseline_qty": np.ceil(base + ss_b).astype(int),
        "unit_price": s["sell_price"].astype(float).round(2),
    })
    out["recommended_value_usd"] = (out["recommended_qty"] * out["unit_price"]).round(2)
    out["qty_change_vs_baseline"] = out["recommended_qty"] - out["baseline_qty"]
    return out.sort_values("recommended_qty", ascending=False).reset_index(drop=True)


TR_COLUMNS = {
    "store_id": "Mağaza", "item_id": "SKU", "dept_id": "Departman", "cat_id": "Kategori", "warehouse_zone": "Depo bölgesi", "abc_xyz": "ABC-XYZ",
    "last_week_units": "Geçen hafta satış", "ml_forecast": "ML tahmin (adet)", "baseline_13w": "Bölüm 1 ort. (13 hf)", "delta_pct": "Fark (%)",
    "safety_stock": "Emniyet stoku", "recommended_qty": "Önerilen sevkiyat", "baseline_qty": "Bölüm 1 sevkiyat", "unit_price": "Birim fiyat (USD)",
    "recommended_value_usd": "Sevkiyat değeri (USD)", "qty_change_vs_baseline": "Adet farkı (ML − Bölüm 1)",
}


def to_excel_bytes(df: pd.DataFrame, summary: Dict) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        df.rename(columns=TR_COLUMNS).to_excel(xw, index=False, sheet_name="Sevkiyat Emri")
        pd.DataFrame([summary]).T.rename(columns={0: "Değer"}).to_excel(xw, sheet_name="Özet")
        ws = xw.sheets["Sevkiyat Emri"]
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(12, min(28, max(len(str(c.value or "")) for c in col) + 2))
    return buf.getvalue()
