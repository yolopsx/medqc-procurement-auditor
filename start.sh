#!/usr/bin/env bash
# medqc-procurement-auditor · 一键启动
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v python3 >/dev/null || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
  printf '%s\n' '需要 Python 3.10 或更新版本。安装后请在终端重新执行 bash start.sh。' >&2
  exit 1
fi

PORT="${MEDQC_PORT:-}"
if [[ -z "$PORT" ]]; then
  PORT="$(python3 - <<'PY'
import socket
for port in range(8761, 8811):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", port)) != 0:
            print(port)
            break
else:
    print(8761)
PY
)"
fi

echo "════════════════════════════════════════════════════════════"
echo "  medqc-procurement-auditor v0.1"
echo "  医疗设备采购参数智能合规审查工作台"
echo "════════════════════════════════════════════════════════════"
echo "  地址： http://127.0.0.1:${PORT}"
echo "  模式： 纯本地离线（无 API Key 也可完整运行）"
echo "  停止： Ctrl+C"
echo "════════════════════════════════════════════════════════════"

exec python3 -m medqc_auditor --port "${PORT}"
