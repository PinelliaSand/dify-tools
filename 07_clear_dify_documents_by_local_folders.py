# -*- coding: utf-8 -*-
import argparse
import csv
import json
import os
import urllib.parse
import urllib.request
import urllib.error
from collections import defaultdict
from pathlib import Path


DEFAULT_SIBLING_DATA_DIRS = ["资料文件夹", "正式资料", "资料库", "B"]
EXCLUDED_DATASET_NAMES = {"公文格式知识库"}


def read_env(path):
    data = {}
    if not path.exists():
        return data
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def resolve_path(value, base_dir):
    value = os.path.expandvars(str(value or "").strip())
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def find_source_root(tool_dir, env, cli_root):
    if cli_root:
        root = resolve_path(cli_root, tool_dir)
        if root and root.exists():
            return root
        raise SystemExit(f"命令行传入的资料根目录不存在：{root}")

    source_root = resolve_path(env.get("SOURCE_ROOT", ""), tool_dir)
    if source_root and source_root.exists():
        return source_root

    data_dir_name = env.get("DATA_DIR_NAME", "").strip()
    if data_dir_name:
        candidate = (tool_dir.parent / data_dir_name).resolve()
        if candidate.exists():
            return candidate

    for name in DEFAULT_SIBLING_DATA_DIRS:
        candidate = (tool_dir.parent / name).resolve()
        if candidate.exists():
            return candidate
    raise SystemExit("没有找到资料根目录，请检查 .env 的 SOURCE_ROOT 或 DATA_DIR_NAME")


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def api_url(cfg, path, params=None):
    url = cfg["api_base"].rstrip("/") + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url


def request_json(cfg, method, path, payload=None, params=None, timeout=120):
    data = None
    headers = {"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(api_url(cfg, path, params), data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} HTTP {e.code}\n{body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"{method} {path} 连接失败：{e}") from e


def list_datasets(cfg):
    datasets = []
    page = 1
    while True:
        data = request_json(cfg, "GET", "/datasets", params={"page": page, "limit": 100}, timeout=120)
        items = data.get("data") or data.get("datasets") or []
        datasets.extend(items)
        if not data.get("has_more"):
            break
        page += 1
    return datasets


def list_documents(cfg, dataset_id):
    docs = []
    page = 1
    while True:
        data = request_json(cfg, "GET", f"/datasets/{dataset_id}/documents", params={"page": page, "limit": 100}, timeout=120)
        items = data.get("data") or []
        docs.extend(items)
        if not data.get("has_more"):
            break
        page += 1
    return docs


def delete_document(cfg, dataset_id, document_id):
    return request_json(cfg, "DELETE", f"/datasets/{dataset_id}/documents/{document_id}", timeout=120)


def write_csv(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def local_department_names(source_root):
    return sorted([
        p.name for p in source_root.iterdir()
        if p.is_dir() and p.name not in EXCLUDED_DATASET_NAMES and not p.name.lower().endswith("test")
    ])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=".env", help="环境文件，默认 .env")
    parser.add_argument("--config", default="", help="Dify 配置文件；默认读取 .env 的 CONFIG_FILE")
    parser.add_argument("--root", default="", help="临时指定资料根目录")
    parser.add_argument("--execute", action="store_true", help="真正删除；不加时只预览")
    args = parser.parse_args()

    tool_dir = Path(__file__).resolve().parent
    env = read_env(resolve_path(args.env, tool_dir) or (tool_dir / ".env"))
    source_root = find_source_root(tool_dir, env, args.root)
    config_file = args.config or env.get("CONFIG_FILE", "config.json")
    cfg = load_json(resolve_path(config_file, tool_dir))

    departments = local_department_names(source_root)
    if not departments:
        raise SystemExit(f"资料根目录下没有处室文件夹：{source_root}")

    datasets = list_datasets(cfg)
    by_name = defaultdict(list)
    for ds in datasets:
        by_name[(ds.get("name") or "").strip()].append(ds)

    preview_rows = []
    deleted_rows = []
    failed_rows = []
    unmatched = []
    duplicate = []

    for department in departments:
        matches = by_name.get(department, [])
        if not matches:
            unmatched.append({"department": department, "reason": "Dify 中没有同名知识库"})
            continue
        if len(matches) > 1:
            duplicate.append({"department": department, "reason": "Dify 中存在多个同名知识库"})
            continue

        dataset = matches[0]
        dataset_id = dataset["id"]
        docs = list_documents(cfg, dataset_id)
        preview_rows.append({
            "department": department,
            "dataset_id": dataset_id,
            "dataset_name": dataset.get("name", ""),
            "document_count": len(docs),
        })

        if not args.execute:
            continue

        for doc in docs:
            doc_id = doc.get("id", "")
            try:
                delete_document(cfg, dataset_id, doc_id)
                deleted_rows.append({
                    "department": department,
                    "dataset_id": dataset_id,
                    "dataset_name": dataset.get("name", ""),
                    "document_id": doc_id,
                    "document_name": doc.get("name", ""),
                })
            except Exception as e:
                failed_rows.append({
                    "department": department,
                    "dataset_id": dataset_id,
                    "dataset_name": dataset.get("name", ""),
                    "document_id": doc_id,
                    "document_name": doc.get("name", ""),
                    "error": str(e),
                })

    write_csv("clear_dify_preview.csv", preview_rows, ["department", "dataset_id", "dataset_name", "document_count"])
    write_csv("clear_dify_unmatched.csv", unmatched, ["department", "reason"])
    write_csv("clear_dify_duplicate.csv", duplicate, ["department", "reason"])
    write_csv("clear_dify_deleted.csv", deleted_rows, ["department", "dataset_id", "dataset_name", "document_id", "document_name"])
    write_csv("clear_dify_failed.csv", failed_rows, ["department", "dataset_id", "dataset_name", "document_id", "document_name", "error"])

    total_docs = sum(int(r["document_count"]) for r in preview_rows)
    mode = "执行删除" if args.execute else "只预览"
    report = [
        f"模式：{mode}",
        f"资料根目录：{source_root}",
        f"本地处室文件夹数：{len(departments)}",
        f"匹配 Dify 知识库数：{len(preview_rows)}",
        f"将处理/已处理文档数：{total_docs}",
        f"未匹配知识库数：{len(unmatched)}",
        f"重名知识库数：{len(duplicate)}",
        f"已删除文档数：{len(deleted_rows)}",
        f"删除失败数：{len(failed_rows)}",
        "预览清单：clear_dify_preview.csv",
        "删除清单：clear_dify_deleted.csv",
        "失败清单：clear_dify_failed.csv",
    ]
    Path("clear_dify_report.txt").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report))

    if duplicate or failed_rows:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
