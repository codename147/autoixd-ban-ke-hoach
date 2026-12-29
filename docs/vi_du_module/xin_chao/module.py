def xu_ly(ctx, phuong_thuc, duong_dan, du_lieu):
    if (phuong_thuc, duong_dan) == ("GET", "/chao"):
        return 200, {"loi_chao": "Xin chào từ AutoIXD!"}
    return 404, {"loi": "Không tìm thấy địa chỉ yêu cầu."}
