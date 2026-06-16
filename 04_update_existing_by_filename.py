# -*- coding: utf-8 -*-
import argparse
import csv
import json
import time
import urllib.parse
import urllib.request
import urllib.error
from collections import Counter

DEFAULT_METADATA_FIELDS = [
    {"name": "department", "type": "string"},
    {"name": "material_type", "type": "string"},
    {"name": "year", "type": "number"},
]

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_resolved_dataset(cfg):
    if cfg.get("dataset_id"):
        return cfg
    try:
        with open("resolved_dataset.json", "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("dataset_id"):
            cfg["dataset_id"] = data["dataset_id"]
            cfg["dataset_name"] = data.get("dataset_name", "")
    except FileNotFoundError:
        pass
    return cfg

def read_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def write_csv(path, rows, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

def api_url(cfg, path, params=None):
    base = cfg["api_base"].rstrip("/")
    url = base + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    return url

def request_json(cfg, method, path, payload=None, params=None, timeout=300):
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

def metadata_fields(cfg):
    fields = cfg.get("metadata_fields") or DEFAULT_METADATA_FIELDS
    result = []
    for item in fields:
        if isinstance(item, str):
            result.append({"name": item, "type": "string"})
        elif item.get("name"):
            result.append({"name": item["name"], "type": item.get("type", "string")})
    return result

def get_metadata_fields(cfg):
    data = request_json(cfg, "GET", f"/datasets/{cfg['dataset_id']}/metadata")
    fields = data.get("doc_metadata") or data.get("data") or []
    return {x.get("name"): x for x in fields if x.get("name")}

def create_metadata_field(cfg, name, field_type="string"):
    return request_json(cfg, "POST", f"/datasets/{cfg['dataset_id']}/metadata", payload={"name": name, "type": field_type})

def ensure_metadata_fields(cfg):
    existing = get_metadata_fields(cfg)
    for field in metadata_fields(cfg):
        name = field["name"]
        if name not in existing:
            print(f"创建 metadata 字段：{name} ({field.get('type', 'string')})")
            create_metadata_field(cfg, name, field.get("type", "string"))
            time.sleep(0.2)
    return get_metadata_fields(cfg)

def convert_metadata_value(value, field_type):
    text = str(value or "").strip()
    if not text:
        return None, False
    if field_type == "number":
        if text.lower() == "unknown":
            return None, False
        try:
            if "." in text:
                return float(text), True
            return int(text), True
        except ValueError:
            return None, False
    return text, True

def list_documents(cfg):
    docs = []
    page = 1
    while True:
        data = request_json(cfg, "GET", f"/datasets/{cfg['dataset_id']}/documents", params={"page": page, "limit": 100})
        items = data.get("data") or []
        docs.extend(items)
        if not data.get("has_more"):
            break
        page += 1
    return docs

def update_metadata_batch(cfg, operations):
    return request_json(cfg, "POST", f"/datasets/{cfg['dataset_id']}/documents/metadata", payload={"operation_data": operations})

def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i+size]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    args = parser.parse_args()
    cfg = load_resolved_dataset(load_json(args.config))
    if not cfg.get("dataset_id"):
        raise SystemExit("config.json 里没有 dataset_id，也没有 resolved_dataset.json；请先运行 03 脚本或填写 dataset_id。")
    rows = read_csv(cfg.get("metadata_csv", "metadata.csv"))
    match_column = cfg.get("match_column", "upload_name")

    print("1. 检查 / 创建 metadata 字段")
    field_map = ensure_metadata_fields(cfg)

    print("2. 获取 Dify 文档列表")
    docs = list_documents(cfg)
    names = [d.get("name", "") for d in docs]
    dup = [name for name, c in Counter(names).items() if name and c > 1]
    if dup:
        print("Dify 中存在重名文档，不能安全按文件名匹配：")
        for name in dup[:50]:
            print(" -", name)
        raise SystemExit(1)

    name_to_doc = {d.get("name", ""): d for d in docs}
    operations = []
    unmatched = []
    configured_types = {f["name"]: f.get("type", "string") for f in metadata_fields(cfg)}
    for r in rows:
        name = r.get(match_column, "").strip()
        doc = name_to_doc.get(name)
        if not doc:
            unmatched.append(r)
            continue
        metadata_list = []
        for field_name, field_type in configured_types.items():
            field = field_map.get(field_name)
            if not field:
                continue
            value, ok = convert_metadata_value(r.get(field_name, ""), field_type)
            if ok:
                metadata_list.append({"id": field.get("id"), "name": field_name, "value": value})
        operations.append({"document_id": doc["id"], "metadata_list": metadata_list, "partial_update": True})

    if unmatched:
        write_csv("unmatched_documents.csv", unmatched, rows[0].keys())
        print(f"未匹配文件数：{len(unmatched)}，见 unmatched_documents.csv")

    print(f"准备更新 metadata 的文档数：{len(operations)}")
    results = []
    for batch in chunks(operations, int(cfg.get("metadata_batch_size", 50))):
        resp = update_metadata_batch(cfg, batch)
        results.append(resp)
        print(resp)
        time.sleep(0.3)
    with open("metadata_update_existing_result.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print("完成")

if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print("执行失败：")
        print(e)
        raise SystemExit(1)
