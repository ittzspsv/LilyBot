import pandas as pd
import sqlite3

db = sqlite3.connect("storage/configs/ValueData.db")

df = pd.read_csv("bloxfruitsvalues-com-2026-11-11.csv")


def parse_value(value):
    if pd.isna(value):
        return None

    value = str(value).strip().upper()

    if not value:
        return None

    multipliers = {
        "K": 1_000,
        "M": 1_000_000,
        "B": 1_000_000_000,
    }

    suffix = value[-1]

    if suffix in multipliers:
        return int(float(value[:-1]) * multipliers[suffix])

    return int(float(value))


try:
    for d in df.to_dict(orient="records"):
        fruit_name = d["data"]
        physical_value = d["data2"]
        demand = d["data7"]
        demand_type = d["data3"]

        if pd.isna(fruit_name) or not str(fruit_name).strip():
            print("Skipped row: missing fruit name")
            continue

        if pd.isna(physical_value):
            print(f"Skipped {fruit_name}: missing physical value")
            continue

        physical_value = parse_value(physical_value)

        db.execute(
            """
            UPDATE BF_ItemValues
            SET physical_value = ?,
                physical_demand = ?,
                demand_type = ?
            WHERE name = ?
            """,
            (physical_value, demand, demand_type, fruit_name)
        )

        if db.execute("SELECT changes()").fetchone()[0]:
            print(f"Updated {fruit_name}")
        else:
            print(f"No matching database row: {fruit_name}")

    db.commit()
    print("Database updates committed successfully.")

except (ValueError, TypeError) as e:
    db.rollback()
    print(f"Update failed. All changes rolled back: {e}")

finally:
    db.close()
