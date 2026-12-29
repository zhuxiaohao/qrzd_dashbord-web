# -*- coding: utf-8 -*-
"""轻量 .env 加载器（仅补齐尚未设置的环境变量，不覆盖已有值）。"""
import os
import sys

_LOADED = False


def load_dotenv_once(env_path=None):
    """读取 dashbord-web/.env（幂等，进程内默认只加载一次）。"""
    global _LOADED
    is_default = env_path is None
    if _LOADED and is_default:
        return
    if is_default:
        env_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            ".env",
        )
    if not os.path.isfile(env_path):
        if is_default:
            _LOADED = True
        return
    try:
        with open(env_path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key, val = key.strip(), val.strip()
                if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
                    val = val[1:-1]
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception as ex:
        print(f"[WARN] env_loader: 读取 {os.path.basename(str(env_path))} 失败 ({type(ex).__name__})", file=sys.stderr, flush=True)
    finally:
        _LOADED = True
