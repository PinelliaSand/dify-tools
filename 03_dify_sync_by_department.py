# -*- coding: utf-8 -*-
import argparse
import csv
import json
import mimetypes
import os
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

DEFAULT_METADATA_FIELDS = [
    {"name": "department", "type": "string"},
    {"name": "department_type", "type": "string"},
    {"name": "material_type", "type": "string"},
    {"name": "topic", "type": "string"},
    {"name": "year", "type": "number"},
    {"name": "doc_role", "type": "string"},
    {"name": "quality", "type": "string"},
    {"name": "source_path", "type": "string"},
    {"name": "source_key", "type": "string"},
    {"name": "file_hash", "type": "string"},
    {"name": "file_size", "type": "number"},
    {"name": "modified_time", "type": "string"},
    {"name": "keywords", "type": "string"},
    {"name": "original_file_name", "type": "string"},
    {"name": "upload_name", "type": "string"},
]


def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def read_csv(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fieldnames=None):
    if fieldnames is None:
        fieldnames = []
        for row in rows:
            for key in row.keys():
                if key not in fieldnames:
                    fieldnames.append(key)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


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

    def add_line(text):
        body.extend(text.encode("utf-8"))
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
    return cfg.get("metadata_fields") or DEFAULT_METADATA_FIELDS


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


def add_embedding_config(cfg, payload):
    embedding_model = cfg.get("embedding_model") or cfg.get("embedding_model_required")
    embedding_provider = cfg.get("embedding_model_provider")
    if embedding_model:
        payload["embedding_model"] = embedding_model
    if embedding_provider:
        payload["embedding_model_provider"] = embedding_provider
    return payload


def create_dataset(cfg, dataset_name):
    payload = {
        "name": dataset_name,
        "description": cfg.get("dataset_description", "由离线批量同步脚本自动创建"),
        "permission": cfg.get("dataset_permission", "all_team_members"),
        "provider": cfg.get("dataset_provider", "vendor"),
        "indexing_technique": cfg.get("indexing_technique", "high_quality"),
    }
    add_embedding_config(cfg, payload)
    resp = request_json(cfg, "POST", "/datasets", payload=payload, timeout=120)
    dataset_id = extract_dataset_id(resp)
    if not dataset_id:
        raise RuntimeError("创建知识库成功响应中未找到 dataset_id：" + json.dumps(resp, ensure_ascii=False)[:1000])
    return {"id": dataset_id, "name": dataset_name, **payload}


def update_dataset_config(cfg, dataset):
    dataset_id = dataset["id"]
    dataset_name = dataset["name"]
    payload = {
        "name": dataset_name,
        "description": dataset.get("description") or cfg.get("dataset_description", "由离线批量同步脚本自动创建"),
        "permission": cfg.get("dataset_permission", dataset.get("permission") or "all_team_members"),
        "indexing_technique": cfg.get("indexing_technique", "high_quality"),
    }
    add_embedding_config(cfg, payload)
    return request_json(cfg, "PATCH", f"/datasets/{dataset_id}", payload=payload, timeout=120)


def extract_dataset_id(resp):
    if isinstance(resp, dict):
        if resp.get("id"):
            return resp["id"]
        if isinstance(resp.get("data"), dict) and resp["data"].get("id"):
            return resp["data"]["id"]
        if isinstance(resp.get("dataset"), dict) and resp["dataset"].get("id"):
            return resp["dataset"]["id"]
    return ""


def resolve_dataset(cfg, dataset_by_name, department):
    suffix = cfg.get("dataset_name_suffix", "")
    dataset_name = department + suffix
    matches = dataset_by_name.get(dataset_name, [])
    if len(matches) > 1:
        raise RuntimeError(f"Dify 中存在多个同名知识库：{dataset_name}，请人工处理")
    if matches:
        dataset = matches[0]
        return dataset, False
    if not cfg.get("auto_create_dataset", True):
        raise RuntimeError(f"未找到知识库：{dataset_name}，且 auto_create_dataset=false")
    return create_dataset(cfg, dataset_name), True


def verify_dataset_model(cfg, dataset):
    required_indexing = cfg.get("indexing_technique", "high_quality")
    required_model = cfg.get("embedding_model_required") or cfg.get("embedding_model")
    indexing = dataset.get("indexing_technique")
    model = dataset.get("embedding_model")
    available = dataset.get("embedding_available")

    if indexing and indexing != required_indexing:
        raise RuntimeError(f"知识库 {dataset.get('name')} indexing_technique={indexing}，要求 {required_indexing}")
    if required_model and model and model != required_model:
        raise RuntimeError(f"知识库 {dataset.get('name')} embedding_model={model}，要求 {required_model}")
    if available is False:
        raise RuntimeError(f"知识库 {dataset.get('name')} embedding 不可用，请先启用 {required_model or '目标 embedding 模型'}")


def get_metadata_fields(cfg, dataset_id):
    data = request_json(cfg, "GET", f"/datasets/{dataset_id}/metadata", timeout=120)
    fields = data.get("doc_metadata") or data.get("data") or []
    return {x.get("name"): x for x in fields if isinstance(x, dict) and x.get("name")}


def create_metadata_field(cfg, dataset_id, name, field_type):
    return request_json(cfg, "POST", f"/datasets/{dataset_id}/metadata", payload={"name": name, "type": field_type}, timeout=120)


def ensure_metadata_fields(cfg, dataset_id):
    existing = get_metadata_fields(cfg, dataset_id)
    for field in metadata_fields(cfg):
        name = field["name"]
        field_type = field.get("type", "string")
        if name not in existing:
            print(f"创建 metadata 字段：{name} ({field_type})")
            create_metadata_field(cfg, dataset_id, name, field_type)
            time.sleep(0.2)
    return get_metadata_fields(cfg, dataset_id)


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


def metadata_value(doc, name):
    for item in doc.get("doc_metadata") or []:
        if item.get("name") == name:
            return str(item.get("value", "") or "")
    return ""


def build_remote_map(docs, department):
    remote_map = {}
    duplicates = []
    for doc in docs:
        source_key = metadata_value(doc, "source_key")
        if not source_key:
            continue
        if source_key in remote_map:
            duplicates.append(source_key)
            continue
        remote_map[source_key] = doc
    if duplicates:
        raise RuntimeError(f"知识库 {department} 中存在重复 source_key：{';'.join(sorted(set(duplicates)))}")
    return remote_map


def delete_document(cfg, dataset_id, document_id):
    return request_json(cfg, "DELETE", f"/datasets/{dataset_id}/documents/{document_id}", timeout=120)


def create_document_by_file(cfg, dataset_id, row):
    data = {
        "indexing_technique": cfg.get("indexing_technique", "high_quality"),
        "process_rule": {"mode": cfg.get("process_rule_mode", "automatic")},
    }
    add_embedding_config(cfg, data)
    fields = {"data": json.dumps(data, ensure_ascii=False)}
    file_path = row.get("staged_file_path") or row.get("file_path")
    return post_multipart(cfg, f"/datasets/{dataset_id}/document/create-by-file", fields, [("file", file_path, row["upload_name"])])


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
            return data.get("document_id") or data.get("id") or (data.get("document") or {}).get("id") or ""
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


def build_metadata_operation(row, document_id, field_map, cfg):
    metadata_list = []
    field_types = {f["name"]: f.get("type", "string") for f in metadata_fields(cfg)}
    for name, field_type in field_types.items():
        field = field_map.get(name)
        if not field:
            continue
        value, ok = convert_metadata_value(row.get(name, ""), field_type)
        if ok:
            metadata_list.append({"id": field.get("id"), "name": name, "value": value})
    return {"document_id": document_id, "metadata_list": metadata_list, "partial_update": True}


def update_metadata_batch(cfg, dataset_id, operations):
    return request_json(cfg, "POST", f"/datasets/{dataset_id}/documents/metadata", payload={"operation_data": operations}, timeout=300)


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def wait_indexing(cfg, dataset_id, batches):
    pending = {b for b in batches if b}
    completed = 0
    if not pending:
        return completed
    deadline = time.time() + int(cfg.get("poll_timeout_seconds", 3600))
    interval = int(cfg.get("poll_interval_seconds", 5))
    while pending and time.time() < deadline:
        done = set()
        for batch in list(pending):
            try:
                data = request_json(cfg, "GET", f"/datasets/{dataset_id}/documents/{batch}/indexing-status", timeout=120)
                items = data.get("data") if isinstance(data, dict) else None
                if isinstance(items, list):
                    statuses = [x.get("indexing_status") or x.get("status") for x in items]
                else:
                    statuses = [data.get("indexing_status") or data.get("status")] if isinstance(data, dict) else []
                statuses = [s for s in statuses if s]
                if statuses and all(s in {"completed", "error", "paused"} for s in statuses):
                    completed += sum(1 for s in statuses if s == "completed")
                    done.add(batch)
            except Exception as e:
                print(f"查询 batch {batch} 失败：{e}")
        pending -= done
        if pending:
            time.sleep(interval)
    return completed


def group_by_department(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row.get("department", "").strip()].append(row)
    return dict(groups)


def row_file_exists(row):
    path = row.get("staged_file_path") or row.get("file_path")
    return bool(path and os.path.exists(path))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, help="config.json")
    parser.add_argument("--csv", default="", help="metadata.csv；不填则使用 config.metadata_csv")
    parser.add_argument("--sync-delete", action="store_true", help="删除 Dify 中 source_key 存在但本地已不存在的文档")
    args = parser.parse_args()

    cfg = load_json(args.config)
    metadata_csv = args.csv or cfg.get("metadata_csv", "metadata.csv")
    rows = read_csv(metadata_csv)
    if not rows:
        raise SystemExit("metadata.csv 为空")

    sync_delete = bool(args.sync_delete or cfg.get("sync_delete", False))
    dataset_by_name = defaultdict(list)
    for dataset in list_datasets(cfg):
        dataset_by_name[dataset.get("name", "")].append(dataset)

    created_datasets = []
    reused_datasets = []
    uploaded_documents = []
    updated_documents = []
    skipped_documents = []
    deleted_documents = []
    failed_documents = []
    sync_manifest = []
    metadata_success_count = 0
    indexing_completed_count = 0

    groups = group_by_department(rows)
    for department, dept_rows in sorted(groups.items()):
        if not department:
            for row in dept_rows:
                failed_documents.append({**row, "error": "department 为空"})
            continue
        print(f"\n处理处室：{department}")
        try:
            dataset, created = resolve_dataset(cfg, dataset_by_name, department)
            dataset_id = dataset["id"]
            cfg_for_dataset = dict(cfg)
            cfg_for_dataset["dataset_id"] = dataset_id
            if not created and cfg.get("sync_dataset_config_on_run", True):
                update_dataset_config(cfg_for_dataset, dataset)
                dataset["indexing_technique"] = cfg.get("indexing_technique", dataset.get("indexing_technique"))
                dataset["embedding_model"] = cfg.get("embedding_model_required") or cfg.get("embedding_model") or dataset.get("embedding_model")
            verify_dataset_model(cfg_for_dataset, dataset)
            field_map = ensure_metadata_fields(cfg_for_dataset, dataset_id)
            docs = list_documents(cfg_for_dataset, dataset_id)
            remote_map = build_remote_map(docs, department)
            dataset_row = {"department": department, "dataset_id": dataset_id, "dataset_name": dataset["name"]}
            if created:
                created_datasets.append(dataset_row)
                dataset_by_name[dataset["name"]].append(dataset)
            else:
                reused_datasets.append(dataset_row)
        except Exception as e:
            for row in dept_rows:
                failed_documents.append({**row, "error": str(e)})
            print(f"处室失败：{department}\n{e}")
            continue

        local_keys = {r.get("source_key") for r in dept_rows if r.get("source_key")}
        operations = []
        batches = []

        for row in dept_rows:
            base = {**row, "dataset_id": dataset_id, "dataset_name": dataset["name"]}
            try:
                if row.get("material_type") == "待复核":
                    raise RuntimeError("material_type=待复核，请先人工处理 metadata_review_required.csv")
                if not row_file_exists(row):
                    raise RuntimeError("本地文件不存在：" + (row.get("staged_file_path") or row.get("file_path") or ""))

                remote_doc = remote_map.get(row.get("source_key"))
                if remote_doc:
                    remote_hash = metadata_value(remote_doc, "file_hash")
                    if remote_hash == row.get("file_hash"):
                        doc_id = remote_doc["id"]
                        skipped_documents.append({**base, "document_id": doc_id, "reason": "file_hash 未变化"})
                    else:
                        delete_document(cfg_for_dataset, dataset_id, remote_doc["id"])
                        resp = create_document_by_file(cfg_for_dataset, dataset_id, row)
                        doc_id = extract_document_id(resp)
                        batch = extract_batch(resp)
                        if not doc_id:
                            raise RuntimeError("上传响应中未找到 document_id：" + json.dumps(resp, ensure_ascii=False)[:1000])
                        updated_documents.append({**base, "old_document_id": remote_doc["id"], "document_id": doc_id, "batch": batch})
                        if batch:
                            batches.append(batch)
                else:
                    resp = create_document_by_file(cfg_for_dataset, dataset_id, row)
                    doc_id = extract_document_id(resp)
                    batch = extract_batch(resp)
                    if not doc_id:
                        raise RuntimeError("上传响应中未找到 document_id：" + json.dumps(resp, ensure_ascii=False)[:1000])
                    uploaded_documents.append({**base, "document_id": doc_id, "batch": batch})
                    if batch:
                        batches.append(batch)

                operations.append(build_metadata_operation(row, doc_id, field_map, cfg_for_dataset))
                sync_manifest.append({**base, "document_id": doc_id, "status": "synced"})
            except Exception as e:
                failed_documents.append({**base, "error": str(e)})
                sync_manifest.append({**base, "status": "failed", "error": str(e)})
                print(f"文件失败：{row.get('source_path')}\n{e}")

        if sync_delete:
            for source_key, doc in remote_map.items():
                if source_key in local_keys:
                    continue
                try:
                    delete_document(cfg_for_dataset, dataset_id, doc["id"])
                    deleted_documents.append({"department": department, "dataset_id": dataset_id, "document_id": doc["id"], "source_key": source_key, "name": doc.get("name", "")})
                except Exception as e:
                    failed_documents.append({"department": department, "dataset_id": dataset_id, "document_id": doc.get("id", ""), "source_key": source_key, "error": str(e)})

        for batch_ops in chunks([op for op in operations if op["metadata_list"]], int(cfg.get("metadata_batch_size", 50))):
            update_metadata_batch(cfg_for_dataset, dataset_id, batch_ops)
            metadata_success_count += len(batch_ops)
            time.sleep(0.2)

        if cfg.get("wait_indexing", True):
            indexing_completed_count += wait_indexing(cfg_for_dataset, dataset_id, batches)

    write_csv("sync_manifest.csv", sync_manifest)
    write_csv("created_datasets.csv", created_datasets)
    write_csv("reused_datasets.csv", reused_datasets)
    write_csv("uploaded_documents.csv", uploaded_documents)
    write_csv("updated_documents.csv", updated_documents)
    write_csv("skipped_documents.csv", skipped_documents)
    write_csv("deleted_documents.csv", deleted_documents)
    write_csv("failed_documents.csv", failed_documents)

    report = [
        f"metadata_csv：{Path(metadata_csv).resolve()}",
        f"扫描文件数：{len(rows)}",
        f"识别处室数：{len(groups)}",
        f"处室：{';'.join(sorted(groups.keys()))}",
        f"创建知识库数：{len(created_datasets)}",
        f"复用知识库数：{len(reused_datasets)}",
        f"新增文件数：{len(uploaded_documents)}",
        f"跳过文件数：{len(skipped_documents)}",
        f"更新文件数：{len(updated_documents)}",
        f"删除文件数：{len(deleted_documents)}",
        f"失败文件数：{len(failed_documents)}",
        f"metadata 写入成功数量：{metadata_success_count}",
        f"索引 completed 数量：{indexing_completed_count}",
    ]
    with open("sync_report.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(report))
    print("\n".join(report))
    if failed_documents:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print("执行失败：")
        print(e)
        raise SystemExit(1)
