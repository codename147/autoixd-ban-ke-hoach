"""Agent giả dành cho kiểm thử cục bộ."""
import json
from pathlib import Path
import subprocess
import sys
import time


def main():
    if "--version" in sys.argv:
        print("1.0")
        return
    if "--cho" in sys.argv:
        tep = Path(sys.argv[-1])
        subprocess.Popen([sys.executable, "-I", "-u", "-B", __file__, "--con", str(tep)],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tep.with_suffix(".bat_dau").touch()
        time.sleep(30)
        return
    if "--con" in sys.argv:
        time.sleep(1.2)
        Path(sys.argv[-1]).touch()
        return
    if "--treo" in sys.argv:
        time.sleep(30)
        return
    if "--hong" in sys.argv:
        print("{?")
        return
    if "--lon" in sys.argv:
        print(" " * (4 * 1024 * 1024 + 10))
        return
    prompt = sys.stdin.buffer.read().decode("utf-8")
    if Path("PROMPT.md").read_text(encoding="utf-8") != prompt:
        raise SystemExit(2)
    if any("nhan_xet" in x or "doi_chieu" in x for x in sys.argv[1:]):
        raise SystemExit(3)
    if "doi_chieu" in prompt:
        dong = json.loads(Path("du_lieu.json").read_text(encoding="utf-8"))["bang_thep"][0]
        kq = {"doi_chieu": [{"cau_kien": dong["ck"], "so_hieu": dong["sh"], "d": dong["d"],
                            "chi_tieu": "chieu_dai", "theo_bang": dong["L"], "theo_ban_ve": 3700,
                            "trang": 1, "vung": [0.1, 0.2, 0.3, 0.4],
                            "do_tin_cay": "cao", "ghi_chu": "Kết quả thử."}]}
    else:
        kq = {"nhan_xet": [{"muc_do": "can_nhac", "tieu_de": "Điều kiện ghép",
                           "chi_tiet": "Thử ngưỡng chiều dài lớn hơn.", "doi_tuong": "Cấu kiện 1",
                           "goi_y": {"loai": "dat_dieu_kien", "tham_so": {
                               "noi_dai_hon_mm": 4000, "toi_da_moi_ghep": 10, "ten_cong_trinh": "Mẫu",
                           }}}]}
    print(json.dumps(kq))


if __name__ == "__main__":
    main()
