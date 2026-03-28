from __future__ import annotations

"""Metadata completeness sensitivity analysis for Web of Science exports."""

import argparse
import csv
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from statistics import NormalDist
from typing import Iterable

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd


# ---------------------------------------------------------------------------
# Edit these defaults if your folders move.
# Command-line flags can override them without editing the file.
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
INPUT_DIR = BASE_DIR / "Vos" / "Metanl-h"
OUTPUT_DIR = BASE_DIR / "metadata_completeness_output"


TABULAR_EXTENSIONS = {".txt", ".tsv", ".tab"}
MISSING_MARKERS = {"", "na", "n/a", "nan", "none", "null"}
MIN_REASONABLE_YEAR = 1000
MAX_REASONABLE_YEAR = datetime.now().year + 1

FIELD_CANDIDATES = {
    "year": ["PY", "Year", "Publication Year"],
    "title": ["TI", "Title"],
    "abstract": ["AB", "Abstract"],
    "author_keywords": ["DE", "Author Keywords"],
    "keywords_plus": ["ID", "Keywords Plus"],
    "doi": ["DI", "DOI"],
    "ut": ["UT", "Accession Number"],
}


def list_files(folder: Path, extensions: set[str]) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in extensions
    )


def clean_column_name(value: str) -> str:
    return str(value).strip()


def cleaned_string(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    text = str(value).strip()
    if text.lower() in MISSING_MARKERS:
        return ""
    return text


def normalize_title(value: object) -> str:
    text = cleaned_string(value)
    if not text:
        return ""
    text = unicodedata.normalize("NFKD", text)
    text = text.encode("ascii", "ignore").decode("ascii")
    text = text.lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def detect_delimiter(path: Path) -> str:
    try:
        sample = path.read_text(encoding="utf-8-sig", errors="ignore")[:4096]
    except OSError:
        return "\t"

    if not sample:
        return "\t"

    try:
        return csv.Sniffer().sniff(sample, delimiters="\t,;|").delimiter
    except csv.Error:
        counts = {delimiter: sample.count(delimiter) for delimiter in ("\t", ",", ";", "|")}
        return max(counts, key=counts.get) if any(counts.values()) else "\t"


def choose_column(columns: Iterable[str], candidates: list[str]) -> str | None:
    available = list(columns)
    for candidate in candidates:
        if candidate in available:
            return candidate
    lowered = {col.lower(): col for col in available}
    for candidate in candidates:
        match = lowered.get(candidate.lower())
        if match:
            return match
    return None


def is_present(series: pd.Series) -> pd.Series:
    cleaned = series.fillna("").astype(str).str.strip()
    return ~(cleaned.eq("") | cleaned.str.lower().isin(MISSING_MARKERS))


def read_literal_delimited_file(path: Path, delimiter: str, encoding: str) -> pd.DataFrame:
    text = path.read_text(encoding=encoding, errors="strict")
    lines = text.splitlines()
    if not lines:
        raise ValueError("File is empty.")

    header = [clean_column_name(column) for column in lines[0].split(delimiter)]
    expected_columns = len(header)
    rows: list[list[str]] = []

    for index, line in enumerate(lines[1:], start=2):
        values = line.split(delimiter)
        if len(values) != expected_columns:
            raise ValueError(
                f"Line {index} has {len(values)} columns; expected {expected_columns}."
            )
        rows.append(values)

    frame = pd.DataFrame(rows, columns=header, dtype=str)
    frame["source_file"] = path.name
    return frame


def read_tabular_file(path: Path) -> tuple[pd.DataFrame | None, dict[str, str]]:
    delimiter = detect_delimiter(path)
    errors: list[str] = []

    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            if delimiter == "\t":
                frame = read_literal_delimited_file(path, delimiter=delimiter, encoding=encoding)
                parser_mode = "literal_split"
            else:
                frame = pd.read_csv(
                    path,
                    sep=delimiter,
                    dtype=str,
                    encoding=encoding,
                    keep_default_na=False,
                    na_filter=False,
                    engine="python",
                )
                frame["source_file"] = path.name
                parser_mode = "pandas_read_csv"

            frame.columns = [clean_column_name(column) for column in frame.columns]
            return frame, {
                "file": path.name,
                "status": "success",
                "parser": "tabular",
                "parse_mode": parser_mode,
                "delimiter": repr(delimiter),
                "encoding": encoding,
                "rows": str(len(frame)),
                "columns": str(len(frame.columns)),
            }
        except Exception as exc:  # pragma: no cover - defensive logging
            errors.append(f"{encoding}: {exc}")

    return None, {
        "file": path.name,
        "status": "failed",
        "parser": "tabular",
        "delimiter": repr(delimiter),
        "error": " | ".join(errors),
    }


def summarise_group(label: str, frame: pd.DataFrame) -> dict[str, object]:
    total = int(len(frame))
    if total == 0:
        return {
            "period": label,
            "n_records": 0,
            "n_with_title": 0,
            "pct_with_title": math.nan,
            "n_with_abstract": 0,
            "pct_with_abstract": math.nan,
            "n_with_author_keywords": 0,
            "pct_with_author_keywords": math.nan,
            "n_with_keywords_plus": 0,
            "pct_with_keywords_plus": math.nan,
            "n_with_all_three": 0,
            "pct_with_all_three": math.nan,
            "n_missing_all_three": 0,
            "pct_missing_all_three": math.nan,
        }

    return {
        "period": label,
        "n_records": total,
        "n_with_title": int(frame["has_title"].sum()),
        "pct_with_title": round(frame["has_title"].mean() * 100, 2),
        "n_with_abstract": int(frame["has_AB"].sum()),
        "pct_with_abstract": round(frame["has_AB"].mean() * 100, 2),
        "n_with_author_keywords": int(frame["has_DE"].sum()),
        "pct_with_author_keywords": round(frame["has_DE"].mean() * 100, 2),
        "n_with_keywords_plus": int(frame["has_ID"].sum()),
        "pct_with_keywords_plus": round(frame["has_ID"].mean() * 100, 2),
        "n_with_all_three": int(frame["has_all_three"].sum()),
        "pct_with_all_three": round(frame["has_all_three"].mean() * 100, 2),
        "n_missing_all_three": int(frame["missing_all_three"].sum()),
        "pct_missing_all_three": round(frame["missing_all_three"].mean() * 100, 2),
    }


def build_yearly_table(frame: pd.DataFrame) -> pd.DataFrame:
    valid = frame.dropna(subset=["year_numeric"]).copy()
    valid["year_numeric"] = valid["year_numeric"].astype(int)
    grouped = valid.groupby("year_numeric", sort=True)

    yearly = pd.DataFrame(
        {
            "year": grouped.size().index,
            "n_records": grouped.size().values,
            "n_with_title": grouped["has_title"].sum().values,
            "pct_with_title": (grouped["has_title"].mean() * 100).round(2).values,
            "n_with_abstract": grouped["has_AB"].sum().values,
            "pct_with_abstract": (grouped["has_AB"].mean() * 100).round(2).values,
            "n_with_author_keywords": grouped["has_DE"].sum().values,
            "pct_with_author_keywords": (grouped["has_DE"].mean() * 100).round(2).values,
            "n_with_keywords_plus": grouped["has_ID"].sum().values,
            "pct_with_keywords_plus": (grouped["has_ID"].mean() * 100).round(2).values,
            "n_with_all_three": grouped["has_all_three"].sum().values,
            "pct_with_all_three": (grouped["has_all_three"].mean() * 100).round(2).values,
            "n_missing_all_three": grouped["missing_all_three"].sum().values,
            "pct_missing_all_three": (grouped["missing_all_three"].mean() * 100).round(2).values,
        }
    )
    return yearly.sort_values("year").reset_index(drop=True)


def two_proportion_test(
    success_a: int,
    total_a: int,
    success_b: int,
    total_b: int,
) -> dict[str, object]:
    if not total_a or not total_b:
        return {
            "z_stat": math.nan,
            "p_value": math.nan,
            "difference_pp": math.nan,
        }

    proportion_a = success_a / total_a
    proportion_b = success_b / total_b
    difference = (proportion_b - proportion_a) * 100
    pooled = (success_a + success_b) / (total_a + total_b)
    standard_error = math.sqrt(pooled * (1 - pooled) * ((1 / total_a) + (1 / total_b)))

    if standard_error == 0:
        return {
            "z_stat": math.nan,
            "p_value": math.nan,
            "difference_pp": round(difference, 2),
        }

    z_stat = (proportion_b - proportion_a) / standard_error
    p_value = 2 * (1 - NormalDist().cdf(abs(z_stat)))
    return {
        "z_stat": round(z_stat, 4),
        "p_value": p_value,
        "difference_pp": round(difference, 2),
    }


def write_parsing_log(log_rows: list[dict[str, str]], output_path: Path) -> None:
    lines = []
    for row in log_rows:
        lines.append(" | ".join(f"{key}={value}" for key, value in row.items()))
    output_path.write_text("\n".join(lines), encoding="utf-8")


def plot_single_metric(
    yearly: pd.DataFrame,
    column: str,
    label: str,
    output_path: Path,
) -> None:
    plt.figure(figsize=(10, 5))
    plt.plot(yearly["year"], yearly[column], color="#1f5a7a", linewidth=2, marker="o", markersize=3)
    plt.axvline(1991, color="#b85c38", linestyle="--", linewidth=1.5)
    plt.ylim(0, 100)
    plt.xlabel("Publication year")
    plt.ylabel("Coverage (%)")
    plt.title(label)
    plt.grid(True, axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(output_path, dpi=300)
    plt.close()


def plot_combined(yearly: pd.DataFrame, output_path: Path, focused: bool = False) -> None:
    plot_frame = yearly.copy()
    if focused:
        plot_frame = plot_frame[(plot_frame["year"] >= 1975) & (plot_frame["year"] <= 1995)]
        if plot_frame.empty:
            return

    plt.figure(figsize=(10, 5))
    plt.plot(plot_frame["year"], plot_frame["pct_with_abstract"], color="#1f5a7a", linewidth=2, label="Abstract")
    plt.plot(plot_frame["year"], plot_frame["pct_with_author_keywords"], color="#d17a22", linewidth=2, label="Author keywords")
    plt.plot(plot_frame["year"], plot_frame["pct_with_keywords_plus"], color="#3b7d3a", linewidth=2, label="Keywords Plus")
    plt.axvline(1991, color="#b85c38", linestyle="--", linewidth=1.5)
    plt.ylim(0, 100)
    plt.xlabel("Publication year")
    plt.ylabel("Coverage (%)")
    plt.title("Yearly metadata coverage" + (" (1975-1995 focus)" if focused else ""))
    plt.grid(True, axis="y", alpha=0.25)
    plt.legend(frameon=False)
    plt.tight_layout()
    plt.savefig(output_path, dpi=300)
    plt.close()


def format_pct(value: float) -> str:
    if pd.isna(value):
        return "NA"
    return f"{value:.1f}%"


def format_p_value(value: float) -> str:
    if pd.isna(value):
        return "NA"
    if value < 0.001:
        return "<0.001"
    return f"{value:.3f}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Audit Web of Science metadata completeness before and after 1991."
    )
    parser.add_argument("--input-dir", type=Path, default=INPUT_DIR, help="Folder containing tab-delimited WoS exports.")
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR, help="Folder where outputs will be written.")
    return parser.parse_args()


def main(input_dir: Path, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    parsing_log: list[dict[str, str]] = []

    tabular_files = list_files(input_dir, TABULAR_EXTENSIONS)

    frames: list[pd.DataFrame] = []
    successful_tabular = 0

    for path in tabular_files:
        frame, log_row = read_tabular_file(path)
        parsing_log.append(log_row)
        if frame is not None:
            frames.append(frame)
            successful_tabular += 1

    if not frames:
        write_parsing_log(parsing_log, output_dir / "parsing_log.txt")
        raise RuntimeError("No records could be parsed from the supplied folders.")

    merged = pd.concat(frames, ignore_index=True, sort=False)
    merged.columns = [clean_column_name(column) for column in merged.columns]
    original_columns = list(merged.columns)

    detected_fields = {
        field: choose_column(merged.columns, candidates)
        for field, candidates in FIELD_CANDIDATES.items()
    }

    merged["year"] = merged[detected_fields["year"]] if detected_fields["year"] else ""
    merged["title"] = merged[detected_fields["title"]] if detected_fields["title"] else ""
    merged["abstract"] = merged[detected_fields["abstract"]] if detected_fields["abstract"] else ""
    merged["author_keywords"] = (
        merged[detected_fields["author_keywords"]] if detected_fields["author_keywords"] else ""
    )
    merged["keywords_plus"] = (
        merged[detected_fields["keywords_plus"]] if detected_fields["keywords_plus"] else ""
    )
    merged["doi"] = merged[detected_fields["doi"]] if detected_fields["doi"] else ""
    merged["ut"] = merged[detected_fields["ut"]] if detected_fields["ut"] else ""

    initial_row_count = len(merged)

    merged["year_numeric"] = pd.to_numeric(merged["year"], errors="coerce")
    merged["year_numeric"] = merged["year_numeric"].where(
        merged["year_numeric"].between(MIN_REASONABLE_YEAR, MAX_REASONABLE_YEAR)
    )
    merged["ut_clean"] = merged["ut"].map(cleaned_string)
    merged["doi_clean"] = merged["doi"].map(cleaned_string).str.lower()
    merged["title_norm"] = merged["title"].map(normalize_title)
    merged["year_key"] = merged["year_numeric"].fillna(-1).astype(int).astype(str)
    merged["title_year_key"] = merged["title_norm"] + "||" + merged["year_key"]

    merged["dedupe_key_source"] = "ROW_ONLY"
    merged.loc[merged["ut_clean"] != "", "dedupe_key_source"] = "UT"
    merged.loc[(merged["ut_clean"] == "") & (merged["doi_clean"] != ""), "dedupe_key_source"] = "DOI"
    merged.loc[
        (merged["ut_clean"] == "") & (merged["doi_clean"] == "") & (merged["title_norm"] != "") & (merged["year_numeric"].notna()),
        "dedupe_key_source",
    ] = "TITLE_YEAR"

    merged["_row_id"] = range(len(merged))
    merged["_dedupe_key"] = "ROW::" + merged["_row_id"].astype(str)
    merged.loc[merged["dedupe_key_source"] == "UT", "_dedupe_key"] = "UT::" + merged["ut_clean"]
    merged.loc[merged["dedupe_key_source"] == "DOI", "_dedupe_key"] = "DOI::" + merged["doi_clean"]
    merged.loc[merged["dedupe_key_source"] == "TITLE_YEAR", "_dedupe_key"] = "TITLEYEAR::" + merged["title_year_key"]

    clean = merged.drop_duplicates(subset="_dedupe_key", keep="first").copy()
    final_row_count = len(clean)
    duplicates_removed = initial_row_count - final_row_count

    clean["has_title"] = is_present(clean["title"])
    clean["has_AB"] = is_present(clean["abstract"])
    clean["has_DE"] = is_present(clean["author_keywords"])
    clean["has_ID"] = is_present(clean["keywords_plus"])
    clean["has_all_three"] = clean["has_AB"] & clean["has_DE"] & clean["has_ID"]
    clean["missing_all_three"] = ~clean["has_AB"] & ~clean["has_DE"] & ~clean["has_ID"]

    yearly = build_yearly_table(clean)

    valid_years = clean.dropna(subset=["year_numeric"]).copy()
    valid_years["year_numeric"] = valid_years["year_numeric"].astype(int)

    period_rows = [
        summarise_group("pre_1991", valid_years[valid_years["year_numeric"] < 1991]),
        summarise_group("y1991_plus", valid_years[valid_years["year_numeric"] >= 1991]),
        summarise_group("pre_1990", valid_years[valid_years["year_numeric"] <= 1990]),
        summarise_group("post_1990", valid_years[valid_years["year_numeric"] >= 1991]),
    ]
    period_table = pd.DataFrame(period_rows)

    pre_1991 = valid_years[valid_years["year_numeric"] < 1991]
    y1991_plus = valid_years[valid_years["year_numeric"] >= 1991]

    statistical_checks = []
    for metric_name, column_name in [
        ("abstract", "has_AB"),
        ("author_keywords", "has_DE"),
        ("keywords_plus", "has_ID"),
    ]:
        test_result = two_proportion_test(
            int(pre_1991[column_name].sum()),
            int(len(pre_1991)),
            int(y1991_plus[column_name].sum()),
            int(len(y1991_plus)),
        )
        statistical_checks.append(
            {
                "metric": metric_name,
                "pre_1991_success": int(pre_1991[column_name].sum()),
                "pre_1991_total": int(len(pre_1991)),
                "y1991_plus_success": int(y1991_plus[column_name].sum()),
                "y1991_plus_total": int(len(y1991_plus)),
                **test_result,
            }
        )

    clean.to_csv(output_dir / "merged_wos_clean.csv", index=False, encoding="utf-8-sig")
    yearly.to_csv(output_dir / "yearly_metadata_completeness.csv", index=False, encoding="utf-8-sig")
    yearly[(yearly["year"] >= 1975) & (yearly["year"] <= 1995)].to_csv(
        output_dir / "yearly_metadata_completeness_1975_1995.csv",
        index=False,
        encoding="utf-8-sig",
    )
    period_table.to_csv(output_dir / "period_metadata_completeness.csv", index=False, encoding="utf-8-sig")
    pd.DataFrame(statistical_checks).to_csv(
        output_dir / "statistical_checks.csv",
        index=False,
        encoding="utf-8-sig",
    )
    write_parsing_log(parsing_log, output_dir / "parsing_log.txt")

    plot_single_metric(yearly, "pct_with_abstract", "Yearly abstract coverage", output_dir / "abstract_coverage_yearly.png")
    plot_single_metric(
        yearly,
        "pct_with_author_keywords",
        "Yearly author keyword coverage",
        output_dir / "author_keywords_coverage_yearly.png",
    )
    plot_single_metric(
        yearly,
        "pct_with_keywords_plus",
        "Yearly Keywords Plus coverage",
        output_dir / "keywords_plus_coverage_yearly.png",
    )
    plot_combined(yearly, output_dir / "combined_metadata_coverage_yearly.png")
    plot_combined(yearly, output_dir / "combined_metadata_coverage_1975_1995.png", focused=True)

    year_1990 = yearly.loc[yearly["year"] == 1990]
    year_1991 = yearly.loc[yearly["year"] == 1991]

    breakpoint_text = "A direct 1990-versus-1991 comparison was not possible from the available years."
    if not year_1990.empty and not year_1991.empty:
        ab_jump = year_1991["pct_with_abstract"].iloc[0] - year_1990["pct_with_abstract"].iloc[0]
        de_jump = year_1991["pct_with_author_keywords"].iloc[0] - year_1990["pct_with_author_keywords"].iloc[0]
        id_jump = year_1991["pct_with_keywords_plus"].iloc[0] - year_1990["pct_with_keywords_plus"].iloc[0]
        breakpoint_text = (
            f"Between 1990 and 1991, abstract coverage changed by {ab_jump:.1f} percentage points, "
            f"author keyword coverage by {de_jump:.1f} points, and Keywords Plus coverage by {id_jump:.1f} points."
        )

    report_lines = [
        "# Metadata Completeness Sensitivity Analysis",
        "",
        f"Generated: {datetime.now().isoformat(timespec='seconds')}",
        "",
        "## Data Ingestion",
        "",
        f"- Tab-delimited WoS files discovered: {len(tabular_files)}",
        f"- Tab-delimited WoS files parsed successfully: {successful_tabular}",
        f"- Rows before deduplication: {initial_row_count}",
        f"- Duplicates removed: {duplicates_removed}",
        f"- Rows after deduplication: {final_row_count}",
        "",
        "## Fields Detected",
        "",
        f"- Publication year field: `{detected_fields['year']}`",
        f"- Title field: `{detected_fields['title']}`",
        f"- Abstract field: `{detected_fields['abstract']}`",
        f"- Author keywords field: `{detected_fields['author_keywords']}`",
        f"- Keywords Plus field: `{detected_fields['keywords_plus']}`",
        f"- DOI field: `{detected_fields['doi']}`",
        f"- Unique record field: `{detected_fields['ut']}`",
        f"- Total distinct source columns in merged export: {len(original_columns)}",
        f"- Column names: {', '.join(sorted(original_columns))}",
        "",
        "## Deduplication Rule",
        "",
        "- Primary key: `UT`",
        "- Secondary key: `DOI` when `UT` was missing",
        "- Tertiary key: normalized `title + year` when both `UT` and `DOI` were missing",
        "- Remaining rows without any of those identifiers were retained as unique rows",
        "",
        "## Completeness Results",
        "",
        (
            f"- Pre-1991 (`n={len(pre_1991)}`): abstract {format_pct(period_table.loc[period_table['period'] == 'pre_1991', 'pct_with_abstract'].iloc[0])}, "
            f"author keywords {format_pct(period_table.loc[period_table['period'] == 'pre_1991', 'pct_with_author_keywords'].iloc[0])}, "
            f"Keywords Plus {format_pct(period_table.loc[period_table['period'] == 'pre_1991', 'pct_with_keywords_plus'].iloc[0])}, "
            f"all three {format_pct(period_table.loc[period_table['period'] == 'pre_1991', 'pct_with_all_three'].iloc[0])}, "
            f"missing all three {format_pct(period_table.loc[period_table['period'] == 'pre_1991', 'pct_missing_all_three'].iloc[0])}."
        ),
        (
            f"- 1991-and-later (`n={len(y1991_plus)}`): abstract {format_pct(period_table.loc[period_table['period'] == 'y1991_plus', 'pct_with_abstract'].iloc[0])}, "
            f"author keywords {format_pct(period_table.loc[period_table['period'] == 'y1991_plus', 'pct_with_author_keywords'].iloc[0])}, "
            f"Keywords Plus {format_pct(period_table.loc[period_table['period'] == 'y1991_plus', 'pct_with_keywords_plus'].iloc[0])}, "
            f"all three {format_pct(period_table.loc[period_table['period'] == 'y1991_plus', 'pct_with_all_three'].iloc[0])}, "
            f"missing all three {format_pct(period_table.loc[period_table['period'] == 'y1991_plus', 'pct_missing_all_three'].iloc[0])}."
        ),
        f"- {breakpoint_text}",
        "",
        "## Statistical Checks",
        "",
    ]

    for row in statistical_checks:
        report_lines.append(
            (
                f"- {row['metric']}: pre-1991 {row['pre_1991_success']}/{row['pre_1991_total']} vs 1991+ "
                f"{row['y1991_plus_success']}/{row['y1991_plus_total']}; difference {row['difference_pp']:.2f} percentage points; "
                f"two-proportion z-test p={format_p_value(row['p_value'])}."
            )
        )

    report_lines.extend(
        [
            "",
            "## Interpretation",
            "",
            (
                "The yearly coverage plots and period summaries should be interpreted as a metadata-completeness sensitivity check: "
                "if abstract, author keyword, and Keywords Plus coverage increase sharply around 1990-1991, then at least part of any "
                "observed increase in Topic-search retrieval after that breakpoint may reflect improved indexing completeness rather than only real growth in the literature."
            ),
        ]
    )

    (output_dir / "summary_report.md").write_text("\n".join(report_lines), encoding="utf-8")

    print(f"Tabular files read successfully: {successful_tabular}/{len(tabular_files)}")
    print(f"Rows before deduplication: {initial_row_count}")
    print(f"Duplicates removed: {duplicates_removed}")
    print(f"Rows after deduplication: {final_row_count}")
    print(f"Outputs written to: {output_dir}")


if __name__ == "__main__":
    arguments = parse_args()
    main(arguments.input_dir, arguments.output_dir)
