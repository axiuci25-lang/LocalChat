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
  <img alt="version" src="https://img.shields.io/badge/version-v1.2.0-5b8cff">
  <img alt="license" src="https://img.shields.io/badge/license-MIT-yellow">
</p>

![LocalChat 界面截图](screenshot.png)

---

## 这是什么？

**LocalChat** 是一个 Windows 桌面聊天客户端，专门用来跑你电脑上已有的 GGUF 模型。

它自己**不加载模型**，而是把活儿交给 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 `llama-server.exe`：
自动找到 **LM Studio 自带的 Vulkan 后端**，一键启动，然后在自己的界面里跟你聊天。

> 一句话：**界面是我的（很轻），后端是 llama.cpp 的（很快），模型是你 LM Studio 里已经下好的（不用重下）。**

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
| 本地 API | 有 | **有：`http://127.0.0.1:8080/v1`（OpenAI 兼容）** |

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

**局域网 & API**
- 默认监听 `0.0.0.0`：手机 / 别的电脑 / 其它工具可以直接连你这台机器
- 界面显示局域网 API 地址（如 `http://10.129.34.78:8080/v1`），不是 127.0.0.1
- 监听地址可改：`0.0.0.0`（所有网卡）/ `127.0.0.1`（仅本机）/ 任意本机 IP（下拉也能手填，逗号分隔多个）
- 本地 OpenAI 兼容 API：界面一键复制，第三方工具直接连
- 可选 **API Key**：侧栏留空 = 不校验（客户端里随便填个非空值就能用）；填了就真的锁上，请求必须带 `Authorization: Bearer <key>`
- 图片对话：选一张图片发过去（需要 mmproj 视觉投影）

---

## 快速开始

### 方式 A：直接用 exe（推荐）

1. 去 [Releases](../../releases) 下载 `LocalChat.exe`
2. 双击运行（第一次会扫描你的模型，稍等两秒）
3. 左边选模型 → 点 **启动后端** → 等状态变绿「已就绪」→ 开始聊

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
- 侧栏「加载参数」里多了三项：**监听地址**、**性能预设**、**KV 缓存**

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

> 长提示（约 1900 token）时 ubatch 512 反而比 1024 / 2048 快（623 vs 541 / 432 tok/s），所以极速档的 ubatch 固定 512。
> 不用发图时，把「启用视觉投影器」取消勾选可省下 641 MB 显存给 KV / 上下文。

---

## 局域网访问（用 10.x 地址，不用 127.0.0.1）

后端默认带 `--host 0.0.0.0`，即**监听所有网卡**，同一 Wi-Fi 下的设备用你 WLAN 的 `10.x.x.x` 就能连：

- 界面绿色那行就是局域网地址（如 `API: http://10.129.34.78:8080/v1`），点「复制」即可
- 其它设备（手机 / 平板 / 另一台电脑）把 `127.0.0.1` 换成这个地址：
  - `GET http://10.129.34.78:8080/v1/models` 返回 JSON 即说明通了
  - 支持 OpenAI 兼容接口的 App：Base URL 填 `http://10.129.34.78:8080/v1`（模型名随便填）
- 不想被局域网访问：把「监听地址」改成 `127.0.0.1`
- 想只绑某块网卡：填 `10.129.34.78`（逗号分隔多个也行，下拉框也能直接手填）

**防火墙**：首次启动后端若弹「是否允许 llama-server.exe 访问网络」，勾选**专用和公用网络**并允许。或者用管理员 PowerShell 执行一次（本机已经加过这条）：

```powershell
New-NetFirewallRule -DisplayName "LocalChat llama-server (LAN)" -Direction Inbound -Action Allow -Protocol TCP `
  -Program "$env:USERPROFILE\.lmstudio\extensions\backends\llama.cpp-win-x86_64-vulkan-avx2-2.90.0\llama-server.exe" -Profile Any
```

> 安全提醒：监听 `0.0.0.0` 时，同一 Wi-Fi 下任何人都能用你的模型和 API。公共 Wi-Fi 请把监听地址改回 `127.0.0.1`。

---

## 项目结构

```
LocalChat/
├── local_chat.py                 ← 全部代码（单文件，约 1800 行）
├── assets/
│   ├── localchat.ico             ← 程序图标
│   └── localchat.png
├── templates/
│   └── huihui-qwen35-abliterated.jinja   ← Huihui-Qwen3.5 多 system 合并补丁
├── 启动LocalChat.bat             ← 源码方式启动（pythonw，不弹黑框）
├── build.bat                     ← 一键打包 dist\LocalChat.exe
├── screenshot.png
├── LICENSE
└── README.md
```

运行后会在 exe（或脚本）同级目录生成：

```
settings.json      界面设置（含上次选的模型、参数、窗口位置）
server.log         llama-server 的输出日志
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
| API Key 鉴权 | 「API Key」输入框 + `_start_server` | 留空 = 不传 `--api-key`（不校验）；填写则追加 `--api-key <key>`，`server.log` 里会打码成 `***` |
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
- 可选鉴权：填写「API Key」才追加 `--api-key <key>`；`server.log` 的 CMD 行会把 key 打码成 `***`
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
A：后端启动后「API」那行会显示地址（如 `http://127.0.0.1:8080/v1`），点「复制」，在支持 OpenAI 兼容接口的工具里填上即可（模型名随便填，后端只有一个模型）。

**Q：模型列表里没有我的模型？**
A：点「模型目录」把模型所在的文件夹加进去，再点「刷新」。

**Q：别的设备（手机 / 另一台电脑）连不上 `http://10.129.34.78:8080/v1`？**
A：按顺序查：① 界面「监听地址」是不是 `0.0.0.0` 或这个 10.x IP；② 两台设备是不是同一个 Wi-Fi（你的 WLAN 是 `10.129.34.78`，换了网 IP 会变，看界面绿字）；③ Windows 防火墙有没有放行 llama-server.exe（见上面「防火墙」一节，网络类别是「公用」也要放行）；④ 路由器/AP 有没有开「AP 隔离 / 客户端隔离」，开了的话同 Wi-Fi 设备之间不能互访。

**Q：客户端一定要填 API Key，但我没有 key，怎么办？**
A：分两种情况：
- **只是客户端不让留空**：LocalChat 的「API Key」留空时后端根本不校验，客户端里随便填个非空字符串就行（如 `sk-local`、`localchat`、`1234`）；curl 里甚至不用带 `Authorization` 头。
- **想真正加一把锁**（监听 `0.0.0.0` 时推荐）：在侧栏「API Key」填一个你自定的值（如 `sk-home-2026`），**停止并重启后端**。之后所有请求必须带 `Authorization: Bearer sk-home-2026`，否则返回 401；这个 key 只存在你本机 `settings.json` 里，`server.log` 中会打码成 `***`。

**Q：怎么知道 llama.cpp 真的吃满了？**
A：看 `server.log` 第一行 CMD，确认有 `-fa on -b 4096 -ub 512 --prio 2 --poll 100 --cache-reuse 256 -ctk q8_0 -ctv q8_0 -t 8`；生成速度看顶栏 `tok/s`。再往上就得换更小的量化（Q3 / IQ4_XS）或更小的模型了。

---

## License

[MIT](LICENSE) © 2026 axiuci25-lang