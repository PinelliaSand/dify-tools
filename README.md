# Dify 离线批量上传 + 自动元数据工具包

目标：
- 本地资料不访问公网；
- 脚本只连接指定的内网 Dify API；
- 自动扫描本地处室文件夹；
- 自动生成 `metadata.csv` 和 `upload_ready`；
- 自动创建或复用 Dify 知识库；
- 自动上传文件并写入 metadata。

当前 Dify metadata 字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| department | string | 处室名称，例如 计划财务处 |
| material_type | string | 材料分类，优先取标准分类，否则取最近一级非年份文件夹名 |
| year | number | 年份，例如 2024；识别不到时 CSV 写 unknown，上传时跳过 year |

## 一、Dify 连接配置

当前测试配置文件：

```text
config.json
```

已经配置：

```json
{
  "api_base": "http://192.168.62.19:8080/v1",
  "api_key": "你的 Knowledge API Key",
  "dataset_id": "",
  "dataset_name": "",
  "dataset_name_suffix": "test",
  "auto_create_dataset": true,
  "indexing_technique": "high_quality",
  "embedding_model": "bge-m3-new",
  "embedding_model_provider": "langgenius/huggingface_tei/huggingface_tei"
}
```

`dataset_id` 留空时，脚本会从 `metadata.csv` 中读取唯一的 `department`，然后自动创建或复用：

```text
处室名 + test
```

例如：

```text
计划财务处test
```

后期正式版本只需要把 `dataset_name_suffix` 从 `test` 改成空字符串：

```json
"dataset_name_suffix": ""
```

## 二、扫描本地资料

如果 root 是处室上级目录：

```powershell
python 01_scan_metadata.py --root "C:\Users\JimmyL\Desktop\农业农村厅政务公开文件\知识库测试" --only-department "计划财务处" --out metadata.csv --stage-dir upload_ready
```

如果 root 直接就是处室目录：

```powershell
python 01_scan_metadata.py --root "C:\Users\JimmyL\Desktop\农业农村厅政务公开文件\知识库测试\计划财务处" --department-name "计划财务处" --out metadata.csv --stage-dir upload_ready
```

输出：
- `metadata.csv`
- `upload_ready/`
- `scan_report.txt`

当前测试目录：

```text
计划财务处/
  2024年/
    财务报表/
      4768755.pdf
```

会生成：

```text
department = 计划财务处
material_type = 财务报表
year = 2024
```

## 三、校验 metadata.csv

默认校验模式适合当前自动流程，不限制 material_type 必须是 7 类：

```powershell
python 02_validate_metadata.py --csv metadata.csv
```

如果以后要恢复 README 里普通处室 7 类规则，可以加严格模式：

```powershell
python 02_validate_metadata.py --csv metadata.csv --strict-material-types
```

输出：
- `metadata_errors.txt`：有错误时生成，脚本会停止；
- `metadata_warnings.txt`：有警告时生成，例如 `year=unknown`。

## 四、自动创建知识库、上传文件、写入 metadata

```powershell
python 03_dify_upload_and_metadata.py --config config.json
```

脚本会自动执行：

1. 根据 `department + dataset_name_suffix` 查找或创建知识库；
2. 创建缺失的 Dify metadata 字段；
3. 上传 `upload_ready` 中的文件；
4. 记录 Dify 返回的 `document_id`；
5. 批量写入 `department/material_type/year`；
6. 可选等待索引完成。

当前 Dify API 返回的可用 embedding 模型名是 `bge-m3-new`，provider 是 `langgenius/huggingface_tei/huggingface_tei`。脚本会在创建知识库、同步已有知识库配置、上传文件时显式传入这两个字段，避免使用 Dify 默认的旧模型。

输出：
- `resolved_dataset.json`：实际使用的知识库名称和 dataset_id；
- `upload_manifest.csv`：本地文件和 Dify document_id 的映射；
- `failed_uploads.csv`：上传失败记录；
- `metadata_update_result.json`：metadata 写入结果。

## 五、完整测试命令

进入工具目录：

```powershell
cd "C:\Users\JimmyL\Desktop\农业农村厅政务公开文件\知识库测试\dify_offline_metadata_tools"
```

当前模拟环境推荐：

```powershell
python 01_scan_metadata.py --root "C:\Users\JimmyL\Desktop\农业农村厅政务公开文件\知识库测试" --only-department "计划财务处" --out metadata.csv --stage-dir upload_ready
python 02_validate_metadata.py --csv metadata.csv
python 03_dify_upload_and_metadata.py --config config.json
```

如果后期 root 直接指向真实处室文件夹：

```powershell
python 01_scan_metadata.py --root "D:\政务资料\计划财务处" --department-name "计划财务处" --out metadata.csv --stage-dir upload_ready
python 02_validate_metadata.py --csv metadata.csv
python 03_dify_upload_and_metadata.py --config config.json
```

## 六、备用：已有文件手工上传后补写 metadata

正式流程不推荐这个方式。只有已经手工上传过文件时使用：

```powershell
python 04_update_existing_by_filename.py --config config.json
```

它会检查 Dify 里是否有重名文档。如果重名，会停止，避免错配。

## 七、上传后检查

在 Dify 里检查：
- 是否出现 `计划财务处test` 知识库；
- 文档数量是否等于 `metadata.csv` 行数；
- 随机点开几个文档，metadata 是否有 `department/material_type/year`；
- 索引状态是否 completed；
- 当前样例应看到 `department=计划财务处`、`material_type=财务报表`、`year=2024`。

## 八、离线注意事项

脚本只连接 `config.json` 中的 `api_base`，不会调用公网 API。

但 Dify 自身索引时会调用它配置的 embedding/rerank/LLM 服务。请确认 Dify 后台使用的是本地或内网模型，否则文本可能被 Dify 服务端发到外部模型服务。
