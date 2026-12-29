"""Kiểm file theo hợp đồng dữ liệu hạng mục v1.0.

Dùng: python -I -u validate.py <file.json> [...]   (mã thoát 0 = đạt, 1 = có lỗi)
Ngoài schema còn kiểm: id không trùng, cong_thuc tính ra đúng khoi_luong (sai số tương đối 0,1%).
Cần: jsonschema.
"""
import ast
import json
import math
import operator
import sys
from decimal import Decimal, DecimalException, Subnormal, localcontext
from pathlib import Path

from jsonschema import Draft202012Validator, validators

_GOC_REPO = str(Path(__file__).resolve().parents[2])
if _GOC_REPO not in sys.path:
    sys.path.insert(0, _GOC_REPO)

from tools.money import GIOI_HAN_CHU_SO, GIOI_HAN_SO_MU, so_thap_phan

SCHEMA = json.loads((Path(__file__).with_name("hang_muc.schema.json")).read_text(encoding="utf-8"))
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_SAI_SO = Decimal("0.001")
_MOC_NHO_NHAT = Decimal("1e-9")


def _la_so_nguyen(kiem_kieu, so):
    if isinstance(so, Decimal):
        return so.is_finite() and so == so.to_integral_value()
    return Draft202012Validator.TYPE_CHECKER.is_type(so, "integer")


_VALIDATOR = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine("integer", _la_so_nguyen),
)(SCHEMA)


def _khong_huu_han(gia_tri):
    raise ValueError(f"Số JSON không hợp lệ: {gia_tri}")


def doc_json(noi_dung):
    return json.loads(noi_dung, parse_float=so_thap_phan, parse_constant=_khong_huu_han)


def xuat_json(du_lieu, *, indent=None):
    """Tuần tự hóa Decimal thành số JSON với toàn bộ chữ số."""
    def xuat(gia_tri, bac):
        if isinstance(gia_tri, Decimal):
            return str(so_thap_phan(gia_tri))
        if isinstance(gia_tri, dict):
            mo, dong = "{", "}"
            muc = [json.dumps(k, ensure_ascii=False) + ": " + xuat(v, bac + 1)
                   for k, v in gia_tri.items()]
        elif isinstance(gia_tri, (list, tuple)):
            mo, dong = "[", "]"
            muc = [xuat(v, bac + 1) for v in gia_tri]
        else:
            return json.dumps(gia_tri, ensure_ascii=False, allow_nan=False)
        if not muc or indent is None:
            return mo + ", ".join(muc) + dong
        le = "\n" + " " * (indent * (bac + 1))
        return mo + le + ("," + le).join(muc) + "\n" + " " * (indent * bac) + dong

    return xuat(du_lieu, 0)


def tinh_thap_phan(bieu_thuc: str) -> Decimal:
    """Tính biểu thức số học trong giới hạn kích thước đã định."""
    if len(bieu_thuc) > 4096:
        raise ValueError("công thức vượt giới hạn độ dài")
    van_ban = bieu_thuc.replace("^", "**").replace(",", ".")
    cay = ast.parse(van_ban, mode="eval")
    cac_dong = van_ban.encode("utf-8").splitlines()
    if sum(1 for _ in ast.walk(cay)) > 128:
        raise ValueError("công thức vượt giới hạn số nút")

    def ev(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            if type(n.value) is int:
                return +Decimal(n.value)
            so = cac_dong[n.lineno - 1][n.col_offset:n.end_col_offset].decode("ascii")
            return +Decimal(so.replace("_", ""))
        if isinstance(n, ast.Name) and n.id == "pi":
            return Decimal(str(math.pi))
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            trai, phai = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Pow) and abs(phai) > 1000:
                raise ValueError("lũy thừa vượt giới hạn số mũ")
            return _OPS[type(n.op)](trai, phai)
        if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
            return _OPS[type(n.op)](ev(n.operand))
        raise ValueError(f"không cho phép: {type(n).__name__}")

    try:
        with localcontext() as context:
            context.prec = GIOI_HAN_CHU_SO
            context.Emax, context.Emin = 308, -308
            context.traps[Subnormal] = True
            return ev(cay.body)
    except DecimalException as ex:
        raise ValueError("công thức vượt miền tính toán hoặc có phép tính không hợp lệ") from ex


def tinh(bieu_thuc: str) -> float:
    """Trả về kết quả dạng float cho các luồng dùng số gần đúng."""
    so = float(tinh_thap_phan(bieu_thuc))
    if not math.isfinite(so):
        raise ValueError("công thức vượt miền số hữu hạn")
    return so


def khoi_luong_khop(gia_tri, khoi_luong):
    with localcontext() as context:
        context.prec = 2 * GIOI_HAN_SO_MU + 10
        return abs(gia_tri - khoi_luong) <= _SAI_SO * max(abs(gia_tri), abs(khoi_luong), _MOC_NHO_NHAT)


def kiem(du_lieu: dict) -> list[str]:
    loi = []
    for e in sorted(_VALIDATOR.iter_errors(du_lieu), key=lambda e: list(e.absolute_path)):
        vitri = "/".join(str(p) for p in e.absolute_path) or "(gốc)"
        loi.append(f"{vitri}: {e.message}")
    hm = du_lieu.get("hang_muc") if isinstance(du_lieu, dict) else None
    if not isinstance(hm, list):
        return loi
    thay = {}
    for i, h in enumerate(hm):
        if not isinstance(h, dict):
            continue
        hid = h.get("id")
        if isinstance(hid, str):
            if hid in thay:
                loi.append(f"hang_muc/{i}/id: trùng với hang_muc/{thay[hid]} ('{hid}')")
            else:
                thay[hid] = i
        ct, kl = h.get("cong_thuc"), h.get("khoi_luong")
        if isinstance(kl, (int, float, Decimal)) and not isinstance(kl, bool):
            try:
                kl = so_thap_phan(kl)
            except ValueError as ex:
                loi.append(f"hang_muc/{i}/khoi_luong: {ex}")
                continue
        if isinstance(ct, str) and isinstance(kl, Decimal):
            try:
                v = tinh_thap_phan(ct)
                if not khoi_luong_khop(v, kl):
                    loi.append(f"hang_muc/{i}/khoi_luong: {kl} lệch cong_thuc '{ct}' = {v:.6g}")
            except (ValueError, SyntaxError) as ex:
                loi.append(f"hang_muc/{i}/cong_thuc: không tính được ('{ct}'): {ex}")
    return loi


def main(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    if not argv:
        print(__doc__)
        return 2
    co_loi = False
    for p in argv:
        try:
            loi = kiem(doc_json(Path(p).read_bytes()))
        except (OSError, ValueError) as ex:
            loi = [str(ex)]
        print(f"{p}: {'ĐẠT' if not loi else str(len(loi)) + ' lỗi'}")
        for x in loi:
            print("  -", x)
        co_loi |= bool(loi)
    return 1 if co_loi else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
