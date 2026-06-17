# -*- coding: utf-8 -*-
import argparse
import csv
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path


NORMAL_TYPES = ["政策文件", "法律法规", "讲话稿", "工作总结", "工作进展材料", "典型案例", "调研报告"]
OFFICE_TYPES = ["收文", "发文"]
EXCLUDED_DATASET_NAMES = {"公文格式知识库"}


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def api_url(cfg, path, params=None):
    url = cfg["api_base"].rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url


def request_json(cfg, path, params=None, timeout=120):
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    req = urllib.request.Request(api_url(cfg, path, params), headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        return json.loads(body) if body else {}


def list_datasets(cfg):
    datasets = []
    page = 1
    while True:
        data = request_json(cfg, "/datasets", params={"page": page, "limit": 100})
        items = data.get("data") or data.get("datasets") or []
        datasets.extend(items)
        if not data.get("has_more"):
            break
        page += 1
    return datasets


def safe_filename(text):
    text = str(text or "").strip()
    text = re.sub(r'[\\/:*?"<>|]+', "_", text)
    text = re.sub(r"\s+", "_", text)
    return text[:90] if len(text) > 90 else text


def write_text(path, title, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = [title, "", *lines, ""]
    path.write_text("\n".join(content), encoding="utf-8")


def ordinary_samples(root, department):
    dept_dir = root / department
    stem = safe_filename(department)
    samples = [
        (dept_dir / "2023年" / "政策文件" / f"2023_{stem}_惠农政策文件.txt", "政策文件样例"),
        (dept_dir / "法律法规" / "2024年" / f"2024_{stem}_法规摘要.md", "法律法规样例"),
        (dept_dir / "2025年" / "讲话稿" / f"2025_{stem}_会议讲话稿.txt", "讲话稿样例"),
        (dept_dir / "工作总结" / f"2024_{stem}_年度工作总结.txt", "工作总结样例"),
        (dept_dir / "工作进展材料" / "2025年" / f"2025_{stem}_一季度进展.txt", "工作进展材料样例"),
        (dept_dir / "2024年" / "典型案例" / f"2024_{stem}_典型案例.txt", "典型案例样例"),
        (dept_dir / "调研报告" / "2023年" / f"2023_{stem}_调研报告.md", "调研报告样例"),
        (dept_dir / "2024年" / "工作进展材料" / "财务报表" / f"2024_{stem}_财务报表进展说明.csv", "topic 样例"),
        (dept_dir / "2025年" / "预算公开" / f"2025_{stem}_预算公开说明.txt", "待复核样例"),
        (dept_dir / "无年份目录" / f"{stem}_临时说明.txt", "unknown 年份样例"),
    ]
    for path, label in samples:
        write_text(
            path,
            f"{department} - {label}",
            [
                f"处室：{department}",
                f"样例类型：{label}",
                "用途：测试扫描、分类、topic、source_key、file_hash 和 Dify 增量同步。",
            ],
        )
    return len(samples)


def office_samples(root):
    department = "总办公室"
    dept_dir = root / department
    samples = [
        (dept_dir / "2024年" / "收文" / "2024_总办公室_收文通知.txt", "收文样例"),
        (dept_dir / "发文" / "2025年" / "2025_总办公室_发文函.txt", "发文样例"),
        (dept_dir / "2023年" / "收文" / "2023_总办公室_上级来文办理说明.md", "收文样例"),
        (dept_dir / "内部材料" / "总办公室_内部说明.txt", "待复核样例"),
    ]
    for path, label in samples:
        write_text(
            path,
            f"{department} - {label}",
            [
                f"处室：{department}",
                f"样例类型：{label}",
                "用途：测试总办公室只识别收文、发文。",
            ],
        )
    return len(samples)


def choose_departments(datasets, include_test, include_extra):
    departments = []
    skipped = []
    seen = set()
    for ds in datasets:
        name = (ds.get("name") or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        if not include_test and name.lower().endswith("test"):
            skipped.append((name, "旧测试知识库"))
            continue
        if not include_extra and name in EXCLUDED_DATASET_NAMES:
            skipped.append((name, "非处室知识库"))
            continue
        departments.append({"department": name, "dataset_id": ds.get("id", "")})
    return departments, skipped


def write_summary(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json", help="Dify 配置文件")
    parser.add_argument("--out-root", default="", help="模拟资料库输出目录")
    parser.add_argument("--include-test-datasets", action="store_true", help="包含名称以 test 结尾的旧测试知识库")
    parser.add_argument("--include-extra-knowledge-bases", action="store_true", help="包含非处室类知识库，例如公文格式知识库")
    args = parser.parse_args()

    tool_dir = Path(__file__).resolve().parent
    cfg = load_json(tool_dir / args.config)
    out_root = Path(args.out_root).resolve() if args.out_root else (tool_dir.parent / "资料文件夹")
    out_root.mkdir(parents=True, exist_ok=True)

    datasets = list_datasets(cfg)
    departments, skipped = choose_departments(datasets, args.include_test_datasets, args.include_extra_knowledge_bases)
    if not departments:
        raise SystemExit("没有从 Dify 读取到可生成的处室知识库")

    summary_rows = []
    total_files = 0
    for item in departments:
        department = item["department"]
        if department == "总办公室":
            files_created = office_samples(out_root)
            department_type = "总办公室"
        else:
            files_created = ordinary_samples(out_root, department)
            department_type = "普通处室"
        total_files += files_created
        summary_rows.append({
            "department": department,
            "department_type": department_type,
            "dataset_id": item["dataset_id"],
            "mock_files": files_created,
        })

    write_summary(tool_dir / "mock_departments.csv", summary_rows, ["department", "department_type", "dataset_id", "mock_files"])
    write_summary(tool_dir / "mock_skipped_datasets.csv", [{"dataset": n, "reason": r} for n, r in skipped], ["dataset", "reason"])

    print(f"模拟资料库：{out_root}")
    print(f"生成处室数：{len(summary_rows)}")
    print(f"生成文件数：{total_files}")
    if skipped:
        print("已跳过：" + "；".join([f"{n}({r})" for n, r in skipped]))
    print(f"处室清单：{tool_dir / 'mock_departments.csv'}")


if __name__ == "__main__":
    main()
