# Morning Chale · 晨纬

> 零成本、零服务器、每天清晨 5 分钟在手机邮箱中高效与世界接轨的每日分类新闻简报。
> 基于 **GitHub Actions + Python + Gemini Structured Outputs + 移动端优先内联 HTML 邮件**。

---

## 核心特性

1. **代码与配置彻底分离**：
   - `config/feeds.yaml`：内置 4 大分类共 14 个精选原生 RSS 信源（BBC、The Guardian、NYT、The Economist、Hacker News、MIT Tech Review、TechCrunch、The Verge、WSJ、CNBC、FT中文网、Nature、Quanta Magazine、少数派）。
   - `config/taxonomy.yaml`：自定义分类中文名、极简色标、每日展示配额（2 / 3 / 2 / 3）以及八卦/软文/标题党屏蔽词库。
2. **高容错抓取与预去重（`src/fetcher.py`）**：
   - `httpx` + `feedparser` 并发抓取，默认回溯 36 小时新闻，单源超时 10 秒自动记录 `WARNING` 并跳过，绝不阻塞全链路。
   - 内置规范化 URL 去重与标题相似度预去重，节省大模型上下文。
3. **《经济学人》早报风格 AI 策展（`src/curator.py` + `prompts/editor_prompt.md`）**：
   - 使用官方 `google-genai` SDK 与 Pydantic Structured Outputs 强约束输出。
   - **跨源事件聚类**（同事件多篇报道自动合并为 1 条）、强制全中文、严禁机械模板标签与空洞过渡词。
   - **零幻觉链接护栏**：模型只输出候选 `article_id`，Python 端查表回填原始信源与链接，杜绝编造 URL。
4. **手机端杂志级 HTML 邮件（`templates/email_digest.html`）**：
   - 600px 单栏纯纵向布局，100% 内联 CSS（兼容 Apple Mail / Gmail / QQ 邮箱），在 390px 手机窄屏下零横向溢出。
5. **双通道免费发信与一键预览（`src/mailer.py` + `src/main.py`）**：
   - 支持 **Resend API**（推荐，免费额度每天 100 封）与 **通用 SMTP**（如 Gmail 应用专用密码）。
   - 支持 `--dry-run` 与 `--mock` 本地调试。

---

## 一、本地安装与快速预览（无需任何密钥即可体验）

```powershell
# 1. 创建虚拟环境并安装依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. 用内置模拟数据生成本地 HTML 与 JSON 预览（不发送真实邮件）
.\.venv\Scripts\python.exe -m src.main --dry-run --mock

# 3. 运行单元测试
.\.venv\Scripts\pytest.exe -v
```

生成的预览文件位于：
- `output/preview.html`（直接用浏览器打开或切到手机窄屏预览）
- `output/today.json`（结构化当日归档数据）

如已配置 `.env` 中的 `GEMINI_API_KEY`，可直接用真实 RSS 抓取并调试排版：

```powershell
Copy-Item .env.example .env
# 编辑 .env 填入 GEMINI_API_KEY 后执行：
.\.venv\Scripts\python.exe -m src.main --dry-run
```

---

## 二、零成本云端部署教程（GitHub Actions）

### 第 1 步：获取免费 API 密钥

1. **Gemini API Key（免费层足够每日 1 次调用）**
   - 登录 [Google AI Studio](https://aistudio.google.com/)，点击 **Create API key** 生成密钥。
2. **发信通道二选一**：
   - **方案 A：Resend API（最推荐，稳定不进垃圾箱）**
     - 注册 [Resend](https://resend.com/) 免费账号，在 **API Keys** 中创建密钥。
     - 未绑定自有域名时，`MAIL_FROM` 可先填 `Morning Chale <onboarding@resend.dev>`（注意免费测试发件人通常仅限发往你注册 Resend 的本人邮箱；绑定个人域名后可发给任意收件人）。
   - **方案 B：Gmail SMTP（无需域名，纯免费）**
     - 开启 Google 账号两步验证后，在 **安全性 -> 应用专用密码** 生成 16 位专用密码。
     - `MAIL_PROVIDER` 设为 `smtp`，`SMTP_HOST=smtp.gmail.com`，`SMTP_PORT=465`，`SMTP_USER` 填 Gmail 邮箱，`SMTP_PASS` 填应用专用密码。

### 第 2 步：推送仓库并配置 GitHub Secrets

将本目录初始化为 Git 仓库并推送到你的 GitHub（公开或私有仓库均可，私有仓库每月有 2,000 分钟免费 Actions 额度，本项目每天运行不足 1 分钟）。

在 GitHub 仓库页面进入 **Settings -> Secrets and variables -> Actions -> New repository secret**，添加以下 Secrets：

| Secret 名称 | 是否必填 | 说明与示例值 |
| --- | --- | --- |
| `GEMINI_API_KEY` | **必填** | Google AI Studio 密钥 |
| `MAIL_PROVIDER` | 选填（默认 `resend`） | `resend` 或 `smtp` |
| `RESEND_API_KEY` | 使用 Resend 时必填 | `re_xxxxxxxxx` |
| `MAIL_FROM` | 建议填写 | 例如 `Morning Chale <onboarding@resend.dev>` |
| `MAIL_TO` | **必填** | 收件邮箱，多个用英文逗号分隔 |
| `SMTP_HOST` | 使用 SMTP 时必填 | 例如 `smtp.gmail.com` |
| `SMTP_PORT` | 使用 SMTP 时选填 | 默认 `465`（SSL）或 `587`（STARTTLS） |
| `SMTP_USER` | 使用 SMTP 时必填 | 发信邮箱账号 |
| `SMTP_PASS` | 使用 SMTP 时必填 | 邮箱应用专用密码（非登录密码） |

### 第 3 步：手动一键试跑

1. 打开仓库的 **Actions** 标签页，选择 **Morning Chale Daily Digest**。
2. 点击右侧 **Run workflow**：
   - 第一次建议先勾选 `dry_run = true`，确认 14 个 RSS 抓取与 Gemini 策展在云端正常跑通（产物可在 Run 详情页底部 `Artifacts` 下载 `preview.html`）。
   - 确认无误后取消勾选 `dry_run` 再点一次 **Run workflow**，几秒内即可在手机邮箱收到第一封简报。

---

## 三、修改推送时间与自定义信源

### 修改每天自动推送时间
打开 `.github/workflows/daily_digest.yml`，修改 `cron` 表达式（GitHub Actions 统一使用 **UTC 时间**）：
- 当前配置：`cron: "0 23 * * *"` = **北京时间 07:00**（UTC+8）/ **东京时间 08:00**（UTC+9）。
- 换算公式：`UTC 小时 = 目标北京时间 - 8`（若为负数则 `+ 24`）。
  - 想改为北京时间 **07:30**：`"30 23 * * *"`
  - 想改为北京时间 **08:00**：`"0 0 * * *"`
  - 想改为北京时间 **08:30**：`"30 0 * * *"`

> 注：GitHub Actions 定时任务在整点高峰期偶尔会有 5~20 分钟调度队列延迟，属于平台正常机制。

### 增删 RSS 源或调整配额
- 增删信源或暂时停用某个源（`enabled: false`）：直接编辑 `config/feeds.yaml`。
- 修改分类配额、色标或屏蔽词：直接编辑 `config/taxonomy.yaml`。
- 调整简报口吻与写作风格：直接编辑 `prompts/editor_prompt.md`。
