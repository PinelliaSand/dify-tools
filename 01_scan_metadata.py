# -*- coding: utf-8 -*-
import argparse
import csv
import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path

NORMAL_TYPES = ["政策文件", "法律法规", "讲话稿", "工作总结", "工作进展材料", "典型案例", "调研报告"]
OFFICE_TYPES = ["收文", "发文"]
SUPPORTED_EXTS = {".pdf", ".doc", ".docx", ".txt", ".md", ".html", ".htm", ".csv", ".xlsx", ".xls", ".pptx", ".ppt"}
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
IGNORE_DIR_NAMES = {"普通处室", "资料", "资料库", "历史资料", "政务资料", "知识库测试"}


def safe_name(s):
    s = str(s or "").strip()
    s = re.sub(r'[\\/:*?"<>|]+', "_", s)
    s = re.sub(r"\s+", "_", s)
    return s[:120] if len(s) > 120 else s


def sha1_text(text, n=None):
    digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
    return digest[:n] if n else digest


def sha1_file(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def is_year_part(part):
    return bool(YEAR_RE.search(str(part)))


def detect_year(parts, filename):
    joined = "/".join(list(parts) + [filename])
    m = YEAR_RE.search(joined)
    return m.group(1) if m else "unknown"


def normalized_source_path(root, file_path, department_name=""):
    rel = file_path.relative_to(root)
    if department_name and (not rel.parts or rel.parts[0] != department_name):
        rel = Path(department_name) / rel
    return str(rel).replace("\\", "/")


def pick_department(root, source_parts, department_name=""):
    if department_name:
        return department_name
    if source_parts and source_parts[0] not in IGNORE_DIR_NAMES and not is_year_part(source_parts[0]):
        return source_parts[0]
    if root.name and root.name not in IGNORE_DIR_NAMES:
        return root.name
    return "待复核"


def parts_after_department(source_parts, department):
    parts = list(source_parts)
    if parts and parts[0] == department:
        return parts[1:]
    return parts


def clean_topic_candidates(parts, department):
    return [
        p for p in parts
        if p
        and p != department
        and p not in IGNORE_DIR_NAMES
        and p not in NORMAL_TYPES
        and p not in OFFICE_TYPES
        and not is_year_part(p)
    ]


def pick_material_and_topic(parts, filename, department):
    search_parts = list(parts)

    if department == "总办公室":
        material_type = ""
        for part in search_parts:
            if part in OFFICE_TYPES:
                material_type = part
                break
        if not material_type:
            for t in OFFICE_TYPES:
                if t in filename:
                    material_type = t
                    break
        topic_candidates = clean_topic_candidates(search_parts, department)
        return material_type or "待复核", topic_candidates[-1] if topic_candidates else ""

    material_type = ""
    for part in search_parts:
        if part in NORMAL_TYPES:
            material_type = part
            break
    if not material_type:
        for t in NORMAL_TYPES:
            if t in filename:
                material_type = t
                break

    topic_candidates = clean_topic_candidates(search_parts, department)
    topic = topic_candidates[-1] if topic_candidates else ""
    return material_type or "待复核", topic


def build_keywords(row):
    values = [
        row.get("department", ""),
        row.get("material_type", ""),
        row.get("topic", ""),
        row.get("year", ""),
        Path(row.get("original_file_name", "")).stem,
    ]
    return ";".join([str(v) for v in values if v and v != "unknown"])


def detect_metadata(root, file_path, department_name=""):
    source_path = normalized_source_path(root, file_path, department_name)
    source_rel = Path(source_path)
    source_parts = list(source_rel.parts[:-1])
    filename = source_rel.name
    department = pick_department(root, source_parts, department_name)
    material_parts = parts_after_department(source_parts, department)
    year = detect_year(source_parts, filename)
    material_type, topic = pick_material_and_topic(material_parts, filename, department)
    department_type = "总办公室" if department == "总办公室" else "普通处室"
    doc_role = "历史文件" if department_type == "总办公室" else "历史范文"
    quality = "待复核" if material_type == "待复核" else "普通"
    stat = file_path.stat()
    modified_time = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    source_key = sha1_text(source_path.lower())

    row = {
        "department": department,
        "department_type": department_type,
        "material_type": material_type,
        "topic": topic,
        "year": year,
        "doc_role": doc_role,
        "quality": quality,
        "source_path": source_path,
        "source_key": source_key,
        "file_hash": sha1_file(file_path),
        "file_size": str(stat.st_size),
        "modified_time": modified_time,
    }
    row["keywords"] = build_keywords({**row, "original_file_name": filename})
    return row


def build_upload_name(row, original_name):
    ext = Path(original_name).suffix
    stem = Path(original_name).stem
    prefix = "__".join([
        safe_name(row["department"]),
        safe_name(row["material_type"]),
        safe_name(row["year"]),
        row["source_key"][:10],
    ])
    return f"{prefix}__{safe_name(stem)}{ext}"


def resolve_scan_root(root, only_department):
    if not only_department:
        return root
    candidate = root / only_department
    if candidate.exists() and candidate.is_dir():
        return candidate
    if root.name == only_department:
        return root
    return root


def iter_candidate_files(scan_root):
    for fp in scan_root.rglob("*"):
        if fp.is_file():
            yield fp


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, help="资料根目录；可以是处室上级目录，也可以直接是处室目录")
    parser.add_argument("--out", default="metadata.csv", help="输出 CSV")
    parser.add_argument("--stage-dir", default="", help="复制并重命名后的上传目录")
    parser.add_argument("--department-name", default="", help="root 直接是处室目录时填写，例如：计划财务处")
    parser.add_argument("--only-department", default="", help="root 是上级目录时，只扫描指定处室")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    if not root.exists():
        raise SystemExit(f"资料根目录不存在：{root}")

    scan_root = resolve_scan_root(root, args.only_department)
    department_name = args.department_name.strip() or args.only_department.strip()
    if not department_name and scan_root != root:
        department_name = scan_root.name

    out_csv = Path(args.out).resolve()
    stage_dir = Path(args.stage_dir).resolve() if args.stage_dir else None
    if stage_dir:
        stage_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    skipped = []

    for fp in iter_candidate_files(scan_root):
        if fp.name.startswith("~$"):
            skipped.append((str(fp), "Office临时文件"))
            continue
        if fp.suffix.lower() not in SUPPORTED_EXTS:
            skipped.append((str(fp), f"不支持的后缀：{fp.suffix}"))
            continue

        meta = detect_metadata(root, fp, department_name)
        original_file_name = fp.name
        upload_name = build_upload_name(meta, original_file_name)
        staged_file_path = ""
        if stage_dir:
            staged = stage_dir / upload_name
            shutil.copy2(fp, staged)
            staged_file_path = str(staged)

        row = {
            "file_path": str(fp),
            "original_file_name": original_file_name,
            "upload_name": upload_name,
            "staged_file_path": staged_file_path,
            **meta,
        }
        row["keywords"] = build_keywords(row)
        rows.append(row)

    fieldnames = [
        "file_path", "original_file_name", "upload_name", "staged_file_path",
        "department", "department_type", "material_type", "topic", "year",
        "doc_role", "quality", "source_path", "source_key", "file_hash",
        "file_size", "modified_time", "keywords",
    ]
    with open(out_csv, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    review_rows = [
        r for r in rows
        if r.get("department") == "待复核"
        or r.get("material_type") == "待复核"
        or r.get("year") == "unknown"
    ]
    departments = sorted({r["department"] for r in rows if r.get("department")})
    report = [
        f"资料根目录：{root}",
        f"实际扫描目录：{scan_root}",
        f"处室名称：{department_name or '自动识别/多处室'}",
        f"识别处室数：{len(departments)}",
        f"识别处室：{';'.join(departments)}",
        f"识别文件数：{len(rows)}",
        f"需复核记录数：{len(review_rows)}",
        f"跳过文件数：{len(skipped)}",
        f"metadata.csv：{out_csv}",
        f"stage_dir：{stage_dir or '未启用'}",
        "",
        "说明：普通处室 material_type 只允许 7 类；非标准目录写入 topic。",
        "说明：material_type=待复核 或 year=unknown 的记录需要人工确认。",
    ]
    with open("scan_report.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(report))
        if review_rows:
            f.write("\n\n需复核记录：\n")
            for r in review_rows[:500]:
                f.write(f"{r['department']}\t{r['material_type']}\t{r['topic']}\t{r['year']}\t{r['source_path']}\n")
        if skipped:
            f.write("\n\n跳过文件：\n")
            for p, reason in skipped:
                f.write(f"{reason}\t{p}\n")
    print("\n".join(report))


if __name__ == "__main__":
    main()
