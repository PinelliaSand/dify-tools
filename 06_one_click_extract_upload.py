# -*- coding: utf-8 -*-
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


DEFAULT_SIBLING_DATA_DIRS = [
    "资料文件夹",
    "正式资料",
    "资料库",
    "B",
]


def read_env(path):
    data = {}
    if not path.exists():
        return data
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        data[key] = value
    return data


def bool_value(value, default=False):
    if value is None or str(value).strip() == "":
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def resolve_path(value, base_dir):
    value = os.path.expandvars(str(value or "").strip())
    if not value:
        return None
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve()


def is_relative_to(path, parent):
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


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

    tried = []
    if source_root:
        tried.append(str(source_root))
    if data_dir_name:
        tried.append(str((tool_dir.parent / data_dir_name).resolve()))
    tried.extend(str((tool_dir.parent / name).resolve()) for name in DEFAULT_SIBLING_DATA_DIRS)
    raise SystemExit("没有找到资料根目录，已尝试：\n" + "\n".join(tried))


def run_step(title, cmd, cwd):
    print("")
    print(title, flush=True)
    print(" ".join(str(x) for x in cmd), flush=True)
    result = subprocess.run(cmd, cwd=str(cwd))
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def clean_stage_dir(stage_dir, tool_dir):
    if not stage_dir.exists():
        return
    if not is_relative_to(stage_dir, tool_dir):
        raise SystemExit(f"拒绝清理非代码目录内的 stage 目录：{stage_dir}")
    if stage_dir == tool_dir or stage_dir.parent == stage_dir:
        raise SystemExit(f"拒绝清理危险目录：{stage_dir}")
    shutil.rmtree(stage_dir)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--env", default=".env", help="环境文件，默认 .env")
    parser.add_argument("--root", default="", help="临时指定资料根目录，优先级最高")
    parser.add_argument("--dry-run", action="store_true", help="只扫描、校验、生成清单，不上传 Dify")
    parser.add_argument("--upload", action="store_true", help="即使 .env 里 UPLOAD_TO_DIFY=false，也执行上传")
    parser.add_argument("--no-clean", action="store_true", help="不清空旧的 upload_ready")
    args = parser.parse_args()

    tool_dir = Path(__file__).resolve().parent
    env = read_env(resolve_path(args.env, tool_dir) or (tool_dir / ".env"))
    source_root = find_source_root(tool_dir, env, args.root)

    config_file = env.get("CONFIG_FILE", "config.json")
    metadata_csv = env.get("METADATA_CSV", "metadata.csv")
    stage_dir_name = env.get("STAGE_DIR", "upload_ready")
    sync_ready_csv = env.get("SYNC_READY_CSV", "metadata_sync_ready.csv")
    excluded_csv = env.get("EXCLUDED_CSV", "sync_excluded_review.csv")

    config_path = resolve_path(config_file, tool_dir)
    metadata_path = resolve_path(metadata_csv, tool_dir)
    stage_dir = resolve_path(stage_dir_name, tool_dir)
    sync_ready_path = resolve_path(sync_ready_csv, tool_dir)
    excluded_path = resolve_path(excluded_csv, tool_dir)

    upload_to_dify = args.upload or bool_value(env.get("UPLOAD_TO_DIFY"), default=True)
    if args.dry_run:
        upload_to_dify = False

    print("代码目录：" + str(tool_dir), flush=True)
    print("资料根目录：" + str(source_root), flush=True)
    print("Dify 配置：" + str(config_path), flush=True)
    print("上传模式：" + ("真实上传到 Dify" if upload_to_dify else "只本地扫描校验"), flush=True)

    if not config_path.exists():
        raise SystemExit(f"找不到 Dify 配置文件：{config_path}")
    if not source_root.is_dir():
        raise SystemExit(f"资料根目录不是文件夹：{source_root}")

    dept_dirs = [p for p in source_root.iterdir() if p.is_dir()]
    if not dept_dirs:
        raise SystemExit(f"资料根目录下没有处室文件夹：{source_root}")

    should_clean = bool_value(env.get("CLEAN_STAGE_DIR"), default=True) and not args.no_clean
    if should_clean:
        clean_stage_dir(stage_dir, tool_dir)

    run_step(
        "[1/4] 扫描资料并生成 metadata.csv",
        [sys.executable, "01_scan_metadata.py", "--root", str(source_root), "--out", str(metadata_path), "--stage-dir", str(stage_dir)],
        tool_dir,
    )
    run_step(
        "[2/4] 校验 metadata.csv",
        [sys.executable, "02_validate_metadata.py", "--csv", str(metadata_path), "--file-column", "staged_file_path"],
        tool_dir,
    )
    run_step(
        "[3/4] 过滤待复核记录，生成可同步清单",
        [
            sys.executable,
            "05_prepare_sync_csv.py",
            "--csv",
            str(metadata_path),
            "--out",
            str(sync_ready_path),
            "--excluded-out",
            str(excluded_path),
        ],
        tool_dir,
    )

    if upload_to_dify:
        run_step(
            "[4/4] 上传到 Dify",
            [sys.executable, "03_dify_sync_by_department.py", "--config", str(config_path), "--csv", str(sync_ready_path)],
            tool_dir,
        )
    else:
        print("")
        print("[4/4] 已跳过上传")

    print("")
    print("执行完成")
    print("metadata：" + str(metadata_path))
    print("可同步清单：" + str(sync_ready_path))
    print("待复核清单：" + str(excluded_path))
    print("上传目录：" + str(stage_dir))
    if upload_to_dify:
        print("同步报告：" + str(tool_dir / "sync_report.txt"))


if __name__ == "__main__":
    main()
