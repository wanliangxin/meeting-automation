# Meeting Automation - 智能会议自动化助手

一个基于 AI 的会议自动化系统，集成飞书日历、飞书云文档和 Moonshot AI，实现会前简报自动生成和会后纪要自动整理。

## 功能特性

### 核心功能

| 阶段 | 功能 | 说明 |
|------|------|------|
| **会前** | 自动简报 | 会议前 60 分钟自动向参会人发送会前简报，包含相关资料、待办任务和建议思考问题 |
| **会后** | 纪要整理 | 会议结束后自动提取妙记内容，生成结构化会议纪要并创建飞书任务 |
| **持续** | 定时轮询 | 每 15 分钟扫描日历，自动触发会前/会后处理流程 |

### 智能能力

- **会前简报生成**：基于会议标题智能搜索相关文档和任务，生成会前准备建议
- **会议纪要提取**：从飞书妙记中自动提取摘要、决策项、行动项
- **任务自动创建**：根据会议内容自动创建飞书任务并分配负责人
- **文档自动生成**：将整理好的纪要保存为飞书云文档

## 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                      Meeting Automation                      │
├─────────────────────────────────────────────────────────────┤
│  ┌─────────────┐    ┌─────────────┐    ┌─────────────────┐  │
│  │  Calendar   │───▶│   SQLite    │───▶│  Briefing Send  │  │
│  │   Watcher   │    │    DB       │    │   (Pre-meeting) │  │
│  └─────────────┘    └─────────────┘    └─────────────────┘  │
│         │                                    │               │
│         ▼                                    ▼               │
│  ┌────────────────────────────────────────────────────────┐  │
│  │                   Moonshot AI (Kimi)                    │  │
│  │  • 会前简报生成  • 会议纪要提取  • 行动项识别            │  │
│  └────────────────────────────────────────────────────────┘  │
│         │                                    │               │
│         ▼                                    ▼               │
│  ┌─────────────┐                    ┌─────────────────────┐  │
│  │  Lark Docs  │                    │  Post Meeting       │  │
│  │  Lark Tasks │◀───────────────────│  Processing         │  │
│  │  Lark IM    │                    │  (Post-meeting)     │  │
│  └─────────────┘                    └─────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

## 项目结构

```
meeting-automation/
├── main.py                 # 主入口，轮询调度
├── config.py               # 配置管理
├── db.py                   # SQLite 数据库操作
├── calendar_watcher.py     # 飞书日历同步
├── briefing.py             # 会前简报生成与发送
├── post_meeting.py         # 会后纪要处理
├── claude_client.py        # Moonshot AI 客户端
├── lark.py                 # 飞书 CLI 封装
├── test_pipeline.py        # 完整流程测试
├── requirements.txt        # Python 依赖
├── prompts/
│   ├── briefing.txt        # 会前简报 Prompt
│   └── extract_minutes.txt # 纪要提取 Prompt
└── meetings.db             # SQLite 数据库（运行时创建）
```

## 快速开始

### 1. 环境准备

**依赖要求：**
- Python 3.9+
- lark-cli（飞书命令行工具）
- Moonshot API Key

**安装 Python 依赖：**
```bash
pip install -r requirements.txt
```

**配置飞书 CLI：**
```bash
# 安装 lark-cli（需要 Node.js）
npm install -g @larksuite/lark-cli

# 初始化配置
lark-cli config init

# 登录授权
lark-cli auth login
```

### 2. 配置环境变量

```bash
export MOONSHOT_API_KEY="sk-your-api-key"

# 可选配置（使用默认值可不设置）
export POLL_INTERVAL_MINUTES=15        # 轮询间隔（分钟）
export BRIEFING_LEAD_MINUTES=60        # 会前简报提前时间
export POST_MEETING_DELAY_MINUTES=30   # 会后处理延迟时间
export DB_PATH="meetings.db"           # 数据库路径
export KIMI_MODEL="moonshot-v1-8k"     # AI 模型
export KIMI_BASE_URL="https://api.moonshot.cn/v1"
```

### 3. 运行系统

```bash
python main.py
```

输出示例：
```
2026-04-03 14:30:00 [INFO] __main__: Meeting automation started | poll=15min | briefing_lead=60min | post_delay=30min | model=moonshot-v1-8k
2026-04-03 14:30:01 [INFO] calendar_watcher: Calendar sync: 3 events upserted (look-ahead 25h)
2026-04-03 14:30:02 [INFO] briefing: Sending briefings for 1 upcoming meeting(s)
2026-04-03 14:30:05 [INFO] briefing: Briefing for 'Q2 产品规划讨论': sent=3, failed=0, total_attendees=3
2026-04-03 14:30:05 [INFO] __main__: Sleeping 15min until next cycle…
```

### 4. 运行测试

```bash
# 运行完整流程测试（Mock 模式，不调用真实 API）
python test_pipeline.py
```

## 工作流程

### 会前简报流程

1. **日历同步**：从飞书日历获取未来 25 小时内的会议
2. **简报触发**：会议开始前 60 分钟触发简报生成
3. **资料收集**：
   - 搜索与会议标题相关的飞书文档
   - 获取与会议相关的待办任务
4. **AI 生成**：调用 Moonshot AI 生成会前简报
5. **消息推送**：通过飞书机器人私信发送给所有参会人

### 会后处理流程

1. **触发检测**：会议结束后 30 分钟触发处理
2. **纪要获取**：从飞书妙记获取会议 AI 总结和原始内容
3. **逐字稿获取**：如有逐字稿，一并获取分析
4. **信息提取**：AI 提取摘要、决策项、行动项
5. **文档创建**：生成结构化会议纪要并保存到飞书云文档
6. **任务创建**：为每个行动项创建飞书任务并分配负责人
7. **总结推送**：向参会人发送会议纪要摘要

## 数据库结构

```sql
CREATE TABLE meetings (
    event_id      TEXT PRIMARY KEY,    -- 飞书日历事件 ID
    title         TEXT NOT NULL,        -- 会议标题
    start_time    INTEGER NOT NULL,     -- 开始时间戳
    end_time      INTEGER NOT NULL,     -- 结束时间戳
    attendee_ids  TEXT NOT NULL,        -- 参会人 open_id 列表 (JSON)
    state         TEXT NOT NULL,        -- 状态: UPCOMING/BRIEFING_SENT/POST_PROCESSING/DONE
    notes_doc_url TEXT,                 -- 会议纪要文档链接
    retry_count   INTEGER DEFAULT 0,    -- 重试次数
    created_at    INTEGER NOT NULL      -- 记录创建时间
);
```

### 状态流转

```
UPCOMING ──▶ BRIEFING_SENT ──▶ POST_PROCESSING ──▶ DONE
                │                      │
                └────── retry ◀────────┘
```

- `UPCOMING`: 新同步的会议，等待发送会前简报
- `BRIEFING_SENT`: 已发送会前简报，等待会议结束
- `POST_PROCESSING`: 正在进行会后处理
- `DONE`: 已完成会后处理

## 配置说明

| 环境变量 | 必填 | 默认值 | 说明 |
|----------|------|--------|------|
| `MOONSHOT_API_KEY` | 是 | - | Moonshot AI API Key |
| `POLL_INTERVAL_MINUTES` | 否 | 15 | 轮询间隔（分钟） |
| `BRIEFING_LEAD_MINUTES` | 否 | 60 | 会前简报提前时间（分钟） |
| `POST_MEETING_DELAY_MINUTES` | 否 | 30 | 会后处理延迟（分钟） |
| `MAX_RETRIES` | 否 | 3 | API 调用最大重试次数 |
| `DB_PATH` | 否 | meetings.db | SQLite 数据库路径 |
| `KIMI_MODEL` | 否 | moonshot-v1-8k | AI 模型名称 |
| `KIMI_BASE_URL` | 否 | https://api.moonshot.cn/v1 | API 基础地址 |

## Prompt 模板

### 会前简报 Prompt

位于 `prompts/briefing.txt`，用于生成会前准备简报：

- 会议目的概括
- 相关文档链接
- 相关待办任务
- 建议提前思考的问题

### 纪要提取 Prompt

位于 `prompts/extract_minutes.txt`，用于从会议内容提取：

- 会议摘要
- 主要决策列表
- 行动项（含负责人、截止日期）
- 完整纪要 Markdown

## 故障排查

### 常见问题

**1. lark-cli 命令失败**
```
Error: lark-cli not found
```
解决：确保已安装并配置 PATH
```bash
npm install -g @larksuite/lark-cli
lark-cli auth login
```

**2. API Key 无效**
```
ValueError: MOONSHOT_API_KEY environment variable is required
```
解决：设置环境变量
```bash
export MOONSHOT_API_KEY="sk-your-key"
```

**3. 纪要获取失败**
- 确保会议已开启妙记功能
- 妙记生成需要时间，系统会自动重试（最多 6 次）

### 日志级别

修改 `main.py` 中的日志配置调整输出详细程度：
```python
logging.basicConfig(
    level=logging.DEBUG,  # 改为 DEBUG 查看详细日志
    ...
)
```

## 开发计划

- [ ] 支持多日历源配置
- [ ] 会前简报支持邮件发送
- [ ] 会议纪要支持多语言翻译
- [ ] Web 管理界面
- [ ] 会议统计报表

## 技术栈

- **Python 3.9+**: 核心开发语言
- **SQLite**: 本地数据存储
- **OpenAI SDK**: Moonshot AI 调用
- **lark-cli**: 飞书开放平台交互
- **Moonshot AI**: 大语言模型能力

## 许可证

MIT License

## 贡献

欢迎提交 Issue 和 Pull Request！

---

**注意**：本项目需要飞书开放平台权限和 Moonshot API Key 才能正常运行。
