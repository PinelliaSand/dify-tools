# -*- coding: utf-8 -*-
import argparse
import csv
import os
import re
from collections import Counter

NORMAL_TYPES = {"政策文件", "法律法规", "讲话稿", "工作总结", "工作进展材料", "典型案例", "调研报告"}
OFFICE_TYPES = {"收文", "发文"}
REQUIRED = ["upload_name", "department", "material_type", "year", "source_path"]
YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True, help="metadata.csv")
    parser.add_argument("--file-column", default="staged_file_path", help="文件路径列，默认 staged_file_path")
    parser.add_argument(
        "--strict-material-types",
        action="store_true",
        help="开启后按 README 的普通处室 7 类/总办公室收发文规则校验 material_type",
    )
    args = parser.parse_args()

    errors = []
    warnings = []
    with open(args.csv, "r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit("CSV 为空")

    upload_names = [r.get("upload_name", "").strip() for r in rows]
    for name, c in Counter(upload_names).items():
        if name and c > 1:
            errors.append(f"upload_name 重复：{name}")

    for idx, r in enumerate(rows, start=2):
        for col in REQUIRED:
            if not r.get(col, "").strip():
                errors.append(f"第{idx}行缺少必填字段：{col}")

        dept_type = r.get("department_type", "").strip()
        material_type = r.get("material_type", "").strip()
        department = r.get("department", "").strip()
        year = r.get("year", "").strip()

        if department == "待复核" or material_type == "待复核":
            warnings.append(f"第{idx}行 department/material_type 需要复核：{department}/{material_type}")

        if dept_type and dept_type not in {"普通处室", "总办公室"}:
            warnings.append(f"第{idx}行 department_type 建议为 普通处室/总办公室，当前：{dept_type}")

        if args.strict_material_types:
            if dept_type == "总办公室" or department == "总办公室":
                if material_type not in OFFICE_TYPES:
                    errors.append(f"第{idx}行 总办公室 material_type 必须是 收文/发文，当前：{material_type}")
            elif material_type not in NORMAL_TYPES:
                errors.append(f"第{idx}行 普通处室 material_type 不在7类清单中：{material_type}")

        if year != "unknown" and not YEAR_RE.match(year):
            warnings.append(f"第{idx}行 year 建议为 4 位年份或 unknown，当前：{year}")
        if year == "unknown":
            warnings.append(f"第{idx}行 year=unknown；Dify year 是 number 字段，上传时会跳过该字段")

        file_path = r.get(args.file_column, "").strip() or r.get("file_path", "").strip()
        if file_path and not os.path.exists(file_path):
            errors.append(f"第{idx}行文件不存在：{file_path}")

    if errors:
        with open("metadata_errors.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(errors))
        print("校验失败，已输出 metadata_errors.txt")
        for e in errors[:50]:
            print("ERROR:", e)
        if len(errors) > 50:
            print(f"还有 {len(errors)-50} 条错误未显示")
        raise SystemExit(1)
    else:
        old_error = "metadata_errors.txt"
        if os.path.exists(old_error):
            os.remove(old_error)

    if warnings:
        with open("metadata_warnings.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(warnings))
        print("校验通过，但有警告，已输出 metadata_warnings.txt")
        for w in warnings[:20]:
            print("WARN:", w)
        if len(warnings) > 20:
            print(f"还有 {len(warnings)-20} 条警告未显示")
    else:
        old_warning = "metadata_warnings.txt"
        if os.path.exists(old_warning):
            os.remove(old_warning)
        print("校验通过")


if __name__ == "__main__":
    main()
