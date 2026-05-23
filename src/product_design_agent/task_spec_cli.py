from __future__ import annotations

import argparse
from pathlib import Path

from .intelligent_driving_goal_parser import IntelligentDrivingGoalParser


def build_parser() -> argparse.ArgumentParser:
    """构造命令行参数解析器。

    返回:
        用于生成 task spec 的 `ArgumentParser`。
    """
    parser = argparse.ArgumentParser(description="把智能驾驶自然语言查询解析成 task_spec JSON。")
    parser.add_argument("query", help="智能驾驶功能对标的自然语言查询。")
    parser.add_argument(
        "--output",
        default="task_spec.json",
        help="输出 JSON 路径。默认写入当前目录下的 task_spec.json。",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="关闭 LLM 增强阶段，只使用规则解析。",
    )
    parser.add_argument(
        "--llm-response-file",
        help="包含 LLM 响应的 JSON 或原始文本文件路径，用于和规则结果合并。",
    )
    parser.add_argument(
        "--llm-overrides-rules",
        action="store_true",
        help="允许 LLM 的非空字段覆盖规则抽取字段。",
    )
    return parser


def main() -> None:
    """解析命令行参数并写出 task spec。

    返回:
        无返回值。生成的 spec 会打印到终端并写入 `--output`。
    """
    args = build_parser().parse_args()
    llm_response = None
    if args.llm_response_file:
        llm_response = Path(args.llm_response_file).read_text(encoding="utf-8")
    spec = IntelligentDrivingGoalParser().parse_to_file(
        args.query,
        Path(args.output),
        use_llm=not args.no_llm,
        llm_response=llm_response,
        llm_overrides_rules=args.llm_overrides_rules,
    )
    print(spec.to_json())
    print(f"saved={Path(args.output)}")


if __name__ == "__main__":
    main()
