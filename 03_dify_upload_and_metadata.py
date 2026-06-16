# -*- coding: utf-8 -*-
import argparse
import csv
import json
import mimetypes
import os
import time
import uuid
import urllib.parse
import urllib.request
import urllib.error
from pathlib import Path

DEFAULT_METADATA_FIELDS = [
    {"name": "department", "type": "string"},
    {"name": "material_type", "type": "string"},
    {"name": "year", "type": "number"},
]


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames=None):
    if fieldnames is None:
        keys = []
        for row in rows:
            for key in row.keys():
                if key not in keys:
                    keys.append(key)
        fieldnames = keys
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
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
    except urllib.error.URLError as e:
        raise RuntimeError(f"{method} {path} 连接失败：{e}") from e


def multipart_encode(fields, files):
    boundary = "----DifyBoundary" + uuid.uuid4().hex
    body = bytearray()

    def add_line(s):
        body.extend(s.encode("utf-8"))
        body.extend(b"\r\n")

    for name, value in fields.items():
        add_line(f"--{boundary}")
        add_line(f'Content-Disposition: form-data; name="{name}"')
        add_line("")
        body.extend(value.encode("utf-8") if isinstance(value, str) else value)
        body.extend(b"\r\n")
    for field_name, file_path, upload_name in files:
        content_type = mimetypes.guess_type(upload_name)[0] or "application/octet-stream"
        add_line(f"--{boundary}")
        add_line(f'Content-Disposition: form-data; name="{field_name}"; filename="{upload_name}"')
        add_line(f"Content-Type: {content_type}")
        add_line("")
        with open(file_path, "rb") as f:
            body.extend(f.read())
        body.extend(b"\r\n")
    add_line(f"--{boundary}--")
    return bytes(body), boundary


def post_multipart(cfg, path, fields, files, timeout=600):
    body, boundary = multipart_encode(fields, files)
    headers = {
        "Authorization": f"Bearer {cfg['api_key']}",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "Content-Length": str(len(body)),
    }
    req = urllib.request.Request(api_url(cfg, path), data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"POST {path} HTTP {e.code}\n{body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"POST {path} 连接失败：{e}") from e


def metadata_fields(cfg):
    fields = cfg.get("metadata_fields") or DEFAULT_METADATA_FIELDS
    result = []
    for item in fields:
        if isinstance(item, str):
            result.append({"name": item, "type": "string"})
        elif item.get("name"):
            result.append({"name": item["name"], "type": item.get("type", "string")})
    return result


def list_datasets(cfg):
    datasets = []
    page = 1
    while True:
        data = request_json(cfg, "GET", "/datasets", params={"page": page, "limit": 100}, timeout=120)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            items = data.get("datasets") if isinstance(data, dict) else []
        datasets.extend(items or [])
        has_more = bool(data.get("has_more")) if isinstance(data, dict) else False
        if not has_more:
            break
        page += 1
    return datasets


def dataset_id_from_response(resp):
    if isinstance(resp, dict):
        if resp.get("id"):
            return resp["id"]
        if isinstance(resp.get("data"), dict) and resp["data"].get("id"):
            return resp["data"]["id"]
        if isinstance(resp.get("dataset"), dict) and resp["dataset"].get("id"):
            return resp["dataset"]["id"]
    return ""


def create_dataset(cfg, name):
    payload = {
        "name": name,
        "description": cfg.get("dataset_description", "由离线批量导入脚本自动创建"),
        "permission": cfg.get("dataset_permission", "only_me"),
        "provider": cfg.get("dataset_provider", "vendor"),
        "indexing_technique": cfg.get("indexing_technique", "high_quality"),
    }
    add_embedding_config(cfg, payload)
    try:
        return request_json(cfg, "POST", "/datasets", payload=payload, timeout=120)
    except RuntimeError as first_error:
        fallback = {
            "name": name,
            "description": payload["description"],
            "permission": payload["permission"],
        }
        try:
            return request_json(cfg, "POST", "/datasets", payload=fallback, timeout=120)
        except RuntimeError:
            raise first_error


def add_embedding_config(cfg, payload):
    embedding_model = str(cfg.get("embedding_model", "")).strip()
    embedding_provider = str(cfg.get("embedding_model_provider", "")).strip()
    if embedding_model:
        payload["embedding_model"] = embedding_model
    if embedding_provider:
        payload["embedding_model_provider"] = embedding_provider
    return payload


def update_dataset_config(cfg, dataset_name):
    payload = {
        "name": dataset_name,
        "description": cfg.get("dataset_description", "由离线批量导入脚本自动创建"),
        "permission": cfg.get("dataset_permission", "only_me"),
        "indexing_technique": cfg.get("indexing_technique", "high_quality"),
    }
    add_embedding_config(cfg, payload)
    if not cfg.get("sync_dataset_config_on_run", True):
        return None
    return request_json(cfg, "PATCH", f"/datasets/{cfg['dataset_id']}", payload=payload, timeout=120)


def infer_dataset_name(cfg, rows):
    explicit = str(cfg.get("dataset_name", "")).strip()
    if explicit:
        return explicit
    departments = sorted({r.get("department", "").strip() for r in rows if r.get("department", "").strip()})
    departments = [d for d in departments if d != "待复核"]
    if len(departments) != 1:
        raise SystemExit("无法自动确定知识库名称：metadata.csv 中 department 不是唯一值，请在 config.json 填 dataset_name 或按处室分别运行。")
    return departments[0] + str(cfg.get("dataset_name_suffix", "test"))


def resolve_dataset(cfg, rows):
    if str(cfg.get("dataset_id", "")).strip():
        return cfg["dataset_id"], str(cfg.get("dataset_name", "")).strip()

    dataset_name = infer_dataset_name(cfg, rows)
    datasets = list_datasets(cfg)
    for ds in datasets:
        if ds.get("name") == dataset_name:
            dataset_id = ds.get("id", "")
            if not dataset_id:
                break
            print(f"使用已存在知识库：{dataset_name} ({dataset_id})")
            return dataset_id, dataset_name

    if not cfg.get("auto_create_dataset", True):
        raise SystemExit(f"未找到知识库：{dataset_name}，且 auto_create_dataset=false")

    print(f"创建知识库：{dataset_name}")
    resp = create_dataset(cfg, dataset_name)
    dataset_id = dataset_id_from_response(resp)
    if not dataset_id:
        raise RuntimeError("创建知识库成功响应中未找到 dataset_id：" + json.dumps(resp, ensure_ascii=False)[:1000])
    print(f"已创建知识库：{dataset_name} ({dataset_id})")
    return dataset_id, dataset_name


def get_metadata_fields(cfg):
    data = request_json(cfg, "GET", f"/datasets/{cfg['dataset_id']}/metadata", timeout=120)
    fields = data.get("doc_metadata") if isinstance(data, dict) else None
    if fields is None and isinstance(data, dict):
        fields = data.get("data")
    if not isinstance(fields, list):
        fields = []
    return {x.get("name"): x for x in fields if isinstance(x, dict) and x.get("name")}


def create_metadata_field(cfg, name, field_type="string"):
    return request_json(cfg, "POST", f"/datasets/{cfg['dataset_id']}/metadata", payload={"name": name, "type": field_type}, timeout=120)


def ensure_metadata_fields(cfg):
    existing = get_metadata_fields(cfg)
    for field in metadata_fields(cfg):
        name = field["name"]
        field_type = field.get("type", "string")
        if name not in existing:
            print(f"创建 metadata 字段：{name} ({field_type})")
            create_metadata_field(cfg, name, field_type)
            time.sleep(0.2)
    return get_metadata_fields(cfg)


def create_document_by_file(cfg, file_path, upload_name, indexing_technique=None):
    data = {
        "indexing_technique": indexing_technique or cfg.get("indexing_technique", "high_quality"),
        "process_rule": {"mode": cfg.get("process_rule_mode", "automatic")},
    }
    add_embedding_config(cfg, data)
    fields = {"data": json.dumps(data, ensure_ascii=False)}
    files = [("file", file_path, upload_name)]
    return post_multipart(cfg, f"/datasets/{cfg['dataset_id']}/document/create-by-file", fields, files)


def extract_document_id(resp):
    if isinstance(resp, dict):
        if isinstance(resp.get("document"), dict) and resp["document"].get("id"):
            return resp["document"]["id"]
        if resp.get("document_id"):
            return resp["document_id"]
        if resp.get("id"):
            return resp["id"]
        if isinstance(resp.get("data"), dict):
            data = resp["data"]
            if data.get("document_id"):
                return data["document_id"]
            if data.get("id"):
                return data["id"]
            if isinstance(data.get("document"), dict) and data["document"].get("id"):
                return data["document"]["id"]
    return ""


def extract_batch(resp):
    if isinstance(resp, dict):
        if resp.get("batch"):
            return resp["batch"]
        if resp.get("batch_id"):
            return resp["batch_id"]
        if isinstance(resp.get("data"), dict):
            return resp["data"].get("batch") or resp["data"].get("batch_id") or ""
    return ""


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


def build_metadata_operation(row, doc_id, field_map, cfg):
    metadata_list = []
    configured_types = {f["name"]: f.get("type", "string") for f in metadata_fields(cfg)}
    for name, field_type in configured_types.items():
        field = field_map.get(name)
        if not field:
            continue
        value, ok = convert_metadata_value(row.get(name, ""), field_type)
        if not ok:
            continue
        metadata_list.append({"id": field.get("id"), "name": name, "value": value})
    return {"document_id": doc_id, "metadata_list": metadata_list, "partial_update": True}


def update_metadata_batch(cfg, operations):
    return request_json(cfg, "POST", f"/datasets/{cfg['dataset_id']}/documents/metadata", payload={"operation_data": operations}, timeout=300)


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def wait_indexing(cfg, batches):
    timeout = int(cfg.get("poll_timeout_seconds", 3600))
    interval = int(cfg.get("poll_interval_seconds", 5))
    deadline = time.time() + timeout
    pending = {b for b in batches if b}
    if not pending:
        return
    print(f"等待索引完成，batch 数：{len(pending)}")
    while pending and time.time() < deadline:
        done = set()
        for batch in list(pending):
            try:
                data = request_json(cfg, "GET", f"/datasets/{cfg['dataset_id']}/documents/{batch}/indexing-status", timeout=120)
                items = data.get("data") if isinstance(data, dict) else None
                if isinstance(items, list):
                    statuses = [x.get("indexing_status") or x.get("status") for x in items]
                elif isinstance(data, dict):
                    statuses = [data.get("indexing_status") or data.get("status")]
                else:
                    statuses = []
                statuses = [s for s in statuses if s]
                if statuses and all(s in {"completed", "error", "paused"} for s in statuses):
                    print(f"batch {batch} 状态：{statuses}")
                    done.add(batch)
                else:
                    print(f"batch {batch} 状态：{statuses or '未知'}")
            except Exception as e:
                print(f"查询 batch {batch} 失败：{e}")
        pending -= done
        if pending:
            time.sleep(interval)
    if pending:
        print("以下 batch 等待超时，可稍后手动检查：")
        for b in sorted(pending):
            print(" -", b)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, help="config.json")
    args = parser.parse_args()
    cfg = load_json(args.config)
    rows = read_csv(cfg.get("metadata_csv", "metadata.csv"))
    if not rows:
        raise SystemExit("metadata.csv 为空")

    dataset_id, dataset_name = resolve_dataset(cfg, rows)
    cfg["dataset_id"] = dataset_id
    if dataset_name:
        cfg["dataset_name"] = dataset_name
    with open("resolved_dataset.json", "w", encoding="utf-8") as f:
        json.dump({"dataset_id": dataset_id, "dataset_name": dataset_name}, f, ensure_ascii=False, indent=2)

    file_col = cfg.get("upload_file_column", "staged_file_path")

    print("1. 检查 / 创建 metadata 字段")
    if dataset_name:
        print("同步知识库索引模型配置")
        update_dataset_config(cfg, dataset_name)
    field_map = ensure_metadata_fields(cfg)

    print("2. 上传文件")
    manifest_rows = []
    failed_rows = []
    batches = []
    existing_upload_names = set()
    manifest_path = Path("upload_manifest.csv")
    if manifest_path.exists() and cfg.get("skip_existing_by_upload_name", True):
        old = read_csv(manifest_path)
        for r in old:
            same_dataset = not r.get("dataset_id") or r.get("dataset_id") == dataset_id
            if same_dataset and r.get("upload_name") and r.get("document_id"):
                existing_upload_names.add(r["upload_name"])
                manifest_rows.append(r)

    for i, row in enumerate(rows, start=1):
        upload_name = row.get("upload_name", "").strip()
        file_path = row.get(file_col, "").strip() or row.get("file_path", "").strip()
        if upload_name in existing_upload_names:
            print(f"[{i}/{len(rows)}] 已存在，跳过上传：{upload_name}")
            continue
        if not file_path or not os.path.exists(file_path):
            row2 = dict(row)
            row2["error"] = f"文件不存在：{file_path}"
            failed_rows.append(row2)
            print(f"[{i}/{len(rows)}] 文件不存在：{file_path}")
            continue
        try:
            print(f"[{i}/{len(rows)}] 上传：{upload_name}")
            try:
                resp = create_document_by_file(cfg, file_path, upload_name)
            except RuntimeError as upload_error:
                can_fallback = (
                    cfg.get("fallback_to_economy_when_model_disabled", True)
                    and cfg.get("indexing_technique", "high_quality") == "high_quality"
                    and "is disabled" in str(upload_error)
                )
                if not can_fallback:
                    raise
                print("高质量索引模型不可用，自动改用 economy 重新上传")
                resp = create_document_by_file(cfg, file_path, upload_name, indexing_technique="economy")
            doc_id = extract_document_id(resp)
            batch = extract_batch(resp)
            if not doc_id:
                raise RuntimeError("响应中未找到 document_id：" + json.dumps(resp, ensure_ascii=False)[:1000])
            m = dict(row)
            m["dataset_id"] = dataset_id
            m["dataset_name"] = dataset_name
            m["document_id"] = doc_id
            m["batch"] = batch
            m["upload_response"] = json.dumps(resp, ensure_ascii=False)
            manifest_rows.append(m)
            if batch:
                batches.append(batch)
            write_csv("upload_manifest.csv", manifest_rows)
        except Exception as e:
            row2 = dict(row)
            row2["error"] = str(e)
            failed_rows.append(row2)
            print(f"上传失败：{upload_name}\n{e}")

    if failed_rows:
        write_csv("failed_uploads.csv", failed_rows)
        print(f"上传失败 {len(failed_rows)} 个，见 failed_uploads.csv")
    else:
        old_failed = Path("failed_uploads.csv")
        if old_failed.exists():
            old_failed.unlink()

    print("3. 批量写入 metadata")
    operations = []
    for r in manifest_rows:
        doc_id = r.get("document_id", "").strip()
        if doc_id:
            op = build_metadata_operation(r, doc_id, field_map, cfg)
            if op["metadata_list"]:
                operations.append(op)
    results = []
    for batch_ops in chunks(operations, int(cfg.get("metadata_batch_size", 50))):
        resp = update_metadata_batch(cfg, batch_ops)
        results.append(resp)
        print(resp)
        time.sleep(0.3)
    with open("metadata_update_result.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    if cfg.get("wait_indexing", True):
        wait_indexing(cfg, batches)
    print("完成")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print("执行失败：")
        print(e)
        raise SystemExit(1)
