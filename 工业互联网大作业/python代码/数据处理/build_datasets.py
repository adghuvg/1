from __future__ import annotations

import csv
import json
from pathlib import Path

import config
from device_data_analysis import run_analysis
from device_simulator import generate_rows
from transform import device_to_regression_row


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
STALE_FILES = [
    "folds5x2_pp.csv",
    "folds5x2_pp_all.csv",
]


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name in STALE_FILES:
        stale_path = OUTPUT_DIR / name
        if stale_path.exists():
            stale_path.unlink()

    device_rows = generate_rows(config.SIM_DEVICE_COUNT, config.SIM_STEP_SECONDS)
    regression_rows = [device_to_regression_row(row) for row in device_rows]
    write_csv(
        OUTPUT_DIR / "smart_factory_device_raw.csv",
        [
            "device_name",
            "voltage",
            "current",
            "power_factor",
            "power",
            "energy",
            "temperature",
            "status",
            "alarm",
            "production",
            "carbon",
            "timestamp",
            "time",
        ],
        device_rows,
    )
    write_csv(
        OUTPUT_DIR / "smart_factory_regression.csv",
        ["AT", "V", "AP", "RH", "PE"],
        regression_rows,
    )
    (OUTPUT_DIR / "summary.json").write_text(
        json.dumps(
            {
                "device_row_count": len(device_rows),
                "regression_row_count": len(regression_rows),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    analysis_report = run_analysis(OUTPUT_DIR / "smart_factory_device_raw.csv")
    print(f"Generated datasets in: {OUTPUT_DIR}")
    print({"device": len(device_rows), "regression": len(regression_rows)})
    print(f"Analysis report: {analysis_report['charts']['roc_curve']}")


if __name__ == "__main__":
    main()
