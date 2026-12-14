# AskPaw 0.2 部署与排错

## 启动和升级

完整解压安装包后运行 AskPaw.exe，不需要管理员权限。旧版用户先在托盘退出旧版，再将旧版 data 文件夹复制到新版程序旁。
如果出现“小爪已在运行”，请先从托盘退出旧进程；点 × 并没有退出。
启动器无反应时运行 Start.cmd 查看错误。

## 从连接到第一条真实回答

设置 → Continue with ChatGPT → 官方网页登录并授权套餐 → 回到应用自动读取模型。
顶部出现“可以提问 · 模型名”后，输入一个简短问题，点击发送或 Ctrl+Enter。
完整返回真实回答后才会显示“问答已验证”。已登录不等于已取得模型使用权限。
“检测问答”会发送一条简短真实请求，使用套餐额度；不会充值或切换到 API Key。
如果失败，请点击“复制诊断”，其中不含凭据、邮箱或代理口令。

## 浏览器能用，程序网络失败

浏览器代理扩展未必适用于桌面程序。可在设置填写你现有网络工具提供的 HTTP 代理，保存后重试读取模型。
例如 http://127.0.0.1:7890 只是格式示例，端口以你自己的工具为准；先留空尝试系统代理也可以。
本版不支持 SOCKS，不要关闭证书校验。登录网页使用系统浏览器；模型请求使用程序的代理设置。

## 浏览器右键

设置 → 安装浏览器右键 AskGPT → 导出文件夹。
Chrome 在 chrome://extensions、Edge 在 edge://extensions 开启开发者模式，加载已解压的扩展程序。
选中网页文字后右键 AskGPT。扩展只传选区与来源，不自动发送给模型。
旧版扩展如果与复制过来的 data 使用相同口令通常可继续用；失败时重新导出并加载。
端口占用时先检查旧版是不是还在托盘。

## 跨软件提取

选中文字 → Ctrl+Alt+Q → 松开按键。程序等待修饰键松开后发一次 Ctrl+C，检测是否产生新剪贴板内容，并尽量恢复之前剪贴板。
无选区、不支持复制、图片扫描页、权限级别不同、焦点已改变等情况会失败并提示。不会静默把旧剪贴板当成新选区。
备用：手动 Ctrl+C → Ctrl+Alt+Space。快捷键占用时可用托盘呼出后点原文栏“粘贴”。
没有向所有软件原生右键菜单注入 AskGPT。浏览器右键是配套扩展提供的。

## 数据

data/study.json 保存问答、笔记及设置；data/account.bin 用 Windows DPAPI 加密凭据，只能由原 Windows 用户解密。
同机升级复制整个 data。换电脑请重新登录。分享程序用原始包，不要分享自己的 data 或导出的含本机口令的扩展。
断开连接清除本机凭据；完整撤销授权请在 ChatGPT 设置中操作。

## 源码与回归测试

源码运行要求 Python 3.12 和 requirements.txt 中的依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
python -m unittest discover -s tests -v
```

离线 UI 测试（不登录账号）：

```powershell
$env:ASKPAW_DATA_DIR = "$PWD\qa-test-data"
$env:ASKPAW_QA_DIR = "$PWD\qa-test-images"
python main.py --smoke-test
```

真实授权和推理未在开发环境验证，具体边界见 TEST_REPORT.md。
