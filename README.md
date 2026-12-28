# 树洞 · 把心事轻轻放下

《Web 开发实践》期末大作业：在课程提供的 **TreeHoleFlaskTodo（树洞 V2.0）** 的 Flask + SQLite 项目基础上进行二次开发，完成界面美化、点赞互动、输入校验、`/学号` 路由、IP 省份展示和本地公网映射。

- **姓名**：徐睿哲
- **学号**：`249210331`
- **公网入口**：<https://educator-serve-gainfully.ngrok-free.dev/249210331/>
- **本地入口**：<http://127.0.0.1:3000/249210331/>
- **当前部署方式**：本机 Waitress + ngrok 免费固定域名（2026-12-28 已实测）

> **公网链接的使用条件**：它把本机 3000 端口的服务映射到 ngrok，不是永久云主机。提交和老师查验期间需要保持这台电脑开机、本地服务和 ngrok 进程运行；电脑休眠、断网或关闭进程后链接会失效。首次用浏览器打开时，ngrok 免费版会显示英文提示页，先点击一次 **Visit Site**，之后即可进入树洞。

![桌面端首页预览（截图为开发阶段的演示数据，不是真实同学留言）](screenshots/desktop-home.webp)

## 一、已实现的功能

| 作业要求 | 实现位置与效果 |
| --- | --- |
| 界面美化，不用原模板样式 | `public/index.html`、`style.css` 重新设计。暖米纸色、森林绿和陶土橘配色，衬线标题、纸张纹理、便签拼贴、柔和阴影和响应式布局，不依赖外部字体或图片 CDN |
| 每条留言有 👍 和数字 | 留言卡片底部有 👍 “抱抱”按钮、实时数字与无障碍标签 |
| 点击点赞 +1 且不刷新 | `script.js` 用 `fetch` 调用 `POST /249210331/api/messages/<id>/like`，成功后只更新对应按钮和统计数字 |
| 点赞写入数据库 | 后端原子执行 `UPDATE messages SET likes = likes + 1 WHERE id = ?`，返回最新赞数；刷新后不会丢失 |
| 空内容/昵称阻止请求 | 前端用中文红字提示并聚焦错误输入框，拦截空值、纯空格和超长输入；后端也用 JSON 400 兜底 |
| 后端增加点赞 API | `POST /249210331/api/messages/<id>/like`，不存在返回 JSON 404 |
| 表结构增加 `likes` | `messages.likes INTEGER NOT NULL DEFAULT 0`；同时兼容课程旧数据库，自动补列并保留旧留言 |
| 所有功能位于 `/学号` | Blueprint 统一挂在 `/249210331/` 下，页面、API 和静态资源都带学号前缀；根路径自动跳转 |
| 公网访问 | 本机 Waitress 监听 3000，ngrok 将该端口映射到固定 HTTPS 域名，已在 Edge 实测首次提示页、页面加载、发布留言、省份识别与点赞 |
| 留言 IP 对应省份并展示 | 后端从代理请求头读取访客公网 IP，存入 `ip` 字段；用公开 IP 定位服务换成省份存入 `province`，卡片与底部“省份来信”展示；列表 API 和页面不公开完整 IP |

其他细节：按时间倒序显示、新留言无刷新插入；支持删除和刷新；顶部实时统计份心事/次回应/个省份来信；有加载、空列表、网络失败、成功提示等状态；每 30 秒静默更新；适配约 440px 手机宽度；使用 `textContent` 渲染用户内容，避免把留言当 HTML 执行。

## 二、项目结构

```text
TreeHoleFlaskTodo/
├── app.py                  # Flask 应用工厂、数据库初始化/迁移、页面与 API
├── run.py                  # Waitress 启动入口（默认 0.0.0.0:3000）
├── requirements.txt        # Flask、waitress
├── render.yaml             # Render 蓝图（可选云端部署）
├── treehole.db             # SQLite 数据库（保留真实同学留言后一起提交）
├── public/
│   ├── index.html          # 页面结构
│   ├── style.css           # 原创视觉和响应式样式
│   ├── script.js           # 输入校验、发布、点赞、删除、统计
│   ├── favicon.svg
│   └── grain.svg
├── tests/
│   └── test_app.py         # 10 项标准库 unittest 测试
├── docs/
│   └── 项目说明与AI使用声明.md   # 可复制到在线文档的说明稿
├── screenshots/            # 设计预览和验收截图（演示数据，非真实留言）
├── .gitignore
└── README.md
```

`.vendor/`、`.deps/`、`.pip-temp/`、`__pycache__/`、`.edge-shot-profile/` 等只是本机运行/验收的临时目录，已排除在提交压缩包之外；本项目不包含 ngrok 登录凭据或配置文件。

## 三、本地运行

要求 Python 3.9+（云配置使用 3.12，本机验收使用 Python 3.14）。

Windows PowerShell：

```powershell
cd TreeHoleFlaskTodo
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run.py
```

macOS / Linux 使用对应虚拟环境激活命令后执行 `pip install -r requirements.txt && python run.py`。无需手动设置学号：`app.py` 中 `DEFAULT_STUDENT_ID = "249210331"`。启动后打开 <http://127.0.0.1:3000/249210331/>。正式演示建议用 `python run.py`（Waitress），也可 `python app.py` 调试。

> 本次验收环境无法创建常规虚拟环境，因此把相同的纯 Python wheel 解压到目录外的运行依赖目录，通过 `PYTHONPATH` 启动；这不属于提交源代码。普通电脑按上面 pip 安装即可。

## 四、自动测试

```powershell
python -m unittest discover -s tests -v
```

共 10 项，2026-12-28 全部通过。覆盖页面和静态资源挂载、`/学号` 与根路径跳转、非法学号、空列表、输入/类型/长度/JSON 校验、超大请求 413、发布与持久化、连续点赞、多留言隔离、删除与 404、代理 IP 提取、旧库自动迁移，以及 **Waitress 必须保留 ngrok 的 `X-Forwarded-For` 请求头** 的回归测试。

## 五、部署说明（本次实际采用 ngrok）

### 1. 当前方式：本机服务 + ngrok 固定域名

本机进程由 `python run.py` 启动，实际运行命令的关键点是：

```powershell
$env:PYTHONPATH = "<运行依赖目录>;<项目目录>"
python run.py
```

另一个进程执行：

```powershell
ngrok http 3000 --url=https://educator-serve-gainfully.ngrok-free.dev
```

- ngrok 3.39.11 由本人安装；账号已登录，CLI 的 authtoken 从 ngrok 控制台取得，并保存在本人电脑的 ngrok 默认本地配置（`%LOCALAPPDATA%\ngrok\ngrok.yml`）中，**不写入源码或提交包**。
- 在免费账号的 Edge 中实测：首次打开公网入口会出现 `ERR_NGROK_6024` 提示页，点击 **Visit Site** 后只在该浏览器首次出现，随后页面和样式完整加载。
- 免费域名对普通浏览器 `GET` 请求会先显示一次提示页，这是 ngrok 的防滥用机制，不是树洞程序出错。若老师只看到提示页，请让其点击 **Visit Site**；命令行健康检查可加请求头 `ngrok-skip-browser-warning: true`。
- 公网实测：通过浏览器发布了一条测试留言，页面显示省份“浙江”，点击 👍 后数字从 0 变 1 且数据库 `likes=1`；测试记录随后已删除，不会冒充真实留言数据。
- **重要实现修复**：Waitress 默认会清理未列入可信代理的代理头，导致 ngrok 转发来的 `X-Forwarded-For` 被丢掉，最初只能识别为“本地/内网”。`run.py` 现已设置 `clear_untrusted_proxy_headers=False`，让 Flask 读取 ngrok 的转发头；修复后公网实测拿到了真实公网 IP 并定位到“浙江”。

### 2. 如果电脑或进程重启后要恢复同一个链接

在普通 PowerShell 窗口中，保持网络可用：

```powershell
# 首次/凭据失效时：打开 https://dashboard.ngrok.com/get-started/your-authtoken
# 复制自己的 authtoken，在本机终端执行（不要把 token 发到群里或写进代码）
ngrok config add-authtoken <你的authtoken>

# 终端 1：启动树洞服务（需要先按“本地运行”安装好依赖）
cd <项目路径>\TreeHoleFlaskTodo
python run.py

# 终端 2：恢复固定公网地址
ngrok http 3000 --url=https://educator-serve-gainfully.ngrok-free.dev
```

提交前确认 <https://educator-serve-gainfully.ngrok-free.dev/249210331/> 仍可打开，并把该地址填进老师的在线表格。普通 `ngrok http 3000` 若分配的仍是账号下同一个免费固定域名，也可使用；以终端实际打印的 Forwarding 地址为准。

### 3. 可选：类似工具或 Render 云端部署

- **cloudflared 临时隧道**：另开终端运行 `cloudflared tunnel --url http://127.0.0.1:3000`，访问输出的 `https://xxxx.trycloudflare.com/249210331/`；同属临时地址，重启会变。
- **Render 选做**：把本目录作为独立仓库推送到 GitHub，在 Render 新建 Web Service，Build Command 用 `pip install -r requirements.txt`，Start Command 用 `python run.py`；若用仓库内 `render.yaml`，学号与健康检查路径已同步。免费实例重启可能重置 SQLite，本次作业允许该情况；若要让真实留言随资源包提交，使用本机 ngrok 并保留本地 `treehole.db`。

## 六、收集“至少 4 条真实留言和省份”的步骤

代码已经完成采集与展示，但真实同学留言不能由程序伪造。当前数据库已清空自测数据，等待真实采集：

1. 确认电脑开机、本地服务与 ngrok 进程运行，先把 <https://educator-serve-gainfully.ngrok-free.dev/249210331/> 发给至少 4 位真实同学，自己先用手机或电脑打开确认。
2. 请同学用各自手机流量/不同外网环境打开链接；第一次若出现 ngrok 提示页先点 **Visit Site**，再填写昵称和内容，点击“投进树洞”。页面显示的省份来自其公网 IP，数据库同时保存 IP 与省份。
3. 刷新页面确认至少 4 条真实留言和各自省份出现，底部“心意，从这些地方出发”有统计；关掉页面再打开仍能从本地服务的数据库读到。
4. 采集完成后停止服务并复制项目根目录最新 `treehole.db` 到资源包（若已打包，重新生成压缩包）；保留数据库里的真实来源供老师查验。
5. 在在线文档的“真实留言采集记录”表补上匿名称呼、日期、页面省份和备注，并放 1–2 张真实页面截图（本仓库 `screenshots/` 中的旧截图为设计演示，不是真实证据）。

**技术说明**：`ip-api.com`（中文）优先，失败回退 `ipwho.is`；单次超时 1.8s / 2.2s，结果按 IP 缓存；私网/IPv6 映射地址可解析，IPv6 公网地址也可定位；境外显示“国家·地区”，国内显示省份。第三方地理位置为估算，校园网出口、VPN、代理可能使省份不精确；完整 IP 只留数据库 `ip` 字段，不公开到页面/API。不要将含真实同学 IP 的数据库上传到公开 GitHub。

## 七、数据库与 API

`treehole.db` 的 `messages` 表：`id`（自增主键）、`nickname`、`content`、`time`（北京时间）、`likes`（默认 0）、`ip`（仅本地留档）、`province`（展示用）。当前正式数据库 0 条，自测记录已清理。

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | `/249210331/` | 树洞页面（不带末尾斜杠也直接返回） |
| GET | `/249210331/api/health` | 健康检查 `{ "status": "ok" }` |
| GET | `/249210331/api/messages` | 留言列表，含 `id/nickname/content/time/likes/province`，不含 IP |
| POST | `/249210331/api/messages` | 发布留言，JSON `{ "nickname": "...", "content": "..." }`，成功 201 |
| POST | `/249210331/api/messages/<id>/like` | 点赞，原子 `likes + 1`，返回 `{ "id": ..., "likes": ... }` |
| DELETE | `/249210331/api/messages/<id>` | 删除留言，成功 `{ "success": true }` |

错误统一返回 JSON `{ "error": "中文提示" }`，400/404/413 状态码清晰。

## 八、提交清单与说明

- [x] 真实姓名徐睿哲、学号 `249210331` 已写入代码和部署配置。
- [x] 界面美化、前端点赞/校验、后端点赞 API、`likes` 字段、`/249210331` 路由、省份采集展示完成。
- [x] 本机服务与 ngrok 公网映射已成功运行并通过真实浏览器外网端到端验证（测试数据已删除）。
- [x] 自动测试 10 项全部通过；本次说明与部署文档已更新。
- [ ] **你本人**把 `docs/项目说明与AI使用声明.md` 复制到在线文档（飞书/腾讯文档/WPS），补上真实同学留言记录后，把在线文档链接填进老师表格。
- [ ] **你本人**填写老师在线表格：学号 `249210331`、姓名徐睿哲、URL `https://educator-serve-gainfully.ngrok-free.dev/249210331/`、说明文档链接。
- [ ] **你本人**邀请至少 4 位真实同学通过公网 URL 留言，确认省份展示，保留最新 `treehole.db` 并重新打包（如需要可再让助手重打）。
- [ ] 提交前保持电脑与两个后台进程运行；若中断，按“部署说明”中的恢复命令重启，并再次自己打开链接确认。

详细要求完成表、测试记录和 AI 使用声明见 [项目说明与AI使用声明](docs/项目说明与AI使用声明.md)。AI 辅助范围、本人实际做的部分以及原始脚手架来源都已在说明中如实列出。
