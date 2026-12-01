#!/bin/zsh
set -e
unsetopt BG_NICE
cd -- "${0:A:h}"

if ! command -v python3 >/dev/null; then
  print -u2 "需要 Python 3，请先安装后再启动。"
  read '?按回车退出。'
  exit 1
fi
reader_python=python3
if ! python3 -c 'import bs4' >/dev/null 2>&1; then
  python3 -m venv .venv
  reader_python=.venv/bin/python
  "$reader_python" -m pip install -r requirements.txt
fi

reader_url=http://127.0.0.1:8765
if ! curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  if [[ -d /Applications/Ollama.app ]]; then
    open -a Ollama
  elif command -v ollama >/dev/null; then
    reader_ollama_log="$(mktemp -t article-lens-ollama)"
    ollama serve >"$reader_ollama_log" 2>&1 &
    reader_ollama_pid=$!
  else
    print "没有发现 Ollama。安装并启动 Ollama 后，可以在网页里刷新模型。"
  fi
fi

"$reader_python" server.py &
reader_pid=$!
finish_reader() {
  kill "$reader_pid" 2>/dev/null || true
  if [[ -n "${reader_ollama_pid:-}" ]]; then
    kill "$reader_ollama_pid" 2>/dev/null || true
    rm -f -- "$reader_ollama_log"
  fi
}
trap finish_reader EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
for attempt in {1..40}; do
  kill -0 "$reader_pid" 2>/dev/null || break
  if curl --noproxy '*' -fsS --max-time 1 "$reader_url/" >/dev/null 2>&1; then
    open "$reader_url/"
    wait "$reader_pid"
    exit $?
  fi
  sleep 0.2
done
print -u2 "本机阅读器启动失败，请查看上方信息。"
read '?按回车退出。' || true
exit 1
