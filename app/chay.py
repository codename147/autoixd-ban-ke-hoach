"""Chạy AutoIXD trên máy cục bộ."""
import argparse
import socket
import sys
import webbrowser
from pathlib import Path
from threading import Timer

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.may_chu import tao_may_chu


def _mo_may_chu(cong):
    """Mở ở cổng yêu cầu; cổng bận thì thử 9 cổng kế tiếp."""
    loi = OSError("Không còn cổng trống.")
    for thu in [0] if cong == 0 else range(cong, min(cong + 10, 65536)):
        if thu:
            # Windows có thể cho bind đè lên cổng đang có người nghe, nên hỏi thử trước.
            with socket.socket() as s:
                s.settimeout(0.3)
                if s.connect_ex(("127.0.0.1", thu)) == 0:
                    continue
        try:
            return tao_may_chu(thu)
        except OSError as exc:
            loi = exc
    raise loi


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cong", type=int, default=8765)
    parser.add_argument("--mo", action="store_true", help="Mở trình duyệt mặc định")
    args = parser.parse_args()
    if not 0 <= args.cong <= 65535:
        parser.error("Cổng phải nằm trong khoảng 0–65535.")
    try:
        with _mo_may_chu(args.cong) as server:
            dia_chi = f"http://127.0.0.1:{server.server_port}/#phien={server.ung_dung.token}"
            print(f"AutoIXD · {dia_chi}", flush=True)
            if args.mo:
                mo = Timer(0.15, webbrowser.open, args=(dia_chi,))
                mo.daemon = True
                mo.start()
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except OSError:
        print("Không thể khởi động máy chủ. Hãy kiểm tra cổng và quyền truy cập.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
