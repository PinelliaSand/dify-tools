# -*- coding: utf-8 -*-
import argparse
import csv
import os
from collections import Counter

NORMAL_TYPES = {"政策文件", "法律法规", "讲话稿", "工作总结", "工作进展材料", "典型案例", "调研报告"}
OFFICE_TYPES = {"收文", "发文"}
VALID_DEPARTMENT_TYPES = {"普通处室", "总办公室"}
VALID_YEARS = {"2023", "2024", "2025", "unknown"}
REQUIRED = [
    "upload_name", "department", "department_type", "material_type", "year",
    "source_path", "source_key", "file_hash",
]


def read_rows(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_rows(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def remove_if_exists(path):
    if os.path.exists(path):
        os.remove(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True, help="metadata.csv")
    parser.add_argument("--file-column", default="staged_file_path", help="文件路径列，默认 staged_file_path")
    args = parser.parse_args()

    errors = []
    warnings = []
    rows = read_rows(args.csv)
    if not rows:
        raise SystemExit("CSV 为空")

    upload_names = [r.get("upload_name", "").strip() for r in rows]
    for name, count in Counter(upload_names).items():
        if name and count > 1:
            errors.append(f"upload_name 重复：{name}")

    source_keys = [r.get("source_key", "").strip() for r in rows]
    for key, count in Counter(source_keys).items():
        if key and count > 1:
            errors.append(f"source_key 重复：{key}")

    review_rows = []
    for idx, row in enumerate(rows, start=2):
        for col in REQUIRED:
            if not row.get(col, "").strip():
                errors.append(f"第{idx}行缺少必填字段：{col}")

        department = row.get("department", "").strip()
        department_type = row.get("department_type", "").strip()
        material_type = row.get("material_type", "").strip()
        topic = row.get("topic", "").strip()
        year = row.get("year", "").strip()

        if department_type not in VALID_DEPARTMENT_TYPES:
            errors.append(f"第{idx}行 department_type 必须是 普通处室/总办公室，当前：{department_type}")

        needs_review = False
        is_office = department_type == "总办公室" or department == "总办公室"
        if is_office:
            if department != "总办公室":
                errors.append(f"第{idx}行 department_type=总办公室，但 department 不是总办公室")
            if material_type == "待复核":
                needs_review = True
                warnings.append(f"第{idx}行 总办公室 material_type=待复核，需要人工复核：{row.get('source_path', '')}")
            elif material_type not in OFFICE_TYPES:
                errors.append(f"第{idx}行 总办公室 material_type 必须是 收文/发文，当前：{material_type}")
        elif material_type == "待复核":
            needs_review = True
            warnings.append(f"第{idx}行 material_type=待复核，需要人工复核：{row.get('source_path', '')}")
        elif material_type not in NORMAL_TYPES:
            errors.append(f"第{idx}行 普通处室 material_type 必须是 7 类之一，当前：{material_type}；细分类请写入 topic")

        if year not in VALID_YEARS:
            errors.append(f"第{idx}行 year 必须是 2023/2024/2025/unknown，当前：{year}")
        elif year == "unknown":
            needs_review = True
            warnings.append(f"第{idx}行 year=unknown；Dify year 是 number 字段，上传时会跳过该字段")

        if material_type == "待复核" and topic:
            target = "收文/发文" if is_office else "7 类"
            warnings.append(f"第{idx}行 topic={topic}，但 material_type 仍需人工归入 {target}")

        file_path = row.get(args.file_column, "").strip() or row.get("file_path", "").strip()
        if not file_path:
            errors.append(f"第{idx}行缺少 staged_file_path 或 file_path")
        elif not os.path.exists(file_path):
            errors.append(f"第{idx}行文件不存在：{file_path}")

        if needs_review:
            review_rows.append(row)

    if review_rows:
        write_rows("metadata_review_required.csv", review_rows, rows[0].keys())
        print(f"需人工复核 {len(review_rows)} 行，已输出 metadata_review_required.csv")
    else:
        remove_if_exists("metadata_review_required.csv")

    if errors:
        with open("metadata_errors.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(errors))
        print("校验失败，已输出 metadata_errors.txt")
        for e in errors[:50]:
            print("ERROR:", e)
        if len(errors) > 50:
            print(f"还有 {len(errors) - 50} 条错误未显示")
        raise SystemExit(1)
    remove_if_exists("metadata_errors.txt")

    if warnings:
        with open("metadata_warnings.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(warnings))
        print("校验通过，但有警告，已输出 metadata_warnings.txt")
        for w in warnings[:20]:
            print("WARN:", w)
        if len(warnings) > 20:
            print(f"还有 {len(warnings) - 20} 条警告未显示")
    else:
        remove_if_exists("metadata_warnings.txt")
        print("校验通过")


if __name__ == "__main__":
    main()
