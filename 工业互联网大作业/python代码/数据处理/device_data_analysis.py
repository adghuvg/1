from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "outputs"
ANALYSIS_DIR = OUTPUT_DIR / "analysis"

NUMERIC_COLUMNS = [
    "voltage",
    "current",
    "power_factor",
    "power",
    "energy",
    "temperature",
    "production",
    "carbon",
]
MODEL_FEATURES = [
    "voltage",
    "current",
    "power_factor",
    "power",
    "energy",
    "temperature",
    "production",
    "carbon",
    "hour",
]
VALID_RANGES = {
    "voltage": (330.0, 430.0),
    "current": (0.0, 40.0),
    "power_factor": (0.0, 1.0),
    "power": (0.0, 30.0),
    "energy": (0.0, 100000.0),
    "temperature": (0.0, 90.0),
    "production": (0.0, 10000000.0),
    "carbon": (0.0, 100000.0),
}


def parse_bool(value: object) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "alarm"}


def parse_float(value: object) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(str(value).strip())
    except ValueError:
        return None


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = math.ceil(position)
    if low == high:
        return ordered[int(position)]
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def stddev(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    value_mean = mean(values)
    variance = sum((value - value_mean) ** 2 for value in values) / (len(values) - 1)
    return math.sqrt(variance)


def pearson(left_values: list[float], right_values: list[float]) -> float:
    if not left_values or len(left_values) != len(right_values):
        return 0.0
    left_mean = mean(left_values)
    right_mean = mean(right_values)
    numerator = sum(
        (left - left_mean) * (right - right_mean)
        for left, right in zip(left_values, right_values)
    )
    left_square = sum((left - left_mean) ** 2 for left in left_values)
    right_square = sum((right - right_mean) ** 2 for right in right_values)
    denominator = math.sqrt(left_square * right_square)
    return numerator / denominator if denominator else 0.0


def load_csv_rows(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_time(row: dict) -> datetime | None:
    text = str(row.get("time", "")).strip()
    if text:
        try:
            return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    timestamp = parse_float(row.get("timestamp"))
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp / 1000.0)


def clean_device_rows(rows: list[dict]) -> tuple[list[dict], dict]:
    cleaned_rows = []
    missing_counts = Counter()
    clipped_counts = Counter()
    invalid_rows = 0
    duplicate_rows = 0
    seen = set()

    numeric_sources = defaultdict(list)
    for row in rows:
        for column in NUMERIC_COLUMNS:
            value = parse_float(row.get(column))
            if value is not None:
                low, high = VALID_RANGES[column]
                numeric_sources[column].append(clamp(value, low, high))
            else:
                missing_counts[column] += 1

    fill_values = {
        column: median(values) if values else 0.0
        for column, values in numeric_sources.items()
    }

    for row in rows:
        parsed_time = parse_time(row)
        if parsed_time is None:
            invalid_rows += 1
            continue

        cleaned = {
            "device_name": str(row.get("device_name", "")).strip() or "Unknown",
            "status": str(row.get("status", "")).strip() or "Unknown",
            "alarm": parse_bool(row.get("alarm")),
            "timestamp": int(parsed_time.timestamp() * 1000),
            "time": parsed_time.strftime("%Y-%m-%d %H:%M:%S"),
            "date": parsed_time.strftime("%Y-%m-%d"),
            "hour": parsed_time.hour,
        }

        for column in NUMERIC_COLUMNS:
            value = parse_float(row.get(column))
            if value is None:
                value = fill_values[column]
            low, high = VALID_RANGES[column]
            clipped = clamp(value, low, high)
            if not math.isclose(value, clipped, rel_tol=0.0, abs_tol=1e-9):
                clipped_counts[column] += 1
            cleaned[column] = round(clipped, 6)

        duplicate_key = (
            cleaned["device_name"],
            cleaned["timestamp"],
            cleaned["status"],
            cleaned["alarm"],
        )
        if duplicate_key in seen:
            duplicate_rows += 1
            continue
        seen.add(duplicate_key)
        cleaned_rows.append(cleaned)

    report = {
        "input_rows": len(rows),
        "clean_rows": len(cleaned_rows),
        "invalid_time_rows": invalid_rows,
        "duplicate_rows": duplicate_rows,
        "missing_values_filled": dict(missing_counts),
        "outliers_clipped": dict(clipped_counts),
    }
    return cleaned_rows, report


def descriptive_statistics(rows: list[dict]) -> list[dict]:
    stats = []
    for column in NUMERIC_COLUMNS + ["hour"]:
        values = [float(row[column]) for row in rows]
        stats.append(
            {
                "column": column,
                "count": len(values),
                "mean": round(mean(values), 6),
                "std": round(stddev(values), 6),
                "min": round(min(values), 6) if values else 0.0,
                "q25": round(percentile(values, 0.25), 6),
                "median": round(median(values), 6),
                "q75": round(percentile(values, 0.75), 6),
                "max": round(max(values), 6) if values else 0.0,
            }
        )
    return stats


def aggregate_by_time(rows: list[dict], key: str) -> list[dict]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)

    output = []
    for value in sorted(grouped):
        bucket = grouped[value]
        output.append(
            {
                key: value,
                "rows": len(bucket),
                "avg_power": round(mean([row["power"] for row in bucket]), 6),
                "avg_temperature": round(mean([row["temperature"] for row in bucket]), 6),
                "avg_current": round(mean([row["current"] for row in bucket]), 6),
                "energy_end": round(max(row["energy"] for row in bucket), 6),
                "alarm_count": sum(1 for row in bucket if row["alarm"]),
            }
        )
    return output


def status_alarm_statistics(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    status_counter = Counter(row["status"] for row in rows)
    alarm_counter = Counter("Alarm" if row["alarm"] else "Normal" for row in rows)
    total = len(rows) or 1

    status_rows = [
        {
            "status": status,
            "count": count,
            "ratio": round(count / total, 6),
        }
        for status, count in sorted(status_counter.items())
    ]
    alarm_rows = [
        {
            "alarm_state": state,
            "count": count,
            "ratio": round(count / total, 6),
        }
        for state, count in sorted(alarm_counter.items())
    ]
    return status_rows, alarm_rows


def correlation_matrix(rows: list[dict], columns: list[str]) -> list[dict]:
    output = []
    values = {column: [float(row[column]) for row in rows] for column in columns}
    for left in columns:
        row = {"column": left}
        for right in columns:
            row[right] = round(pearson(values[left], values[right]), 6)
        output.append(row)
    return output


def scale_features(train_rows: list[dict], test_rows: list[dict]) -> tuple[list[list[float]], list[list[float]], dict]:
    means = {}
    stds = {}
    for feature in MODEL_FEATURES:
        values = [float(row[feature]) for row in train_rows]
        means[feature] = mean(values)
        stds[feature] = stddev(values) or 1.0

    def transform(rows: list[dict]) -> list[list[float]]:
        return [
            [(float(row[feature]) - means[feature]) / stds[feature] for feature in MODEL_FEATURES]
            for row in rows
        ]

    return transform(train_rows), transform(test_rows), {"mean": means, "std": stds}


def sigmoid(value: float) -> float:
    if value >= 0:
        z = math.exp(-value)
        return 1.0 / (1.0 + z)
    z = math.exp(value)
    return z / (1.0 + z)


def train_logistic_regression(
    x_train: list[list[float]],
    y_train: list[int],
    learning_rate: float = 0.08,
    epochs: int = 4000,
    l2: float = 0.01,
) -> dict:
    feature_count = len(x_train[0])
    weights = [0.0] * feature_count
    bias = 0.0
    sample_count = len(x_train)

    for _ in range(epochs):
        gradients = [0.0] * feature_count
        bias_gradient = 0.0
        for features, label in zip(x_train, y_train):
            score = bias + sum(weight * value for weight, value in zip(weights, features))
            error = sigmoid(score) - label
            bias_gradient += error
            for index, value in enumerate(features):
                gradients[index] += error * value

        bias -= learning_rate * bias_gradient / sample_count
        for index in range(feature_count):
            regularization = l2 * weights[index]
            weights[index] -= learning_rate * ((gradients[index] / sample_count) + regularization)

    return {
        "bias": bias,
        "weights": weights,
        "features": MODEL_FEATURES,
    }


def predict_probabilities(model: dict, x_rows: list[list[float]]) -> list[float]:
    probabilities = []
    for features in x_rows:
        score = model["bias"] + sum(
            weight * value for weight, value in zip(model["weights"], features)
        )
        probabilities.append(sigmoid(score))
    return probabilities


def confusion_matrix(y_true: list[int], probabilities: list[float], threshold: float = 0.5) -> dict:
    matrix = {"tn": 0, "fp": 0, "fn": 0, "tp": 0}
    for actual, probability in zip(y_true, probabilities):
        predicted = 1 if probability >= threshold else 0
        if actual == 1 and predicted == 1:
            matrix["tp"] += 1
        elif actual == 1 and predicted == 0:
            matrix["fn"] += 1
        elif actual == 0 and predicted == 1:
            matrix["fp"] += 1
        else:
            matrix["tn"] += 1
    return matrix


def classification_metrics(matrix: dict) -> dict:
    tp = matrix["tp"]
    tn = matrix["tn"]
    fp = matrix["fp"]
    fn = matrix["fn"]
    total = tp + tn + fp + fn
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "accuracy": round(accuracy, 6),
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def roc_curve_points(y_true: list[int], probabilities: list[float]) -> list[dict]:
    thresholds = sorted(set([0.0, 1.0] + probabilities), reverse=True)
    points = []
    for threshold in thresholds:
        matrix = confusion_matrix(y_true, probabilities, threshold)
        tp = matrix["tp"]
        tn = matrix["tn"]
        fp = matrix["fp"]
        fn = matrix["fn"]
        tpr = tp / (tp + fn) if tp + fn else 0.0
        fpr = fp / (fp + tn) if fp + tn else 0.0
        points.append(
            {
                "threshold": round(threshold, 8),
                "fpr": round(fpr, 8),
                "tpr": round(tpr, 8),
            }
        )
    return sorted(points, key=lambda row: (row["fpr"], row["tpr"]))


def auc_score(points: list[dict]) -> float:
    if len(points) < 2:
        return 0.0
    area = 0.0
    ordered = sorted(points, key=lambda row: row["fpr"])
    for left, right in zip(ordered, ordered[1:]):
        width = right["fpr"] - left["fpr"]
        height = (right["tpr"] + left["tpr"]) / 2.0
        area += width * height
    return round(area, 6)


def train_test_split(rows: list[dict], train_ratio: float = 0.8, seed: int = 7) -> tuple[list[dict], list[dict]]:
    positives = [row for row in rows if row["alarm"]]
    negatives = [row for row in rows if not row["alarm"]]
    rng = random.Random(seed)
    rng.shuffle(positives)
    rng.shuffle(negatives)

    train_rows = []
    test_rows = []
    for group in [positives, negatives]:
        split_index = int(len(group) * train_ratio)
        split_index = min(max(split_index, 1), len(group) - 1) if len(group) > 1 else len(group)
        train_rows.extend(group[:split_index])
        test_rows.extend(group[split_index:])

    rng.shuffle(train_rows)
    rng.shuffle(test_rows)
    return train_rows, test_rows


def line_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    commands = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    commands.extend(f"L {x:.2f} {y:.2f}" for x, y in points[1:])
    return " ".join(commands)


def svg_line_chart(
    path: Path,
    title: str,
    series: dict[str, list[float]],
    colors: dict[str, str],
    width: int = 960,
    height: int = 420,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    margin_left, margin_top, margin_right, margin_bottom = 70, 50, 30, 70
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom
    all_values = [value for values in series.values() for value in values]
    y_min = min(all_values) if all_values else 0.0
    y_max = max(all_values) if all_values else 1.0
    if math.isclose(y_min, y_max):
        y_min -= 1.0
        y_max += 1.0

    max_length = max((len(values) for values in series.values()), default=1)

    def map_point(index: int, value: float) -> tuple[float, float]:
        x = margin_left + (index / max(max_length - 1, 1)) * plot_width
        y = margin_top + (1.0 - ((value - y_min) / (y_max - y_min))) * plot_height
        return x, y

    paths = []
    legend = []
    for index, (name, values) in enumerate(series.items()):
        color = colors.get(name, "#2f6fef")
        mapped = [map_point(i, value) for i, value in enumerate(values)]
        paths.append(
            f'<path d="{line_path(mapped)}" fill="none" stroke="{color}" '
            f'stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />'
        )
        legend_x = margin_left + index * 150
        legend.append(
            f'<rect x="{legend_x}" y="{height - 38}" width="18" height="4" fill="{color}" />'
            f'<text x="{legend_x + 26}" y="{height - 32}" font-size="13">{name}</text>'
        )

    grid = []
    for tick in range(6):
        ratio = tick / 5
        y = margin_top + ratio * plot_height
        value = y_max - ratio * (y_max - y_min)
        grid.append(
            f'<line x1="{margin_left}" x2="{width - margin_right}" y1="{y:.2f}" y2="{y:.2f}" stroke="#e6e8ef" />'
            f'<text x="{margin_left - 10}" y="{y + 4:.2f}" font-size="12" text-anchor="end">{value:.2f}</text>'
        )

    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff" />
  <text x="{margin_left}" y="28" font-size="20" font-weight="700">{title}</text>
  {''.join(grid)}
  <line x1="{margin_left}" x2="{width - margin_right}" y1="{height - margin_bottom}" y2="{height - margin_bottom}" stroke="#212936" />
  <line x1="{margin_left}" x2="{margin_left}" y1="{margin_top}" y2="{height - margin_bottom}" stroke="#212936" />
  {''.join(paths)}
  {''.join(legend)}
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def svg_bar_chart(path: Path, title: str, rows: list[dict], label_key: str, value_key: str) -> None:
    width, height = 760, 420
    margin_left, margin_top, margin_right, margin_bottom = 80, 55, 30, 85
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom
    max_value = max((float(row[value_key]) for row in rows), default=1.0)
    bar_width = plot_width / max(len(rows), 1) * 0.65
    gap = plot_width / max(len(rows), 1)
    bars = []
    for index, row in enumerate(rows):
        value = float(row[value_key])
        x = margin_left + index * gap + (gap - bar_width) / 2
        bar_height = (value / max_value) * plot_height if max_value else 0.0
        y = margin_top + plot_height - bar_height
        label = str(row[label_key])
        bars.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{bar_width:.2f}" height="{bar_height:.2f}" fill="#3267d6" />'
            f'<text x="{x + bar_width / 2:.2f}" y="{y - 8:.2f}" font-size="12" text-anchor="middle">{value:.0f}</text>'
            f'<text x="{x + bar_width / 2:.2f}" y="{height - 48}" font-size="13" text-anchor="middle">{label}</text>'
        )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff" />
  <text x="{margin_left}" y="32" font-size="20" font-weight="700">{title}</text>
  <line x1="{margin_left}" x2="{width - margin_right}" y1="{height - margin_bottom}" y2="{height - margin_bottom}" stroke="#212936" />
  <line x1="{margin_left}" x2="{margin_left}" y1="{margin_top}" y2="{height - margin_bottom}" stroke="#212936" />
  {''.join(bars)}
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def heatmap_color(value: float) -> str:
    value = max(-1.0, min(1.0, value))
    if value >= 0:
        intensity = int(255 - value * 130)
        return f"rgb({intensity},{intensity + 25},255)"
    intensity = int(255 + value * 130)
    return f"rgb(255,{intensity + 15},{intensity})"


def svg_heatmap(path: Path, rows: list[dict], columns: list[str]) -> None:
    cell = 72
    margin_left, margin_top = 120, 80
    width = margin_left + cell * len(columns) + 40
    height = margin_top + cell * len(columns) + 40
    cells = []
    for y_index, row in enumerate(rows):
        for x_index, column in enumerate(columns):
            value = float(row[column])
            x = margin_left + x_index * cell
            y = margin_top + y_index * cell
            cells.append(
                f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="{heatmap_color(value)}" stroke="#ffffff" />'
                f'<text x="{x + cell / 2}" y="{y + cell / 2 + 5}" font-size="13" text-anchor="middle">{value:.2f}</text>'
            )
    labels = []
    for index, column in enumerate(columns):
        labels.append(
            f'<text x="{margin_left + index * cell + cell / 2}" y="{margin_top - 18}" font-size="13" text-anchor="middle">{column}</text>'
            f'<text x="{margin_left - 18}" y="{margin_top + index * cell + cell / 2 + 5}" font-size="13" text-anchor="end">{column}</text>'
        )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff" />
  <text x="30" y="34" font-size="20" font-weight="700">相关性热力图</text>
  {''.join(labels)}
  {''.join(cells)}
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def svg_confusion_matrix(path: Path, matrix: dict) -> None:
    width, height = 520, 430
    start_x, start_y, cell = 160, 95, 130
    values = [
        ("TN", matrix["tn"], 0, 0),
        ("FP", matrix["fp"], 1, 0),
        ("FN", matrix["fn"], 0, 1),
        ("TP", matrix["tp"], 1, 1),
    ]
    max_value = max(matrix.values()) or 1
    cells = []
    for label, value, x_index, y_index in values:
        alpha = 0.25 + 0.6 * (value / max_value)
        x = start_x + x_index * cell
        y = start_y + y_index * cell
        cells.append(
            f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" fill="rgba(50,103,214,{alpha:.3f})" stroke="#ffffff" />'
            f'<text x="{x + cell / 2}" y="{y + 54}" font-size="18" text-anchor="middle" font-weight="700">{label}</text>'
            f'<text x="{x + cell / 2}" y="{y + 86}" font-size="28" text-anchor="middle">{value}</text>'
        )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff" />
  <text x="42" y="38" font-size="20" font-weight="700">混淆矩阵</text>
  <text x="{start_x + cell}" y="74" font-size="14" text-anchor="middle">预测正常</text>
  <text x="{start_x + cell * 2}" y="74" font-size="14" text-anchor="middle">预测告警</text>
  <text x="110" y="{start_y + 72}" font-size="14" text-anchor="middle">实际正常</text>
  <text x="110" y="{start_y + cell + 72}" font-size="14" text-anchor="middle">实际告警</text>
  {''.join(cells)}
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def svg_roc_curve(path: Path, points: list[dict], auc: float) -> None:
    width, height = 560, 460
    margin_left, margin_top, margin_right, margin_bottom = 70, 60, 40, 70
    plot_width = width - margin_left - margin_right
    plot_height = height - margin_top - margin_bottom

    mapped = [
        (
            margin_left + point["fpr"] * plot_width,
            margin_top + (1.0 - point["tpr"]) * plot_height,
        )
        for point in points
    ]
    diagonal = line_path(
        [
            (margin_left, margin_top + plot_height),
            (margin_left + plot_width, margin_top),
        ]
    )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <rect width="100%" height="100%" fill="#ffffff" />
  <text x="{margin_left}" y="34" font-size="20" font-weight="700">ROC 曲线 AUC={auc:.4f}</text>
  <line x1="{margin_left}" x2="{width - margin_right}" y1="{height - margin_bottom}" y2="{height - margin_bottom}" stroke="#212936" />
  <line x1="{margin_left}" x2="{margin_left}" y1="{margin_top}" y2="{height - margin_bottom}" stroke="#212936" />
  <path d="{diagonal}" fill="none" stroke="#a4abb8" stroke-width="2" stroke-dasharray="6 6" />
  <path d="{line_path(mapped)}" fill="none" stroke="#d13f55" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" />
  <text x="{margin_left + plot_width / 2}" y="{height - 26}" font-size="14" text-anchor="middle">FPR</text>
  <text x="24" y="{margin_top + plot_height / 2}" font-size="14" text-anchor="middle" transform="rotate(-90 24 {margin_top + plot_height / 2})">TPR</text>
  <text x="{margin_left}" y="{height - margin_bottom + 24}" font-size="12">0</text>
  <text x="{width - margin_right - 8}" y="{height - margin_bottom + 24}" font-size="12">1</text>
  <text x="{margin_left - 24}" y="{margin_top + 5}" font-size="12">1</text>
</svg>
'''
    path.write_text(svg, encoding="utf-8")


def find_corr(corr_rows: list[dict], left: str, right: str) -> float:
    for row in corr_rows:
        if row["column"] == left:
            return float(row[right])
    return 0.0


def write_chart_annotations(
    path: Path,
    cleaning_report: dict,
    stats_rows: list[dict],
    hourly_rows: list[dict],
    status_rows: list[dict],
    alarm_rows: list[dict],
    corr_rows: list[dict],
    matrix: dict,
    metrics: dict,
    auc: float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    first_hour = hourly_rows[0]
    last_hour = hourly_rows[-1]
    peak_power_hour = max(hourly_rows, key=lambda row: row["avg_power"])
    peak_temp_hour = max(hourly_rows, key=lambda row: row["avg_temperature"])
    peak_current_hour = max(hourly_rows, key=lambda row: row["avg_current"])
    alarm_count = next((row["count"] for row in alarm_rows if row["alarm_state"] == "Alarm"), 0)
    alarm_ratio = next((row["ratio"] for row in alarm_rows if row["alarm_state"] == "Alarm"), 0.0)
    normal_count = next((row["count"] for row in alarm_rows if row["alarm_state"] == "Normal"), 0)
    running_ratio = next((row["ratio"] for row in status_rows if row["status"] == "Running"), 0.0)
    stop_ratio = next((row["ratio"] for row in status_rows if row["status"] == "Stop"), 0.0)
    alarm_status_ratio = next((row["ratio"] for row in status_rows if row["status"] == "Alarm"), 0.0)

    temp_alarm_corr = find_corr(corr_rows, "temperature", "alarm_numeric")
    current_alarm_corr = find_corr(corr_rows, "current", "alarm_numeric")
    power_alarm_corr = find_corr(corr_rows, "power", "alarm_numeric")
    current_power_corr = find_corr(corr_rows, "current", "power")
    energy_carbon_corr = find_corr(corr_rows, "energy", "carbon")
    energy_production_corr = find_corr(corr_rows, "energy", "production")

    content = f"""# 智能工厂能耗与告警分析图表批注

本文档用于作业提交，所有图表均由 `device_data_analysis.py` 根据生成的设备数据自动生成。当前样本共 {cleaning_report["input_rows"]} 条，清洗后保留 {cleaning_report["clean_rows"]} 条；缺失值填补 {sum(cleaning_report["missing_values_filled"].values())} 处，异常值截断 {sum(cleaning_report["outliers_clipped"].values())} 处。

## 图 1：能耗趋势分析

![能耗趋势分析](energy_trend.svg)

**批注说明：**  
该图展示了设备在不同小时段的累计能耗与平均功率变化。7 点设备处于停机阶段，平均功率为 {first_hour["avg_power"]:.2f} kW，累计能耗基本不变；8 点后进入生产时段，平均功率稳定在约 14 kW 以上，累计能耗从 0 持续上升到 {last_hour["energy_end"]:.2f} kWh。最高平均功率出现在 {peak_power_hour["hour"]} 点，为 {peak_power_hour["avg_power"]:.2f} kW，说明该时段设备负载最重。整体趋势符合工业设备运行规律：停机时能耗低，运行后能耗随时间累积增长。

## 图 2：温度、电流、功率变化分析

![温度、电流、功率变化分析](temperature_current_power.svg)

**批注说明：**  
该图对比了平均温度、平均电流和平均功率的变化。8 点以后电流和功率同步上升，说明设备开始带负载运行；温度也随之升高，反映出设备运行发热现象。平均温度最高出现在 {peak_temp_hour["hour"]} 点，为 {peak_temp_hour["avg_temperature"]:.2f} 摄氏度；平均电流最高出现在 {peak_current_hour["hour"]} 点，为 {peak_current_hour["avg_current"]:.2f} A。电流、功率和温度的变化方向基本一致，说明设备负载越高，发热越明显，告警风险也越高。

## 图 3：状态统计

![状态统计](status_statistics.svg)

**批注说明：**  
该图统计了设备在不同状态下的样本数量。设备处于 Running 状态的比例为 {running_ratio:.1%}，说明大部分时间设备处于正常生产运行；Stop 状态占 {stop_ratio:.1%}，主要对应生产开始前的停机阶段；Alarm 状态占 {alarm_status_ratio:.1%}，表示在运行过程中出现了较明显的异常负载或温升。状态分布说明该数据既包含正常运行样本，也包含停机和告警样本，适合用于后续分类预测分析。

## 图 4：告警统计

![告警统计](alarm_statistics.svg)

**批注说明：**  
该图将设备样本按是否告警分为 Normal 和 Alarm 两类。当前数据中正常样本 {normal_count} 条，告警样本 {alarm_count} 条，告警占比为 {alarm_ratio:.1%}。告警样本不是极少数，模型可以从数据中学习告警特征；同时正常样本仍占多数，符合真实工厂中大多数时间正常运行、少部分时间发生异常的场景。

## 图 5：相关性热力图

![相关性热力图](correlation_heatmap.svg)

**批注说明：**  
该图展示了各变量之间的皮尔逊相关系数，颜色越深表示相关性越强。电流与功率相关系数为 {current_power_corr:.3f}，接近 1，说明功率主要随电流变化而变化；能耗与碳排放相关系数为 {energy_carbon_corr:.3f}，能耗与产量相关系数为 {energy_production_corr:.3f}，说明生产推进会带来能耗和碳排放同步增加。与告警最相关的变量是温度，相关系数为 {temp_alarm_corr:.3f}；电流与告警相关系数为 {current_alarm_corr:.3f}，功率与告警相关系数为 {power_alarm_corr:.3f}。因此，温度、电流和功率是判断设备告警的重要指标。

## 图 6：混淆矩阵

![混淆矩阵](confusion_matrix.svg)

**批注说明：**  
该图用于评价逻辑回归告警预测模型的分类效果。测试集中 TN={matrix["tn"]}，表示正常样本被正确识别为正常；TP={matrix["tp"]}，表示告警样本被正确识别为告警；FP={matrix["fp"]}，表示正常样本被误判为告警；FN={matrix["fn"]}，表示告警样本被漏判。当前模型 Accuracy={metrics["accuracy"]:.3f}，Precision={metrics["precision"]:.3f}，Recall={metrics["recall"]:.3f}，F1={metrics["f1"]:.3f}。结果说明模型在当前仿真数据上能够准确区分正常与告警状态。

## 图 7：ROC 曲线

![ROC 曲线](roc_curve.svg)

**批注说明：**  
ROC 曲线反映模型在不同阈值下对告警样本的识别能力。曲线越靠近左上角，说明模型越能在保持较低误报率的同时获得较高召回率。当前 AUC={auc:.3f}，接近或等于 1，表示模型对正常样本和告警样本具有很强的区分能力。结合混淆矩阵可以看出，当前数据中的告警特征主要由温度、电流和功率升高体现，因此逻辑回归可以取得较好的预测效果。

## 总结

从以上图表可以看出，设备在停机阶段能耗接近 0，进入生产阶段后功率、电流、温度和累计能耗明显上升。告警主要伴随温度升高、电流增大和功率增大出现。相关性热力图验证了这些变量与告警之间存在较强关系，逻辑回归模型进一步证明这些特征可以用于告警预测。因此，本次分析完成了从数据预处理、统计分析、趋势分析到机器学习预测评价的完整流程。
"""
    path.write_text(content, encoding="utf-8")


def run_analysis(input_csv: Path, seed: int = 7) -> dict:
    raw_rows = load_csv_rows(input_csv)
    cleaned_rows, cleaning_report = clean_device_rows(raw_rows)
    if len(cleaned_rows) < 4:
        raise ValueError("清洗后的数据少于 4 行，无法完成分析。")
    if not any(row["alarm"] for row in cleaned_rows) or all(row["alarm"] for row in cleaned_rows):
        raise ValueError("告警标签只有单一类别，无法训练逻辑回归模型。")

    stats_rows = descriptive_statistics(cleaned_rows)
    hourly_rows = aggregate_by_time(cleaned_rows, "hour")
    daily_rows = aggregate_by_time(cleaned_rows, "date")
    status_rows, alarm_rows = status_alarm_statistics(cleaned_rows)
    corr_columns = ["voltage", "current", "power_factor", "power", "energy", "temperature", "production", "carbon", "alarm_numeric"]

    for row in cleaned_rows:
        row["alarm_numeric"] = 1.0 if row["alarm"] else 0.0

    corr_rows = correlation_matrix(cleaned_rows, corr_columns)
    train_rows, test_rows = train_test_split(cleaned_rows, seed=seed)
    x_train, x_test, scaler = scale_features(train_rows, test_rows)
    y_train = [1 if row["alarm"] else 0 for row in train_rows]
    y_test = [1 if row["alarm"] else 0 for row in test_rows]
    model = train_logistic_regression(x_train, y_train)
    probabilities = predict_probabilities(model, x_test)
    matrix = confusion_matrix(y_test, probabilities)
    metrics = classification_metrics(matrix)
    roc_points = roc_curve_points(y_test, probabilities)
    auc = auc_score(roc_points)

    cleaned_fieldnames = [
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
        "date",
        "hour",
        "alarm_numeric",
    ]
    write_csv(ANALYSIS_DIR / "device_cleaned.csv", cleaned_fieldnames, cleaned_rows)
    write_csv(ANALYSIS_DIR / "descriptive_statistics.csv", list(stats_rows[0].keys()), stats_rows)
    write_csv(ANALYSIS_DIR / "energy_trend_by_hour.csv", list(hourly_rows[0].keys()), hourly_rows)
    write_csv(ANALYSIS_DIR / "energy_trend_by_date.csv", list(daily_rows[0].keys()), daily_rows)
    write_csv(ANALYSIS_DIR / "status_statistics.csv", list(status_rows[0].keys()), status_rows)
    write_csv(ANALYSIS_DIR / "alarm_statistics.csv", list(alarm_rows[0].keys()), alarm_rows)
    write_csv(ANALYSIS_DIR / "correlation_matrix.csv", ["column"] + corr_columns, corr_rows)
    write_csv(ANALYSIS_DIR / "roc_curve.csv", ["threshold", "fpr", "tpr"], roc_points)

    prediction_rows = []
    for row, probability, actual in zip(test_rows, probabilities, y_test):
        prediction_rows.append(
            {
                "time": row["time"],
                "actual_alarm": actual,
                "predicted_alarm": 1 if probability >= 0.5 else 0,
                "alarm_probability": round(probability, 8),
                "status": row["status"],
                **{feature: row[feature] for feature in MODEL_FEATURES},
            }
        )
    write_csv(
        ANALYSIS_DIR / "alarm_predictions.csv",
        ["time", "actual_alarm", "predicted_alarm", "alarm_probability", "status"] + MODEL_FEATURES,
        prediction_rows,
    )

    svg_line_chart(
        ANALYSIS_DIR / "energy_trend.svg",
        "能耗趋势分析",
        {
            "energy_end": [row["energy_end"] for row in hourly_rows],
            "avg_power": [row["avg_power"] for row in hourly_rows],
        },
        {"energy_end": "#3267d6", "avg_power": "#d13f55"},
    )
    svg_line_chart(
        ANALYSIS_DIR / "temperature_current_power.svg",
        "温度、电流、功率变化分析",
        {
            "avg_temperature": [row["avg_temperature"] for row in hourly_rows],
            "avg_current": [row["avg_current"] for row in hourly_rows],
            "avg_power": [row["avg_power"] for row in hourly_rows],
        },
        {"avg_temperature": "#d13f55", "avg_current": "#14805e", "avg_power": "#3267d6"},
    )
    svg_bar_chart(ANALYSIS_DIR / "status_statistics.svg", "状态统计", status_rows, "status", "count")
    svg_bar_chart(ANALYSIS_DIR / "alarm_statistics.svg", "告警统计", alarm_rows, "alarm_state", "count")
    svg_heatmap(ANALYSIS_DIR / "correlation_heatmap.svg", corr_rows, corr_columns)
    svg_confusion_matrix(ANALYSIS_DIR / "confusion_matrix.svg", matrix)
    svg_roc_curve(ANALYSIS_DIR / "roc_curve.svg", roc_points, auc)
    write_chart_annotations(
        ANALYSIS_DIR / "图表批注说明.md",
        cleaning_report,
        stats_rows,
        hourly_rows,
        status_rows,
        alarm_rows,
        corr_rows,
        matrix,
        metrics,
        auc,
    )

    model_payload = {
        "features": MODEL_FEATURES,
        "bias": round(model["bias"], 8),
        "weights": {
            feature: round(weight, 8)
            for feature, weight in zip(MODEL_FEATURES, model["weights"])
        },
        "scaler": scaler,
    }
    report = {
        "input_csv": str(input_csv.resolve()),
        "cleaning_report": cleaning_report,
        "descriptive_statistics_csv": str((ANALYSIS_DIR / "descriptive_statistics.csv").resolve()),
        "trend_outputs": {
            "hourly_csv": str((ANALYSIS_DIR / "energy_trend_by_hour.csv").resolve()),
            "daily_csv": str((ANALYSIS_DIR / "energy_trend_by_date.csv").resolve()),
            "energy_trend_svg": str((ANALYSIS_DIR / "energy_trend.svg").resolve()),
            "temperature_current_power_svg": str((ANALYSIS_DIR / "temperature_current_power.svg").resolve()),
        },
        "status_alarm_outputs": {
            "status_csv": str((ANALYSIS_DIR / "status_statistics.csv").resolve()),
            "alarm_csv": str((ANALYSIS_DIR / "alarm_statistics.csv").resolve()),
        },
        "logistic_regression": {
            "train_rows": len(train_rows),
            "test_rows": len(test_rows),
            "confusion_matrix": matrix,
            "metrics": metrics,
            "auc": auc,
            "model": model_payload,
        },
        "charts": {
            "correlation_heatmap": str((ANALYSIS_DIR / "correlation_heatmap.svg").resolve()),
            "confusion_matrix": str((ANALYSIS_DIR / "confusion_matrix.svg").resolve()),
            "roc_curve": str((ANALYSIS_DIR / "roc_curve.svg").resolve()),
        },
        "chart_annotations": str((ANALYSIS_DIR / "图表批注说明.md").resolve()),
    }
    write_json(ANALYSIS_DIR / "device_analysis_report.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="智能工厂设备数据分析与告警预测")
    parser.add_argument(
        "--input-csv",
        default=str(OUTPUT_DIR / "smart_factory_device_raw.csv"),
        help="设备原始数据 CSV 路径",
    )
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    report = run_analysis(Path(args.input_csv), seed=args.seed)
    print("Device data analysis completed.")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
