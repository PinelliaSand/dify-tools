# Dify 多处室离线批量同步工具

目标：
- 本地多个处室文件夹自动同步到 Dify 同名知识库；
- 不再添加 `test` 后缀；
- 已有同名知识库精确复用，不重复创建；
- 新文件上传，未变化文件跳过，变化文件删除旧文档后重新上传；
- 用 `source_key + file_hash` 判断是否重复和是否变化；
- 使用 `high_quality + bge-m3-new`，不自动降级 economy。

## 资料结构

支持以下主流结构：

```text
资料根目录/
  计划财务处/
    2024/
      工作总结/
        xxx.docx
    工作进展材料/
      2025/
        xxx.pdf
    工作总结/
      2024_年度工作总结.docx
  总办公室/
    2024/
      收文/
        xxx.pdf
    发文/
      2025/
        xxx.docx
```

普通处室 `material_type` 只允许：

```text
政策文件
法律法规
讲话稿
工作总结
工作进展材料
典型案例
调研报告
```

总办公室只允许：

```text
收文
发文
```

非标准目录，例如 `财务报表 / 预算材料 / 项目材料 / 绩效评价`，会写入 `topic`。如果路径中没有 7 类材料目录，则 `material_type=待复核`，校验时会输出 `metadata_review_required.csv`。

## 正式配置

复制并修改：

```powershell
copy config.example.json config.json
```

正式关键配置：

```json
{
  "api_base": "http://192.168.62.19:8080/v1",
  "api_key": "你的 Knowledge API Key",
  "dataset_name_suffix": "",
  "auto_create_dataset": true,
  "dataset_permission": "all_team_members",
  "indexing_technique": "high_quality",
  "embedding_model_required": "bge-m3-new",
  "fallback_to_economy_when_model_disabled": false,
  "sync_delete": false
}
```

## 运行命令

## 一键脚本

推荐目录结构：

```text
知识库测试/
  dify_offline_metadata_tools/   <- A：代码文件夹，在这里运行脚本
  资料文件夹/                    <- B：资料文件夹，下面是各处室文件夹
```

路径写在代码文件夹里的 `.env`：

```text
SOURCE_ROOT=../资料文件夹
```

`SOURCE_ROOT` 可以是相对路径，也可以是绝对路径。相对路径以 A 代码文件夹为基准。比如 `../资料文件夹` 表示“代码文件夹旁边的资料文件夹”。

Windows 下可以直接双击：

```text
00生成全处室模拟资料.bat
```

只生成/补齐 `资料文件夹`，不扫描、不上传。

```text
一键本地扫描校验.bat
```

按 `.env` 找资料文件夹，扫描、校验，并输出：

```text
metadata.csv
metadata_sync_ready.csv
sync_excluded_review.csv
upload_ready/
```

其中 `metadata_sync_ready.csv` 已自动排除 `待复核` 和 `year=unknown` 的测试文件，可以用于正式同步。

```text
一键同步到Dify.bat
```

按 `.env` 找资料文件夹，扫描、校验、过滤待复核记录，然后调用 Dify API 上传。这个脚本会真实写入 Dify 知识库。

```text
一键提取资料上传Dify.bat
```

同上，是给正式使用准备的直白入口。

```text
一键清空Dify对应知识库文档.bat
```

先预览，再要求输入 `YES`。只清空 `SOURCE_ROOT` 下一级处室文件夹同名的 Dify 知识库文档，不删除知识库本身，也不处理其他知识库。

麒麟/Linux 下使用 `.sh`：

```bash
cd /path/to/知识库测试/dify_offline_metadata_tools
chmod +x *.sh
./one_click_scan_validate.sh
./one_click_extract_upload.sh
```

清空对应知识库文档：

```bash
./clear_dify_documents_by_local_folders.sh
```

生成模拟资料：

```bash
./create_mock_department_files.sh
```

麒麟/Linux 推荐同样使用 A/B 结构：

```text
知识库测试/
  dify_offline_metadata_tools/
  资料文件夹/
```

`.env` 里的相对路径 `SOURCE_ROOT=../资料文件夹` 在 Windows 和麒麟/Linux 上都能用。

## 路径确认规则

`06_one_click_extract_upload.py` 会按这个顺序确认资料根目录：

1. 命令行 `--root`；
2. `.env` 里的 `SOURCE_ROOT`；
3. `.env` 里的 `DATA_DIR_NAME`，到代码文件夹的上一级目录里找同名文件夹；
4. 自动尝试代码文件夹旁边的 `资料文件夹 / 正式资料 / 资料库 / B`。

扫描时会递归读取 `SOURCE_ROOT` 下各处室文件夹中的文件。每个文件会在 `metadata.csv` 中记录：

```text
file_path          原始文件路径
staged_file_path   复制到 upload_ready 后的上传路径
source_path        相对资料根目录的稳定路径
source_key         source_path 标准化后生成的 sha1
```

Dify 上传时优先使用 `staged_file_path`，也就是 `upload_ready` 里已经重命名过的文件；如果没有这个字段，才回退使用 `file_path` 原文件。

扫描所有处室：

```powershell
python 01_scan_metadata.py --root "D:\正式资料" --out metadata.csv --stage-dir upload_ready
```

只扫描指定处室：

```powershell
python 01_scan_metadata.py --root "D:\正式资料" --only-department "计划财务处" --out metadata.csv --stage-dir upload_ready
```

root 直接是某个处室：

```powershell
python 01_scan_metadata.py --root "D:\正式资料\计划财务处" --department-name "计划财务处" --out metadata.csv --stage-dir upload_ready
```

校验：

```powershell
python 02_validate_metadata.py --csv metadata.csv
```

正式同步到 Dify：

```powershell
python 05_prepare_sync_csv.py --csv metadata.csv --out metadata_sync_ready.csv --excluded-out sync_excluded_review.csv
python 03_dify_sync_by_department.py --config config.json --csv metadata_sync_ready.csv
```

显式同步删除远程多余文档：

```powershell
python 03_dify_sync_by_department.py --config config.json --csv metadata.csv --sync-delete
```

## Metadata 字段

正式字段：

```text
department
department_type
material_type
topic
year
doc_role
quality
source_path
source_key
file_hash
file_size
modified_time
keywords
original_file_name
upload_name
```

`source_key = sha1(source_path 标准化小写后的值)`。

`upload_name` 格式：

```text
department__material_type__year__source_key前10位__原文件名
```

## 同步规则

- Dify 无 `source_key`：新增上传；
- Dify 有 `source_key` 且 `file_hash` 相同：跳过；
- Dify 有 `source_key` 但 `file_hash` 不同：删除旧文档并重新上传；
- Dify 有 `source_key` 但本地不存在：默认不删除，除非传 `--sync-delete`。

## 输出文件

扫描：

```text
metadata.csv
upload_ready/
scan_report.txt
```

校验：

```text
metadata_errors.txt
metadata_warnings.txt
metadata_review_required.csv
```

同步：

```text
sync_report.txt
sync_manifest.csv
created_datasets.csv
reused_datasets.csv
uploaded_documents.csv
updated_documents.csv
skipped_documents.csv
deleted_documents.csv
failed_documents.csv
```
