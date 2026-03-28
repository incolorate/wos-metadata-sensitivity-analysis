# WoS Metadata Sensitivity Analysis

This repository contains a reproducible script for auditing metadata completeness in Web of Science Core Collection tab-delimited exports, with a focus on whether pre-1991 records are missing non-title Topic-field metadata such as abstracts, author keywords, and Keywords Plus.

## What The Script Does

The main script, `wos_metadata_sensitivity_analysis.py`, reads all tab-delimited WoS export files from a folder, detects the delimiter, standardizes key fields, merges files into a master dataset, deduplicates records, computes metadata-completeness indicators, and exports summary tables, figures, and a markdown report.

## Requirements

- Python 3.10 or newer
- Packages listed in `requirements.txt`

Install dependencies with:

```bash
pip install -r requirements.txt
```

## Usage

Run with the default folder structure:

```bash
python wos_metadata_sensitivity_analysis.py
```

Run with explicit paths:

```bash
python wos_metadata_sensitivity_analysis.py \
  --input-dir "C:/path/to/Vos/" \
  --output-dir "C:/path/to/output"
```

## Outputs

The script writes these files to the output folder:

- `merged_wos_clean.csv`
- `yearly_metadata_completeness.csv`
- `yearly_metadata_completeness_1975_1995.csv`
- `period_metadata_completeness.csv`
- `statistical_checks.csv`
- `parsing_log.txt`
- `summary_report.md`
- `abstract_coverage_yearly.png`
- `author_keywords_coverage_yearly.png`
- `keywords_plus_coverage_yearly.png`
- `combined_metadata_coverage_yearly.png`
- `combined_metadata_coverage_1975_1995.png`

## Key Analysis Rules

- Tab-delimited WoS exports are the only input source used by this script.
- Preferred field names are WoS tags such as `PY`, `TI`, `AB`, `DE`, `ID`, `DI`, and `UT`.
- Deduplication priority is `UT`, then `DOI`, then normalized `title + year`.
- Missingness for `AB`, `DE`, and `ID` treats empty strings, whitespace-only values, `NA`, `nan`, `null`, and similar placeholders as missing.
- The script does not reconstruct or invent missing metadata from external sources.

## Notes

- The Python script is the clean, shareable analysis entry point.
- The local PowerShell runner in this workspace was only used to generate outputs in an environment where Python packages were unavailable.
