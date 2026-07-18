# 微信导购意向识别 Demo

这是一个能运行的最小原型：输入独立顾客的微信聊天，输出当前意向判断和一条可执行的导购跟进建议。它不会自动给顾客发消息。

## 运行

需要 Python 3.10 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

无 API Key 的现场演示（预置结果会被明确标注，不冒充 AI 调用）：

```powershell
python app.py --mock
```

真实模型调用：

```powershell
$env:OPENAI_API_KEY="你的 API Key"
python app.py
```

直接粘贴一段聊天进行判断：

```powershell
$env:OPENAI_API_KEY="你的 API Key"
python app.py --paste
```

按提示输入顾客备注和导购姓名，粘贴聊天后单独输入一行 `END`。脚本会输出意向类型、购买意向、判断依据、处理优先级和一条跟进建议。

使用 DeepSeek：

```powershell
$env:DEEPSEEK_API_KEY="你的 DeepSeek API Key"
python app.py --provider deepseek
```

也可以把配置写入项目根目录的 `.env`，之后直接运行 `python app.py --paste`。`.env` 已加入 `.gitignore`，不要把真实 Key 提交到版本库。

也可以输出机器可读 JSON：

```powershell
python app.py --mock --json
```

OpenAI 默认使用 `gpt-5.6-sol` 和 Responses API 的 Pydantic 结构化解析；DeepSeek 默认使用 `deepseek-chat` 和 Chat Completions JSON Output，再由 Pydantic 做本地严格校验。模型可用 `--model`、`OPENAI_MODEL` 或 `DEEPSEEK_MODEL` 修改。Prompt 位于 [app.py](./app.py) 的 `SYSTEM_PROMPT`，输入数据位于 [data/chats.json](./data/chats.json)。

## 输出设计

- `intent_type`：当前业务状态，而非客户价值。
- `intent_level`：当前购买意向；售后场景为“不适用”。
- `priority`：导购处理优先级，避免投诉被普通销售线索淹没。
- `judgment`：一句话判断。
- `evidence`：来自聊天的判断依据，便于人工复核。
- `follow_up_suggestion`：只给一条内部行动建议。
- `must_verify`：执行前必须人工核实的库存、优惠或政策。

## 合理前提与工程取舍说明

本 Demo 假设每段输入都是一名独立顾客的单次文字聊天，暂时无法获取历史订单、会员资料、实时库存、商品价格、优惠活动和售后政策，也不识别图片及语音的具体内容。原型只验证顾客意向判断和一条可执行的跟进建议，因此故意不接微信及业务数据库，不做跨会话记忆、多轮对话、自动发消息和复杂 UI。涉及库存、优惠、付款及退换的信息，必须由导购执行前人工核实。这样取舍是为了先用五类样本验证核心判断质量，避免在业务规则和数据接口尚未确定时增加开发复杂度及错误承诺风险。

## Go-live 检查清单

- [ ] 与店长、导购共同确认意向标签定义及每类标准案例。
- [ ] 用真实脱敏样本做离线评测，重点统计售后漏判、弱互动误判和建议可执行率。
- [ ] 建立人工复核：模型只给内部建议，禁止自动向顾客发送。
- [ ] 接入或明确核实库存、实际价格、优惠、订单和售后政策的流程。
- [ ] 图片和语音不可读取时，在界面明确提示信息不完整，不能假装已经看图/听音。
- [ ] 对超时、限流、断网、拒答和解析失败给出清楚提示，并允许纯人工处理。
- [ ] 确认微信聊天数据的授权、脱敏、传输、日志留存期限和访问权限。
- [ ] API Key 放在服务端密钥管理中，不写入代码、前端或日志。
- [ ] 记录模型版本、Prompt 版本、输入摘要、输出与导购反馈，支持问题追溯。
- [ ] 检查调用延迟、并发限额、单次成本和月度预算告警。
- [ ] 提供一键停用 AI 建议及回退到人工流程的开关。

### 最可能上线当天出问题的一项

最可能出问题的是建议引用不存在或已失效的库存、优惠、留货及退换政策。当前聊天没有实时业务数据，模型即使语言合理也可能补全错误事实。上线前用专门反例压测；产品上将这些内容展示为“发送前必核实”，未接入可信数据源时只允许模型建议“先核实”，并保留人工确认和紧急停用开关。

## 已知边界

- `[图片]`、语音等占位符只被视为“存在附件”，脚本没有读取附件内容。
- 每段会话被视为独立客户，不读取历史订单或跨会话记忆。
- `--mock` 只用于验证读取、校验和展示流程；评估模型效果必须使用真实 API 模式。
- 本 Demo 不衡量成交率，正式上线前需先定义人工标注集和业务指标。
