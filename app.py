"""女装导购顾客意向识别最小原型。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, model_validator


def load_local_env(path: Path) -> None:
    """读取项目本地 .env；已存在的系统环境变量优先。"""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name:
            os.environ.setdefault(name, value)


class IntentType(str, Enum):
    READY_TO_BUY = "待成交"
    PRICE_HESITATION = "价格犹豫"
    RELATIONSHIP_ONLY = "关系互动"
    AFTER_SALES = "售后处理中"
    DEFERRED_PURCHASE = "延期购买"
    GENERAL_INQUIRY = "一般咨询"
    UNCERTAIN = "信息不足"


class IntentLevel(str, Enum):
    HIGH = "高"
    MEDIUM = "中"
    LOW = "低"
    NOT_APPLICABLE = "不适用"


class Priority(str, Enum):
    URGENT = "紧急"
    HIGH = "高"
    NORMAL = "普通"
    LOW = "低"


class AnalysisResult(BaseModel):
    intent_type: IntentType = Field(description="顾客当前所处的业务状态")
    intent_level: IntentLevel = Field(description="当前购买意向；售后场景填不适用")
    priority: Priority = Field(description="导购处理本会话的优先级")
    judgment: str = Field(max_length=60, description="一句话意向判断，不超过60个汉字")
    evidence: list[str] = Field(min_length=1, max_length=3, description="聊天中的1至3条判断依据")
    follow_up_suggestion: str = Field(
        max_length=100,
        description="给导购的一条具体、可执行建议，不是直接发给顾客的话术",
    )
    must_verify: list[str] = Field(
        description="执行建议前必须人工确认的库存、价格、政策等；没有则为空数组"
    )

    @model_validator(mode="after")
    def validate_business_safety(self) -> "AnalysisResult":
        suggestion = self.follow_up_suggestion
        if any(mark in suggestion for mark in ("“", "”", "‘", "’")):
            raise ValueError("follow_up_suggestion 必须是内部行动建议，不能包含顾客话术")

        verification_text = " ".join(self.must_verify)
        risk_rules = {
            "库存": ("库存",),
            "活动": ("活动", "优惠", "价格", "满减", "金额"),
            "优惠": ("活动", "优惠", "价格", "满减", "金额"),
            "收款": ("收款", "付款", "支付"),
            "付款": ("收款", "付款", "支付"),
            "转账": ("收款", "付款", "支付"),
            "留货": ("留货", "留存", "库存"),
            "留好": ("留货", "留存", "库存"),
            "退换": ("退换", "退款", "售后", "政策"),
            "退款": ("退换", "退款", "售后", "政策"),
            "免运费": ("运费", "退换", "售后", "政策"),
        }
        for claim, required_terms in risk_rules.items():
            if claim in suggestion and not any(
                term in verification_text for term in required_terms
            ):
                raise ValueError(f"建议涉及“{claim}”，但 must_verify 缺少对应核实项")
        return self


SYSTEM_PROMPT = """你是女装零售门店的导购辅助分析员。请分析一段独立顾客的微信聊天，判断顾客当前状态，并只给导购一条下一步建议。

判断规则：
1. 只依据输入内容，不猜测顾客未表达的需求，不把“常客”直接等同于高意向。
2. 优先识别当前业务任务：待成交、价格犹豫、关系互动、售后处理中、延期购买、一般咨询或信息不足。
3. 顾客已经确认商品/尺码并询问付款，属于待成交；明确嫌贵并沉默，属于价格犹豫；仅点赞、夸照片或寒暄，属于关系互动；质量、退换或投诉属于售后处理中；明确喜欢但约定未来时间再谈，属于延期购买。
4. 售后问题优先于销售转化，购买意向填“不适用”，处理优先级通常为紧急；禁止在售后未解决时推销。
5. 建议必须具体且可立即执行，必要时写明跟进时机。每段只能给一条建议。
6. 不得虚构库存、留货、价格、优惠、物流、历史订单或退换政策。建议涉及这些事实时，放入 must_verify，要求导购先核实。
7. 不鼓励骚扰。顾客没有购买信号时，不要建议立即强推；顾客给出明确时间时，按约定时间联系。
8. evidence 只能引用或忠实概括聊天中实际出现的信息，保留1至3条最关键依据。
9. judgment 不超过60个汉字，follow_up_suggestion 不超过100个汉字。
10. follow_up_suggestion 只能写导购内部动作，禁止使用引号编写可直接发送给顾客的话术。
11. 只要建议涉及库存、活动、优惠、收付款、留货、运费或退换方案，就必须在 must_verify 中逐项列出对应核实内容；即使聊天中导购曾经承诺过，也不能视为已核实。

错误示例：“告诉顾客活动还在”“把收款码发给她”“告诉她已经留好”。这些都在承诺未知事实。
正确方式：先核实活动及库存，再根据顾客预算推荐一款相近商品；把待核实事实逐项写入 must_verify。
"""


MOCK_RESULTS: dict[str, dict[str, Any]] = {
    "conversation_1": {
        "intent_type": "待成交",
        "intent_level": "高",
        "priority": "高",
        "judgment": "顾客已确认商品和S码，并主动询问付款方式，处于成交临门阶段。",
        "evidence": ["明确表示“我要一件S的”", "询问是否直接微信付款"],
        "follow_up_suggestion": "立即核实S码库存和活动实付金额，再告知合规付款方式及交付安排，完成收款。",
        "must_verify": ["S码实时库存", "满减后的实付金额", "门店允许的收款方式"],
    },
    "conversation_2": {
        "intent_type": "价格犹豫",
        "intent_level": "中",
        "priority": "普通",
        "judgment": "顾客主动询价但认为价格偏高，考虑后已连续三天没有回复。",
        "evidence": ["主动询问阔腿裤价格", "明确表示“有点小贵”", "此后三天无消息"],
        "follow_up_suggestion": "现在轻量回访一次，先询问可接受预算，再按预算推荐一款版型相近的替代款。",
        "must_verify": ["可推荐替代款的库存与实际价格"],
    },
    "conversation_3": {
        "intent_type": "关系互动",
        "intent_level": "低",
        "priority": "低",
        "judgment": "顾客只是称赞朋友圈照片并寒暄，尚未表达对商品的购买需求。",
        "evidence": ["只说“这个拍得好看”", "后续话题是近况和身体关心"],
        "follow_up_suggestion": "本次先不推销；待有符合其历史偏好的新品或顾客主动咨询时再自然触达。",
        "must_verify": ["如后续个性化推荐，先核实顾客历史偏好"],
    },
    "conversation_4": {
        "intent_type": "售后处理中",
        "intent_level": "不适用",
        "priority": "紧急",
        "judgment": "顾客反馈仅穿一次的商品开缝且情绪不佳，正在等待明确退换方案。",
        "evidence": ["袖口开缝且提供了图片", "表示只穿过一次", "询问退还是换并称“有点闹心”"],
        "follow_up_suggestion": "立即致歉并核实订单与售后规则，随后一次性给出可选处理方案、操作步骤和时效。",
        "must_verify": ["订单信息", "退换货政策", "可换库存", "处理时效"],
    },
    "conversation_5": {
        "intent_type": "延期购买",
        "intent_level": "高",
        "priority": "普通",
        "judgment": "常客有明确复购意愿并喜欢豆沙色，只因本周出差将决定推迟到下周。",
        "evidence": ["表示还想再入几件", "明确说豆沙色好看", "约定下周回来再说"],
        "follow_up_suggestion": "下周按约定轻量联系，先确认顾客是否已回程和豆沙色库存，再协助确认尺码。",
        "must_verify": ["豆沙色实时库存", "是否实际完成留货"],
    },
}


def load_conversations(path: Path) -> list[dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"找不到输入文件：{path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"输入不是有效 JSON：{exc}") from exc

    if not isinstance(data, list) or not data:
        raise ValueError("输入必须是非空 JSON 数组")
    required = {"id", "customer", "advisor", "chat"}
    for index, item in enumerate(data, start=1):
        if not isinstance(item, dict) or not required.issubset(item):
            raise ValueError(f"第 {index} 条会话缺少字段：{sorted(required)}")
    return data


def read_pasted_conversation() -> dict[str, str]:
    """从终端读取一段聊天；单独输入 END 结束粘贴。"""
    customer = input("顾客备注（可留空）：").strip() or "未知顾客"
    advisor = input("导购姓名（可留空）：").strip() or "未知导购"
    print("请粘贴聊天记录，完成后单独输入一行 END：")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == "END":
            break
        lines.append(line)

    chat = "\n".join(lines).strip()
    if not chat:
        raise ValueError("没有读到聊天内容")
    return {
        "id": "pasted_conversation",
        "customer": customer,
        "advisor": advisor,
        "chat": chat,
    }


def analyze_live(
    conversation: dict[str, str], model: str, provider: str
) -> AnalysisResult:
    try:
        from openai import OpenAI
    except ImportError as exc:
        raise RuntimeError("缺少 openai 包，请运行：pip install -r requirements.txt") from exc

    user_input = (
        f"会话编号：{conversation['id']}\n"
        f"顾客：{conversation['customer']}\n"
        f"导购：{conversation['advisor']}\n\n"
        f"聊天内容：\n{conversation['chat']}"
    )

    if provider == "openai":
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        response = client.responses.parse(
            model=model,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_input},
            ],
            text_format=AnalysisResult,
        )
        if response.output_parsed is None:
            raise RuntimeError("模型没有返回可解析结果，可能发生拒答或输出被截断")
        return response.output_parsed

    # DeepSeek 与 OpenAI SDK 兼容，但当前使用 Chat Completions JSON Output，
    # 并不原生执行 Pydantic schema，因此返回后仍需在本地严格校验。
    api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("未设置 DEEPSEEK_API_KEY（也未提供兼容的 OPENAI_API_KEY）")
    client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com")
    json_instruction = """
请只输出一个 JSON 对象，不要输出 Markdown。字段和允许值如下：
{
  "intent_type": "待成交|价格犹豫|关系互动|售后处理中|延期购买|一般咨询|信息不足",
  "intent_level": "高|中|低|不适用",
  "priority": "紧急|高|普通|低",
  "judgment": "字符串",
  "evidence": ["字符串"],
  "follow_up_suggestion": "字符串",
  "must_verify": ["字符串"]
}
"""
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT + json_instruction},
        {"role": "user", "content": user_input},
    ]
    last_error: Exception | None = None
    for _ in range(2):  # 官方说明 JSON 模式偶尔可能返回空内容，最多重试一次
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            response_format={"type": "json_object"},
            max_tokens=1200,
        )
        content = response.choices[0].message.content
        if not content:
            last_error = RuntimeError("DeepSeek 返回了空内容")
            continue
        try:
            return AnalysisResult.model_validate_json(content)
        except ValueError as exc:
            last_error = exc
            messages.extend(
                [
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": (
                            "上一个 JSON 未通过本地业务安全校验。请根据错误修正后，"
                            f"重新输出完整 JSON：{exc}"
                        ),
                    },
                ]
            )
    raise RuntimeError(f"DeepSeek JSON 输出校验失败：{last_error}")


def analyze_mock(conversation: dict[str, str]) -> AnalysisResult:
    result = MOCK_RESULTS.get(conversation["id"])
    if result is None:
        raise RuntimeError(f"模拟模式没有 {conversation['id']} 的预置结果")
    return AnalysisResult.model_validate(result)


def print_result(conversation: dict[str, str], result: AnalysisResult) -> None:
    print(f"\n{'=' * 64}")
    print(f"{conversation['id']}｜顾客：{conversation['customer']}｜导购：{conversation['advisor']}")
    print(f"意向判断：{result.intent_type.value}（购买意向：{result.intent_level.value}，优先级：{result.priority.value}）")
    print(f"判断说明：{result.judgment}")
    print(f"跟进建议：{result.follow_up_suggestion}")
    if result.must_verify:
        print(f"发送/执行前核实：{'、'.join(result.must_verify)}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="识别顾客意向并生成一条导购跟进建议")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path(__file__).parent / "data" / "chats.json",
        help="聊天 JSON 文件路径",
    )
    parser.add_argument(
        "--paste",
        action="store_true",
        help="在终端直接粘贴一段聊天；单独输入 END 结束",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="模型名；不填则 OpenAI 使用 gpt-5.6-sol，DeepSeek 使用 deepseek-chat",
    )
    parser.add_argument(
        "--provider",
        choices=("openai", "deepseek"),
        default=os.getenv("AI_PROVIDER", "openai"),
        help="模型服务商，默认 openai",
    )
    parser.add_argument(
        "--mock",
        action="store_true",
        help="不调用 API，使用明确标注的预置结果验证端到端流程",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 数组输出，便于其他程序读取",
    )
    return parser.parse_args()


def main() -> int:
    load_local_env(Path(__file__).with_name(".env"))
    args = parse_args()
    if args.paste and args.mock:
        print("输入错误：--paste 需要真实模型调用，不能与 --mock 同时使用。", file=sys.stderr)
        return 2

    model = args.model or (
        os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        if args.provider == "deepseek"
        else os.getenv("OPENAI_MODEL", "gpt-5.6-sol")
    )
    has_provider_key = (
        bool(os.getenv("OPENAI_API_KEY"))
        if args.provider == "openai"
        else bool(os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY"))
    )
    if not args.mock and not has_provider_key:
        print(
            f"未设置 {args.provider} API Key。请配置环境变量，或使用 --mock 演示流程。",
            file=sys.stderr,
        )
        return 2
    try:
        conversations = (
            [read_pasted_conversation()]
            if args.paste
            else load_conversations(args.input)
        )
    except ValueError as exc:
        print(f"输入错误：{exc}", file=sys.stderr)
        return 2

    if args.mock:
        print("[演示模式] 使用预置结果，不代表真实模型调用。", file=sys.stderr)

    outputs: list[dict[str, Any]] = []
    failures = 0
    for conversation in conversations:
        try:
            result = (
                analyze_mock(conversation)
                if args.mock
                else analyze_live(conversation, model, args.provider)
            )
            outputs.append(
                {
                    "conversation_id": conversation["id"],
                    "customer": conversation["customer"],
                    **result.model_dump(mode="json"),
                }
            )
            if not args.json:
                print_result(conversation, result)
        except Exception as exc:  # 单条失败不阻断其余会话
            failures += 1
            if getattr(exc, "status_code", None) == 401:
                print(
                    f"{args.provider} API 鉴权失败：API Key 无效或已失效，请更新后重试。",
                    file=sys.stderr,
                )
                break
            print(f"{conversation['id']} 分析失败：{exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(outputs, ensure_ascii=False, indent=2))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
