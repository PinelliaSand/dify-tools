# -*- coding: utf-8 -*-
import argparse
import csv
from pathlib import Path


def read_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def exclusion_reason(row):
    reasons = []
    if row.get("department") == "待复核":
        reasons.append("department=待复核")
    if row.get("material_type") == "待复核":
        reasons.append("material_type=待复核")
    if row.get("year") == "unknown":
        reasons.append("year=unknown")
    if not (row.get("source_key") or "").strip():
        reasons.append("source_key 为空")
    if not (row.get("file_hash") or "").strip():
        reasons.append("file_hash 为空")
    return "；".join(reasons)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="metadata.csv", help="扫描生成的 metadata.csv")
    parser.add_argument("--out", default="metadata_sync_ready.csv", help="可正式同步的 CSV")
    parser.add_argument("--excluded-out", default="sync_excluded_review.csv", help="被排除的待复核 CSV")
    args = parser.parse_args()

    rows = read_rows(args.csv)
    if not rows:
        raise SystemExit("metadata CSV 为空")
    fieldnames = list(rows[0].keys())
    ready = []
    excluded = []
    for row in rows:
        reason = exclusion_reason(row)
        if reason:
            excluded.append({**row, "exclude_reason": reason})
        else:
            ready.append(row)

    write_rows(args.out, ready, fieldnames)
    write_rows(args.excluded_out, excluded, fieldnames + ["exclude_reason"])
    print(f"原始记录数：{len(rows)}")
    print(f"可同步记录数：{len(ready)} -> {Path(args.out).resolve()}")
    print(f"待复核/已排除记录数：{len(excluded)} -> {Path(args.excluded_out).resolve()}")
    if not ready:
        raise SystemExit("没有可同步记录，请先处理待复核数据")


if __name__ == "__main__":
    main()
