# 双语阅览室

将公开文章或粘贴的正文整理成中英文逐段对照阅读页。清理导航、分享、推荐和评论等网页组件，保留提取到的全部正文、顺序和出处。生成结果可下载为独立 HTML，或保存为可在同一阅读器中重新打开的 JSON。

## 在 Mac 上运行

1. 双击 `Start.command`，或在项目目录执行 `./Start.command`。如果当前 Python 缺少 Beautiful Soup，启动器会创建项目内的虚拟环境并安装依赖。
2. 浏览器会打开 [本机阅读器](http://127.0.0.1:8765/)。选择 Ollama 中已安装的文本模型，或选择 OpenAI API 并填写密钥和模型 ID。也可使用启动服务时的环境变量 `OPENAI_API_KEY`。检测到 `qwen3.8:27b-q8-cn` 时会优先用它。
3. 输入文章链接，点击「生成阅读页」。每一段成功翻译后都会立即显示。
4. 原网页依赖登录或脚本渲染时，可以填备用正文链接，或粘贴你有权处理的正文。X 帖子会先尝试原站，再尝试公开存档。原文和实际读取地址分别显示。

也可以先启动 Ollama，在项目中执行 `python3 -m pip install -r requirements.txt` 后运行 `python3 server.py`。使用虚拟环境时，在同一环境中执行这两条命令。关闭启动器或按 Ctrl+C 可停止阅读器。生成数据保存在当前浏览器页面中，刷新之前请先下载。

## 发布帖子

公开站点只发布 `docs/` 内的文章。首页是在线阅读索引，点击标题进入文章。新增帖子放在 `docs/posts/<文章名>/index.html`，并在 `docs/index.html` 的表格中添加文章链接、作者、版本、原帖日期和出处。本机生成器的前端位于 `local_web/`，由 `server.py` 提供。

## 验证

在项目目录执行 `python3 -m unittest discover -s tests -v` 和 `node --check local_web/app.js`。
