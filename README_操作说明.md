# Dify 多处室离线批量同步工具

正式版流程：

```powershell
python 01_scan_metadata.py --root "D:\正式资料" --out metadata.csv --stage-dir upload_ready
python 02_validate_metadata.py --csv metadata.csv
python 05_prepare_sync_csv.py --csv metadata.csv --out metadata_sync_ready.csv --excluded-out sync_excluded_review.csv
python 03_dify_sync_by_department.py --config config.json --csv metadata_sync_ready.csv
```

一键入口：
- `00生成全处室模拟资料.bat`：只生成本地模拟资料；
- `一键本地扫描校验.bat`：生成、扫描、校验、过滤待复核，不上传；
- `一键同步到Dify.bat`：读取 `config.json` 的 `root_dir`，扫描、校验、过滤待复核，并真实上传到 Dify。

正式规则：
- 每个处室文件夹对应 Dify 一个同名知识库；
- `dataset_name_suffix` 为空，不再使用 `test`；
- 普通处室 `material_type` 只能是 7 类；
- 细分类写入 `topic`；
- `source_key/file_hash` 用于增量同步；
- 使用 `high_quality + bge-m3-new`；
- 不自动降级 economy；
- 默认不删除远程多余文档，显式传 `--sync-delete` 才删除。

完整说明见 `README.md`。
