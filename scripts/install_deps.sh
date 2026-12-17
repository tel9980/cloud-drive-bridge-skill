#!/usr/bin/env bash
# 安装桥接服务的 Python 依赖（不进 git 的 vendor/ 目录，由本脚本现场生成）。
# 用法：bash scripts/install_deps.sh
# 需要 Python 3.10+ 与 pip。全部依赖装到 scripts/vendor/，不污染系统环境。
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENDOR="$HERE/vendor"
OSS_LIB="$VENDOR/lib/oss2"

echo "[1/3] 安装 py115（115 网盘 Web API 客户端，MIT，deadblue/py115）及运行依赖..."
python3 -m pip install --disable-pip-version-check -q --target "$VENDOR" \
  "py115==0.1.1" "httpx>=0.27" "typing_extensions>=4"

echo "[2/3] 安装 oss2 及其依赖到一个独立子目录（115 上传走 OSS 直传）..."
python3 -m pip install --disable-pip-version-check -q --target "$OSS_LIB" \
  "oss2==2.19.1"

echo "[3/3] 给 py115 打 Python 3.11 兼容补丁（get_original_bases 是 3.12 才有的）..."
SHIM="$VENDOR/py115/lowlevel/client/_base.py"
if [ -f "$SHIM" ]; then
  python3 - "$SHIM" <<'PY'
import sys
p = sys.argv[1]
s = open(p, encoding="utf-8").read()
if "get_original_bases" in s and "Python 3.11 shim" not in s:
    s = s.replace(
        "from types import get_original_bases",
        "try:\n    from types import get_original_bases\nexcept ImportError:  # Python 3.11 shim\n    def get_original_bases(cls):\n        return getattr(cls, '__orig_bases__', ())",
        1,
    )
    open(p, "w", encoding="utf-8").write(s)
    print("  已打补丁")
else:
    print("  无需补丁（已处理或版本不同）")
PY
fi

echo "完成。依赖装在：$VENDOR（约 70MB，已在 .gitignore 中，不会进 git）。"
echo "现在可以：cp config.example.json config.json 填好 Cookie，然后 python3 scripts/bridge_server.py"
