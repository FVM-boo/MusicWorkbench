"""支持 ``python -m music_automation <command>``。"""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
