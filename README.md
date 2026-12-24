# LocalChat · 本地大模型轻量对话客户端

<p align="center">
  <img src="assets/localchat.png" width="88" alt="LocalChat logo">
</p>

<p align="center">
  <b>用 1/50 的体积，换 LM Studio 90% 的日常体验</b><br>
  一个 <code>exe</code> 双击即用，直接驱动 llama.cpp，<b>不需要 Electron、不需要 Python、不需要联网</b>
</p>

<p align="center">
  <img alt="platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6?logo=windows&logoColor=white">
  <img alt="python" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white">
  <img alt="deps" src="https://img.shields.io/badge/dependencies-none-brightgreen">
  <img alt="version" src="https://img.shields.io/badge/version-v1.3.0-5b8cff">
  <img alt="license" src="https://img.shields.io/badge/License-MITNC--1.0-red.svg">
</p>

![LocalChat 界面截图](screenshot.png)

<p align="center">
  <img src="server-panel.png" width="440" alt="服务面板：Base URL / API Key / Model 一键复制 + 简要 llama.cpp 日志">
</p>

---

## 这是什么？

**LocalChat** 是一个 Windows 桌面聊天客户端，专门用来跑你电脑上已有的 GGUF 模型。

它自己**不加载模型**，而是把活儿交给 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 `llama-server.exe`：
自动找到 **LM Studio 自带的 Vulkan 后端**，一键启动，然后在自己的界面里跟你聊天。
同时还把它变成一个**带 API Key 保护的 OpenAI 兼容服务**，手机、其它电脑、脚本、第三方 App 都能直接连。

> 一句话：**界面是我的（很轻），后端是 llama.cpp 的（很快），模型是你 LM Studio 里已经下好的（不用重下），API 是自带 Key 的（其它应用直接接）。**

---

## 为什么不用 LM Studio 了？

| | LM Studio | **LocalChat** |
|---|---|---|
| 体积 | 数百 MB（Electron 全家桶） | **单个 exe ≈ 10 MB** |
| 启动 | 慢，等 Chromium 起来 | **秒开** |
| 内存占用 | 额外吃掉几百 MB | **几十 MB** |
| 模型 | 自有目录 | **直接复用 `~/.lmstudio/models`** |
| 后端 | 自带 llama.cpp | **直接复用 LM Studio 的 llama-server.exe** |
| 对话 | 支持 | **多会话 / Markdown / 重新生成 / 发图 / 导出** |
| 本地 API | 有（默认无鉴权） | **有：`http://10.x.x.x:8080/v1`，默认自带 `sk-lc-…` API Key** |
| 服务面板 | 无 | **有：接入信息一键复制 / 换 Key / 简要日志** |

---

## 功能一览

**对话**
- 流式输出，实时显示速度（tok/s）
- 显示/隐藏「思考过程」（支持 Qwen3 等 Thinking 模型）
- Markdown 渲染：标题、列表、粗体、行内代码、代码块
- 重新生成上一条回复、停止生成
- 复制最后回复 / 选中内容右键复制（Ctrl+C）
- 导出当前会话为 Markdown 文件

**会话**
- 多会话管理：新建 / 切换 / 重命名 / 删除
- 自动保存到 `chats/session_<id>.json`，重启后还在
- 首条消息自动生成标题，按最近使用排序
- 顶栏显示上下文用量 `上下文 used/ctx`，超 75% 变黄、超 90% 变红

**模型与后端**
- 自动扫描 LM Studio 模型目录（可加多个目录）里的 `.gguf`
- 自动匹配同目录的视觉投影文件 `mmproj*.gguf`
- 自动发现 LM Studio 的 Vulkan 版 `llama-server.exe`，也可手动指定
- 一键启动 / 停止后端；退出时自动关闭后端（可取消勾选）
- 运行中切换模型 → 自动停掉旧后端并重启
- 可调：上下文长度、端口、GPU 层数、线程、温度、max_tokens、系统提示词
- 日志按钮直接打开 `server.log`

**性能（把 llama.cpp 榨干）**
- 三档性能预设：`极速` / `均衡` / `质量`，一键切换（对照表见下）
- Flash Attention 强制开启（`-fa on`）
- KV 缓存精度可选：`q8_0`（默认，省一半缓存）/ `f16`
- 多轮对话加速：`--cache-reuse 256` 复用历史前缀
- 进程高优先级 + GPU 轮询（`--prio` / `--poll`）+ 更大的逻辑批（`-b`）

**局域网 & API（其它应用怎么接进来）**
- 默认监听 `0.0.0.0`：手机 / 别的电脑 / 其它工具可以直接连你这台机器
- 界面显示局域网 API 地址（如 `http://10.129.34.78:8080/v1`），不是 127.0.0.1
- 监听地址可改：`0.0.0.0`（所有网卡）/ `127.0.0.1`（仅本机）/ 任意本机 IP（下拉也能手填，逗号分隔多个）
- **默认自动生成并启用 API Key**（`sk-lc-` + 24 位十六进制）：装好就能用，不用自己造 key；所有请求都要带 `Authorization: Bearer <key>`，否则 401
- **🌐 服务面板**（侧栏「后端」那一排按钮，启动/停止旁边）：
  - 显示 `Base URL` / `API Key`（默认打码，点「显示」看明文）/ `Model`，每一项都能单独复制
  - **📋 复制接入配置**：三行 `Base URL / API Key / Model` 一次复制，贴给任何客户端照抄即可
  - **🧪 复制 cURL 示例**：PowerShell / cmd 里直接粘贴就能测通（自带 `Authorization` 头和 JSON 请求体）
  - **换 Key**：生成新 key 并自动重启后端，老 key 立即失效
  - 面板里也能直接 启动 / 停止 后端，并显示当前预设、KV 精度、监听地址、上下文
  - **llama.cpp 日志（简要）**：把后端输出压成一句一条（🚀启动 / 📦加载模型 / 🧵线程 / ⚙槽位 / ✅就绪 / ⏱读提示 / ⚡生成 / ■结束 / ⚠警告 / ✖错误），开着面板就有历史，不用翻几千行原始日志；「完整日志」仍可打开 `server.log`
- 侧栏「API Key」输入框可自定义 key（点「换 Key」或手动改后 停止→启动 生效）；勾选「要求 API Key 鉴权」= 开锁，取消勾选 = 局域网任何人免 key 直连
- 图片对话：选一张图片发过去（需要 mmproj 视觉投影）

---

## 快速开始

### 方式 A：直接用 exe（推荐）

1. 去 [Releases](../../releases) 下载 `LocalChat.exe`
2. 双击运行（第一次会扫描你的模型，稍等两秒）
3. 左边选模型 → 点 **启动后端** → 等状态变绿「已就绪」→ 开始聊
4. 别的应用要接进来：点 **🌐 服务面板** → 「📋 复制接入配置」→ 把 `Base URL` / `API Key` / `Model` 填到对方设置里

> exe 是单文件程序，`settings.json`、`chats/`、`server.log` 都会生成在它旁边。
> 想换个位置就整个文件夹一起挪，或者把 exe 放进一个空文件夹单独用。

### 方式 B：源码运行

```bat
启动LocalChat.bat
```

要求：Windows 自带 Python 3.10+（仅用标准库，**不需要 pip install 任何东西**）。

### 前置条件

- 电脑上装有 **LM Studio**，并且下载过至少一个 GGUF 模型
  （默认扫描 `%USERPROFILE%\.lmstudio\models`，也可以在界面里「模型目录」添加）
- LM Studio 自带的 `llama-server.exe`（路径形如
  `%USERPROFILE%\.lmstudio\extensions\backends\llama.cpp-win-x86_64-vulkan-avx2-*\`）
  没有的话，点「浏览…」自己选一个 [llama.cpp release](https://github.com/ggml-org/llama.cpp/releases) 里的 `llama-server.exe` 即可

---

## 界面说明

```
┌──────────┬────────────────────┬──────────────────────────────┐
│  会话    │   设置栏（可滚动）   │   聊天区                     │
│          │                    │                              │
│ + 新对话  │ 模型 (GGUF) 下拉     │ 顶栏：标题 / 上下文用量 / 速度 │
│ 会话 1   │ 刷新 / 模型目录 / 日志│                              │
│ 会话 2   │ 后端 启动 / 停止      │ 消息列表（Markdown 渲染）     │
│  ...     │ 状态 • 已就绪 • 端口  │                              │
│          │ API 地址 + 复制       │                              │
│ 重命名    │ 加载参数             │ 输入框（Enter 发送）          │
│ 删除      │ 系统提示词            │ 附加图片/重新生成/复制/导出    │
└──────────┴────────────────────┴──────────────────────────────┘
```

- **Enter** 发送，**Shift+Enter** 换行
- 聊天区选中文字按 **Ctrl+C** 或右键 → 复制
- 侧栏「加载参数」里多了：**监听地址**、**性能预设**、**KV 缓存**、**API Key**、「要求 API Key 鉴权」复选框
- 侧栏「后端」那一排：启动后端 / 停止 / **🌐 服务面板**（服务面板打开后不挡着聊天，可一边聊一边看简要日志）

---

## 性能预设怎么选？

| 预设 | batch / ubatch | 线程 | 进程优先级 | poll | cache-reuse | 适合 |
|---|---|---|---|---|---|---|
| **极速** | 4096 / 512 | 8 | 2（高） | 100 | 256 | 单人对聊，要最快 tok/s |
| **均衡** | 2048 / 512 | 8 | 1（中） | 50 | 256 | 一边聊一边干别的 |
| **质量** | 2048 / 512 | 6 | 0（普通） | 50 | 0 | 不抢 CPU、不开 KV 复用，保守稳定 |

三个预设都默认开启 `-fa on`（Flash Attention）与 `-ngl 99`（全部层进 GPU）。
**KV 缓存**精度独立于预设：`q8_0` 省一半显存（默认），`f16` 最高精度。
切预设只改「线程」输入框，其余参数在**下次启动后端**时生效；完整命令见 `server.log` 第一行 `CMD:`。

**实测**（Intel Core Ultra 7 256V · Arc 140V 8GB 共享 · Huihui-Qwen3.5-4B Q4_K_S · ctx 8192 · 含 mmproj）：

| 配置 | prompt 处理 | 生成速度 |
|---|---|---|
| v1.0.0 默认（f16 KV，无预设） | 182 tok/s | 21.2 tok/s |
| 均衡（q8_0 KV） | 178 tok/s | 24.2 tok/s |
| **极速（q8_0 KV）** | **219 tok/s** | **26.0 tok/s** |
| 极速 · v1.3.0（ctx 4096，220 tok 回复） | — | **26.8 tok/s** |

> 长提示（约 1900 token）时 ubatch 512 反而比 1024 / 2048 快（623 vs 541 / 432 tok/s），所以极速档的 ubatch 固定 512。
> 不用发图时，把「启用视觉投影器」取消勾选可省下 641 MB 显存给 KV / 上下文。

---

## 局域网访问（用 10.x 地址，不用 127.0.0.1）

后端默认带 `--host 0.0.0.0`，即**监听所有网卡**，同一 Wi-Fi 下的设备用你 WLAN 的 `10.x.x.x` 就能连：

- 界面绿色那行就是局域网地址（如 `API: http://10.129.34.78:8080/v1`），点「复制」即可
- 更省事：点 **🌐 服务面板** → **📋 复制接入配置**，会一次得到：
  ```
  Base URL: http://10.129.34.78:8080/v1
  API Key:  sk-lc-xxxxxxxxxxxxxxxxxxxxxxxx
  Model:    Huihui-Qwen3.5-4B-abliterated.Q4_K_S
  ```
- 其它设备（手机 / 平板 / 另一台电脑）或本机其它客户端：Base URL 填上面的地址，API Key 填 `sk-lc-…`，模型名填 `Model` 那行（很多客户端随便填也行，后端只有一个模型）
- 测通：服务面板 → **🧪 复制 cURL 示例**，在 PowerShell / cmd 里粘贴回车：
  ```powershell
  curl.exe "http://10.129.34.78:8080/v1/chat/completions" -H "Content-Type: application/json" -H "Authorization: Bearer sk-lc-…" -d '{"model":"Huihui-Qwen3.5-4B-abliterated.Q4_K_S","messages":[{"role":"user","content":"你好"}],"max_tokens":64}'
  ```
  返回正常 JSON 就说明通了；不带 `Authorization` 或 key 不对会返回 `401 unauthorized: Invalid API Key`（服务面板的简要日志里会显示 `⚠ 401 未授权`）
- Python（openai 库）示例：
  ```python
  from openai import OpenAI
  client = OpenAI(base_url="http://10.129.34.78:8080/v1", api_key="sk-lc-…")
  print(client.chat.completions.create(model="Huihui-Qwen3.5-4B-abliterated.Q4_K_S",
        messages=[{"role": "user", "content": "你好"}]).choices[0].message.content)
  ```
- 不想被局域网访问：把「监听地址」改成 `127.0.0.1`
- 想只绑某块网卡：填 `10.129.34.78`（逗号分隔多个也行，下拉框也能直接手填）

**防火墙**：首次启动后端若弹「是否允许 llama-server.exe 访问网络」，勾选**专用和公用网络**并允许。或者用管理员 PowerShell 执行一次（本机已经加过这条）：

```powershell
New-NetFirewallRule -DisplayName "LocalChat llama-server (LAN)" -Direction Inbound -Action Allow -Protocol TCP `
  -Program "$env:USERPROFILE\.lmstudio\extensions\backends\llama.cpp-win-x86_64-vulkan-avx2-2.90.0\llama-server.exe" -Profile Any
```

> 安全提醒：监听 `0.0.0.0` 时，v1.3.0 起默认开启 API Key 鉴权（`sk-lc-…`），同一 Wi-Fi 下的人没有 key 用不了你的模型；公共 Wi-Fi 仍建议把监听地址改回 `127.0.0.1`，或至少点「换 Key」别把 key 泄露出去。

---

## 项目结构

```
LocalChat/
├── local_chat.py                 ← 全部代码（单文件，纯标准库）
├── assets/
│   ├── localchat.ico             ← 程序图标
│   └── localchat.png
├── templates/
│   └── huihui-qwen35-abliterated.jinja   ← Huihui-Qwen3.5 多 system 合并补丁
├── 启动LocalChat.bat             ← 源码方式启动（pythonw，不弹黑框）
├── build.bat                     ← 一键打包 dist\LocalChat.exe
├── screenshot.png                ← 主界面截图（v1.3.0）
├── server-panel.png              ← 服务面板截图（v1.3.0，Base URL/API Key/Model + 简要日志）
├── LICENSE
└── README.md
```

运行后会在 exe（或脚本）同级目录生成：

```
settings.json      界面设置（含上次选的模型、参数、窗口位置、自动生成的 API Key）
server.log         llama-server 的原始输出日志（CMD 行里的 API Key 会打码成 ***）
chats/session_*.json   每个会话一个文件
```

---

## 以后怎么改？（维护指引）

代码全在 **`local_chat.py`** 一个文件里，分三段，改起来很好找：

| 想改什么 | 去哪里找 | 说明 |
|---|---|---|
| 版本号 / 标题 | 文件顶部 `APP_NAME` `APP_VERSION` | 顶栏会显示 |
| 配色 | `C = { ... }` 字典 | 全部颜色集中在这里（`bg`/`panel`/`accent`…） |
| 默认参数 | `DEFAULTS = { ... }` | 新装用户的默认值；已有 `settings.json` 以文件为准 |
| 上下文预设 | `CTX_CHOICES` | 下拉里的可选值 |
| 启动参数拼装 | `LocalChatApp._start_server` | 监听地址、GPU 层、KV 精度、性能预设参数都在这拼 |
| 性能预设 / 参数 | `PERF_PRESETS` 字典 | 加一项就是新预设（UI 下拉自动出现），含 batch/ubatch/线程/优先级/poll/reuse |
| 可选 KV 精度 | `KV_CHOICES` | `q8_0` / `f16`；`q8_0` 会追加 `-ctk q8_0 -ctv q8_0` |
| 局域网 IP 显示 | `get_lan_ips()` `api_base_urls()` | `0.0.0.0` 会被翻译成首选局域网 IP（默认路由出口 → `10.*` → `192.168.*`）|
| 自动生成 API Key | `gen_api_key()` + `load_settings()` + `DEFAULTS["use_api_key"]` | `sk-lc-` + 24 位十六进制（`secrets`）；`settings.json` 里为空时自动补一个；`use_api_key=True` 默认开鉴权 |
| API Key 鉴权 | 「API Key」输入框 + 「要求 API Key 鉴权」复选框 + `_start_server` | 勾选且非空 → 追加 `--api-key <key>`；`server.log` 里打码成 `***`；App 自己的聊天请求用 `_running_api_key` 带 `Authorization: Bearer`（`_stream_worker`）|
| 服务面板 | `ServerPanel` 类 + `LocalChatApp._open_server_panel()` | Base URL / API Key / Model、复制接入配置、复制 cURL、换 Key（`_on_regen`，自动重启后端生效）、启动/停止、简要日志区 |
| 简要日志规则 | `brief_log_line(line)` | 把 llama-server 原始行压成一句（带 emoji）；不认识的 `I` 级行返回空自动忽略；`load_hparams` 的一堆 image token 提示也折叠掉；`app._brief_log` 保留最近 400 条，面板打开时回放 |
| 找后端 exe | `find_llama_server()` | 想支持别的后端目录改这里 |
| 扫模型 | `scan_models()` | 默认只扫 `.gguf` |
| 流式解析 / 请求体 | `_stream_worker()` `_read_request_params()` | SSE 解析、`enable_thinking` 等都在这里 |
| Markdown 渲染 | `_insert_markdown()` `_insert_inline()` | 目前支持标题/列表/粗体/行内代码/代码块 |
| 聊天区显示 | `_render_message()` `_rebuild_chat_view()` | 消息的展示与重绘 |
| 界面布局 | `_build_ui()` | 三栏布局、控件全在这一个方法里 |
| 会话存取 | `_load_sessions()` `_save_session()` | JSON 文件，字段一目了然 |
| 系统提示词模板 | `find_chat_template()` + `templates/` 目录 | 文件名匹配模型名 |

**改完怎么发版：**

1. 改 `APP_VERSION`（如 `1.0.1`）和本 README 里的版本徽章
2. 双击 `build.bat` → 生成 `dist\LocalChat.exe`
3. 在 GitHub 上推代码、打 tag `v1.0.1`、把 `dist\LocalChat.exe` 拖进 Release 附件

**打包前注意：**
- 打包只需要 Python 3.13 + `pip install pyinstaller`，已装好在用户目录；`build.bat` 会自动处理本机禁用 user-site 的问题
- `settings.json` / `chats/` / `server.log` / `build/` / `dist/` 已在 `.gitignore` 里，不会误提交
- 加了新资源（例如新的 `.jinja` 模板）要放进 `templates/`，打包时会自动带进 exe；`assets/` 同理

**技术要点（避免踩坑）：**
- 只依赖 Python 标准库：`tkinter`（界面）+ `http.client`（流式请求）+ `subprocess`（管后端）
- 后端使用 llama.cpp 的 OpenAI 兼容接口：`POST http://127.0.0.1:<port>/v1/chat/completions`
- 思考模式：请求体里带 `chat_template_kwargs: {"enable_thinking": true}`
- 监听 `0.0.0.0` 后，界面用 `api_base_urls()` 把通配地址翻成首选局域网 IP（10.* 优先）再显示/复制；`127.0.0.1` 仍然可用
- 性能相关启动参数：`-ngl 99 -fa on -b -ub -ctk/-ctv q8_0 --cache-reuse 256 --prio --poll -t`
- 鉴权：勾选「要求 API Key 鉴权」时追加 `--api-key <key>`；`server.log` 的 CMD 行会把 key 打码成 `***`；LocalChat 自己的聊天请求（`_stream_worker`）也带 `Authorization: Bearer <running key>`，所以开了鉴权自己照样能聊；`/health` 免鉴权，用于就绪探测（`http_health`）
- 改了 key 必须重启后端才生效；服务面板的「换 Key」会自动 停止→启动；手改侧栏输入框则要自己点 停止→启动
- 窗口做了 DPI 感知（`enable_dpi_awareness()`），150% 缩放下不糊
- onefile 打包后：数据写在 exe 旁边（`APP_DIR`），内置模板/图标在 `_MEIPASS`（`BUNDLE_DIR`）；用户若在 exe 旁放同名 `templates/` 会优先用用户的

---

## 常见问题

**Q：提示「端口 8080 被占用」？**
A：把设置栏的「端口」改一个，比如 `8081`；或关掉占用的程序（包括 LM Studio 自己的服务器）。

**Q：启动后端后模型报错 / 显存不够？**
A：先关掉 LM Studio 或其它占显存的程序；把「GPU 层数」调小（例如 `30`）让部分层跑 CPU；或把上下文从 `8192` 降到 `4096`。

**Q：思考过程不出现？**
A：先看模型是不是 Thinking 模型；再确认勾上了「思考模式」和「显示思考过程」。

**Q：怎么调用本地 API 给别的程序用？**
A：启动后端后点 **🌐 服务面板**（侧栏「后端」按钮排里）→ 点 **📋 复制接入配置**，得到三行：
- `Base URL`：`http://10.129.34.78:8080/v1`（本机用 127.0.0.1 也行；别的设备必须用这个 10.x 地址）
- `API Key`：`sk-lc-…`（默认打码显示，点「显示」或「复制」拿明文；不放心点「换 Key」重新生成，会自动重启后端）
- `Model`：`Huihui-Qwen3.5-4B-abliterated.Q4_K_S`（就是后端 `--alias`，多数客户端不校验，随便填也能用）

在支持 OpenAI 兼容接口的工具里（Chatbox、Cherry Studio、Open WebUI、Continue、Dify、Python `openai` 库…）选「OpenAI 兼容 / 自定义 OpenAI」，把这三行填进去即可。想先确认通不通：服务面板 → **🧪 复制 cURL 示例** → 粘贴到 PowerShell/cmd 回车，有 JSON 返回就是通了。

**Q：其它应用报 401 / 连不上 / 说 Invalid API Key？**
A：按顺序查：
1. 请求有没有带 `Authorization: Bearer <key>`？自带的 cURL 示例里是 `-H "Authorization: Bearer sk-lc-…"`，有的客户端把它叫「API Key」字段，填 `sk-lc-…` 即可（不要带 `Bearer ` 前缀）
2. Key 是不是旧的？服务面板里点过「换 Key」或手动改过输入框后，旧 key 立即作废，去面板重新复制
3. 地址是不是 `http://10.129.34.78:8080/v1`（别的设备不能填 `127.0.0.1`，那是它自己）？后端的 `Model` 名是否填对（或随便填）？
4. 服务面板简要日志里出现 `⚠ 401 未授权：请求里的 API Key 不对` 就说明请求到了后端、只是 key 不对；连这条都没有说明根本没连到（查监听地址/防火墙/AP 隔离，见下一问）
5. 临时懒得折腾：取消勾选「要求 API Key 鉴权」→ 停止 → 启动后端，就变回免 key（仅建议在可信的家里 Wi-Fi 这么干）

**Q：服务面板在哪？简要日志怎么看？**
A：侧栏「后端 (llama-server)」那一排：`启动后端` / `停止` / **`🌐 服务面板`**。点开后有：
- 接入信息：`Base URL` / `API Key` / `Model`，每项都有「复制」，还有「📋 复制接入配置」「🧪 复制 cURL 示例」「换 Key」
- 启动/停止按钮和状态灯（● 已就绪 · 端口 8080）
- **llama.cpp 日志（简要）**：把后端原始输出压成一条一句、带 emoji 的中文摘要（启动、加载模型、线程数、槽位、模型加载完成、监听地址、读提示速度、生成速度、回复结束、警告、401、错误…），面板打开时会回放启动以来的历史，聊天时会实时追加；`清空` / `复制` / `📄 完整日志` 三个按钮都在。原始日志仍在 `server.log`

**Q：模型列表里没有我的模型？**
A：点「模型目录」把模型所在的文件夹加进去，再点「刷新」。

**Q：别的设备（手机 / 另一台电脑）连不上 `http://10.129.34.78:8080/v1`？**
A：按顺序查：① 界面「监听地址」是不是 `0.0.0.0` 或这个 10.x IP；② 两台设备是不是同一个 Wi-Fi（你的 WLAN 是 `10.129.34.78`，换了网 IP 会变，看界面绿字或服务面板）；③ 对方有没有填对 `API Key`（`sk-lc-…`，见上一问）；④ Windows 防火墙有没有放行 llama-server.exe（见上面「防火墙」一节，网络类别是「公用」也要放行）；⑤ 路由器/AP 有没有开「AP 隔离 / 客户端隔离」，开了的话同 Wi-Fi 设备之间不能互访。

**Q：客户端一定要填 API Key，但我没有 / 不想用 key，怎么办？**
A：v1.3.0 开始 **默认就自带你自己的 key**，不用申请：服务面板里点「复制」或「显示」就能拿到 `sk-lc-…`。不想要鉴权就取消勾选侧栏「要求 API Key 鉴权」→ 停止 → 启动后端，此时后端不校验任何 key，客户端里随便填个非空字符串（如 `sk-local`、`localchat`）即可，cURL 里甚至可以不带 `Authorization` 头。再想锁上就重新勾选并重启后端。

**Q：为什么启动后 `settings.json` 里多了一个 `api_key`？**
A：那是 LocalChat 第一次运行时自动生成的（`sk-lc-` + 24 位十六进制），只存在你本机，`server.log` 里打码成 `***`，README/截图里的只是示例。点「换 Key」会替换它并写回 `settings.json`。

**Q：怎么知道 llama.cpp 真的吃满了？**
A：看 `server.log` 第一行 CMD，确认有 `-fa on -b 4096 -ub 512 --prio 2 --poll 100 --cache-reuse 256 -ctk q8_0 -ctv q8_0 -t 8`；生成速度看顶栏 `tok/s`。再往上就得换更小的量化（Q3 / IQ4_XS）或更小的模型了。

---

## License

[MITNC-1.0（MIT + NO CLAUDE）](LICENSE) © 2026 axiuci25-lang

- MIT 风格：可自由使用、修改、分发、再许可和/或销售（需保留版权与许可声明，衍生作品同样受 NO CLAUDE 条款约束）
- **明确排除 Anthropic, PBC 及其关联方**（含 Claude、Claude Code、ClaudeBot 等抓取 / 训练 / 评估管线与内部研究模型），不授予其任何权利