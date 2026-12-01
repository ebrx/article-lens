# 双语阅览室

将公开文章或粘贴的正文整理成中英文逐段对照阅读页。清理导航、分享、推荐和评论等网页组件，保留提取到的全部正文、顺序和出处。生成结果可下载为独立 HTML，或保存为可在同一阅读器中重新打开的 JSON。

## 在 Mac 上运行

1. 双击 `Start.command`，或在项目目录执行 `./Start.command`。如果当前 Python 缺少 Beautiful Soup，启动器会创建项目内的虚拟环境并安装依赖。
2. 浏览器会打开 [本机阅读器](http://127.0.0.1:8765/)。选择 Ollama 中已安装的文本模型，或选择 OpenAI API 并填写密钥和模型 ID。也可使用启动服务时的环境变量 `OPENAI_API_KEY`。检测到 `qwen3.8:27b-q8-cn` 时会优先用它。
3. 输入文章链接，点击「生成阅读页」。每一段成功翻译后都会立即显示。
4. 原网页依赖登录或脚本渲染时，可以填备用正文链接，或粘贴你有权处理的正文。X 帖子会先尝试原站，再尝试公开存档。原文和实际读取地址分别显示。

也可以先启动 Ollama，在项目中执行 `python3 -m pip install -r requirements.txt` 后运行 `python3 server.py`。使用虚拟环境时，在同一环境中执行这两条命令。关闭启动器或按 Ctrl+C 可停止阅读器。生成数据保存在当前浏览器页面中，刷新之前请先下载。

## 放到 GitHub Pages 或个人站

- 独立仓库可把 Pages 的发布来源设成分支 `main` 下的 `/docs`。GitHub Pages 的 [发布来源设置](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site) 有对应步骤。
- 已有个人站可把 `docs/` 内的文件原样放在一个子目录，例如 `/reader/`。
- 线上页面可以打开保存的 `.reader.json` 阅读文件。粘贴新链接后会转到本机生成器，需要先在当前设备上启动本机服务；转过去会自动填入链接，再点击生成。
- 输入的文章、Ollama 数据和生成结果均无需上传到 GitHub。公开分享某篇阅读稿时，仅发布你有权转载的内容。

## 验证

运行 `python3 -m unittest discover -s tests -v`，`node --check docs/app.js`。后端测试使用本地样例和模拟模型响应，无需网络和 Ollama。

首页提供 Addy Osmani 首篇原文的阅读入口。GitHub Pages 发布目录为 main 分支的 /docs。OpenAI 密钥在本机使用。
