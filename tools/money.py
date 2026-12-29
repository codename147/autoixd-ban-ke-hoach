"""Số thập phân, phép tính tiền và làm tròn VND."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

GIOI_HAN_CHU_SO = 1024
GIOI_HAN_SO_MU = 1024


def so_thap_phan(x: str | int | float | Decimal) -> Decimal:
    """Đọc một số hữu hạn từ dạng thập phân, chấp nhận dấu phẩy thập phân."""
    try:
        if isinstance(x, str):
            x = x.strip().replace(",", ".")
        so = x if isinstance(x, Decimal) else Decimal(str(x))
    except InvalidOperation as ex:
        raise ValueError("Số tiền không hợp lệ") from ex
    if not so.is_finite():
        raise ValueError("Số tiền phải hữu hạn")
    thanh_phan = so.as_tuple()
    if (len(thanh_phan.digits) > GIOI_HAN_CHU_SO
            or abs(thanh_phan.exponent) > GIOI_HAN_SO_MU
            or abs(so.adjusted()) > GIOI_HAN_SO_MU):
        raise ValueError("Số tiền vượt giới hạn chữ số hoặc số mũ")
    return so


def cong(*cac_so) -> Decimal:
    """Cộng chính xác, kể cả khi các toán hạng có số chữ số rất khác nhau."""
    so = [so_thap_phan(x) for x in cac_so]
    if not so:
        return Decimal(0)
    so_mu_nho = min(x.as_tuple().exponent for x in so)
    with localcontext() as context:
        so_chu_so = max(x.adjusted() for x in so) - so_mu_nho + 1
        context.prec = max(context.prec, so_chu_so + len(str(len(so))))
        return sum(so[1:], so[0])


def nhan(a, b) -> Decimal:
    a, b = so_thap_phan(a), so_thap_phan(b)
    with localcontext() as context:
        context.prec = max(context.prec, len(a.as_tuple().digits) + len(b.as_tuple().digits))
        return a * b


def ty_le(a, b) -> Decimal:
    """Tính tỷ lệ a/b ở độ chính xác tối thiểu 28 chữ số có nghĩa."""
    a, b = so_thap_phan(a), so_thap_phan(b)
    with localcontext() as context:
        context.prec = max(context.prec, 28, len(a.as_tuple().digits) + len(b.as_tuple().digits))
        return a / b


def vat(x, thue_suat) -> Decimal:
    """Tính số tiền thuế. Thuế suất dùng dạng tỷ số, ví dụ 0.1 cho 10%."""
    return nhan(x, thue_suat)


def lam_tron(x: str | int | float | Decimal, n: int = 0) -> Decimal:
    """Làm tròn như Excel ROUND, kể cả khi n âm."""
    so = so_thap_phan(x)
    with localcontext() as context:
        context.prec = max(context.prec, so.adjusted() + n + 2)
        return so.quantize(Decimal((0, (1,), -n)), rounding=ROUND_HALF_UP)


def vnd(x: str | int | float | Decimal) -> int:
    return int(lam_tron(x))


def chu_so(x: str | int | float | Decimal) -> str:
    return f"{vnd(x):,}".replace(",", ".")
