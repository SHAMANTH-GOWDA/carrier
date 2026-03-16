import os
import pandas as pd
import numpy as np

INPUT = os.path.join("SLA Dataset", "b2b_sla_logistics_dataset_200k.csv")
OUTPUT = os.path.join("SLA Dataset", "week1_cleaned_data.csv")
CHUNKSIZE = 50000

# Read in chunks to avoid memory surprises
chunks = []
for chunk in pd.read_csv(INPUT, chunksize=CHUNKSIZE):
    chunks.append(chunk)
df = pd.concat(chunks, ignore_index=True)1

# Core cleaning steps
# 1) Drop exact duplicate rows (by shipment_id if present; fallback to full-row duplicates)
if "shipment_id" in df.columns:
    before = len(df)
    df = df.drop_duplicates(subset=["shipment_id"], keep="first")
    print(f"Dropped {before - len(df)} duplicate shipment_id rows.")
else:
    before = len(df)
    df = df.drop_duplicates(keep="first")
    print(f"Dropped {before - len(df)} full-row duplicates.")

# 2) Repair or compute delivery_delay_days when actual/planned are present
if {"planned_delivery_days", "actual_delivery_days"}.issubset(df.columns):
    # compute where delivery_delay_days missing or inconsistent with actual/planned
    computed_delay = df["actual_delivery_days"] - df["planned_delivery_days"]
    # Where delivery_delay_days is NaN, fill from computed
    if "delivery_delay_days" in df.columns:
        missing_before = df["delivery_delay_days"].isna().sum()
        df.loc[df["delivery_delay_days"].isna(), "delivery_delay_days"] = computed_delay
        print(f"Filled {missing_before - df['delivery_delay_days'].isna().sum()} delivery_delay_days from actual/planned.")
    else:
        df["delivery_delay_days"] = computed_delay
        print("Created delivery_delay_days from actual_delivery_days - planned_delivery_days.")
else:
    print("planned/actual delivery days not both available; skipping computed delivery_delay_days step.")

# 3) Impute shipping_cost_usd using shipping_mode median then global median
if "shipping_cost_usd" in df.columns:
    # ensure numeric
    df["shipping_cost_usd"] = pd.to_numeric(df["shipping_cost_usd"], errors="coerce")
    group_med = df.groupby("shipping_mode")["shipping_cost_usd"].transform("median")
    global_med = df["shipping_cost_usd"].median()
    missing_before = df["shipping_cost_usd"].isna().sum()
    df["shipping_cost_usd"] = df["shipping_cost_usd"].fillna(group_med)
    df["shipping_cost_usd"] = df["shipping_cost_usd"].fillna(global_med)
    print(f"Imputed {missing_before - df['shipping_cost_usd'].isna().sum()} missing shipping_cost_usd values (group median -> global median).")
else:
    print("shipping_cost_usd column missing; skipping imputation.")

# 4) Winsorize/cap shipping_cost_usd at 99th percentile to reduce extreme leverage
if "shipping_cost_usd" in df.columns:
    p99 = df["shipping_cost_usd"].quantile(0.99)
    n_above = (df["shipping_cost_usd"] > p99).sum()
    df.loc[df["shipping_cost_usd"] > p99, "shipping_cost_usd"] = p99
    print(f"Capped {n_above} values in shipping_cost_usd at the 99th percentile ({p99:.2f}).")

# 5) Verify and fix sla_breach_flag consistency with delivery_delay_days > 0
if "sla_breach_flag" in df.columns and "delivery_delay_days" in df.columns:
    # normalize to integer 0/1
    df["sla_breach_flag"] = pd.to_numeric(df["sla_breach_flag"], errors="coerce").fillna(0).astype(int)
    computed_flag = (df["delivery_delay_days"] > 0).astype(int)
    inconsistencies = (df["sla_breach_flag"] != computed_flag).sum()
    if inconsistencies:
        print(f"Found {inconsistencies} inconsistent sla_breach_flag entries vs delivery_delay_days.")
        # business choice: overwrite with computed label (make decision explicit)
        df["sla_breach_flag"] = computed_flag
        print("Overwrote sla_breach_flag with computed (delivery_delay_days > 0).")
    else:
        print("sla_breach_flag is consistent with delivery_delay_days.")

# 6) Create missing-value indicator columns where relevant
if df["delivery_delay_days"].isna().any():
    df["delivery_delay_missing_flag"] = df["delivery_delay_days"].isna().astype(int)
    # impute remaining delivery_delay_days with 0 (safe default for modeling; adjust if required)
    df["delivery_delay_days"] = df["delivery_delay_days"].fillna(0)
    print("Marked and imputed remaining missing delivery_delay_days with 0; added delivery_delay_missing_flag.")

# Quick QC summary
print("\nQC summary:")
print(f"Total rows after dedup: {len(df)}")
if "sla_breach_flag" in df.columns:
    print(df["sla_breach_flag"].value_counts(dropna=False).rename_axis("sla_breach_flag").reset_index(name="count"))
if "shipping_cost_usd" in df.columns:
    print(df["shipping_cost_usd"].describe())

# Write cleaned CSV
df.to_csv(OUTPUT, index=False)
print(f"\nCleaned dataset written to: {OUTPUT}")