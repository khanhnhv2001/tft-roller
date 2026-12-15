# TFT Roller

Tự bấm D để roll, và dừng lại kêu một tiếng khi shop có tướng bạn cần. Bạn tự click mua.

> **Rủi ro:** tự động hóa thao tác vi phạm điều khoản của Riot, tài khoản có thể bị khóa. Tool không có phần né anti-cheat. Khi TFT đang mở, Windows từ chối chuột giả lập (gần như chắc chắn do Vanguard), nên tool không tự mua.

## Cài đặt

Cần Windows và [uv](https://docs.astral.sh/uv/). Trong thư mục dự án:

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
```

## Dùng lần đầu

### 1. Kiểm tra tọa độ

Tọa độ có sẵn đã được đo trên client TFT riêng, cửa sổ 1366x768. Bạn chỉ cần bước này khi dùng độ phân giải hay tỷ lệ màn hình khác, hoặc khi game đổi giao diện. Vào một trận, để shop hiện và có vài tướng trên hàng chờ, rồi chạy:

```powershell
.venv\Scripts\python capture_templates.py --overlay
```

Chuyển sang game trong 3 giây. Mở `debug\overlay.png` và kiểm tra:

| Khung | Phải nằm ở |
|---|---|
| Vàng | Trọn từng thẻ trong 5 ô shop |
| Xanh dương nhạt | Phần tranh của thẻ, không dính tên, giá và viền |
| Xanh lá (`trong`) hoặc đỏ (`co`) | 9 ô hàng chờ, mỗi ô 2 khung: thanh máu ở trên, thân tướng ở dưới. Đỏ là ô có tướng |
| Tím | Nút Đổi Lại |

Nếu lệch, sửa số trong `tft_roller\config.py`. Thước đo trên ảnh ghi sẵn theo chuẩn 1920x1080, nên chép thẳng được. 

Nếu khung đúng chỗ mà hàng chờ vẫn nhận sai:

- Giai đoạn chuẩn bị (tướng có thanh máu): chỉnh `HEALTH_HSV_LOW` và `HEALTH_HSV_HIGH`.
- Lúc giao tranh (game ẩn thanh máu): chỉnh `BODY_MIN_EDGES`. Tăng nếu tool báo đầy quá sớm, giảm nếu tool không nhận ra hàng chờ đầy.

### 2. Ảnh mẫu

`templates\` đã có sẵn 94 tướng của Mùa 19 (Prismatic Tour), nên bạn có thể bỏ qua bước này. Chỉ cần tự cắt khi tool không nhận ra một tướng, hoặc khi sang mùa mới:

```powershell
.venv\Scripts\python capture_templates.py
```

Bấm **Chụp**, quay lại game, điền tên dưới từng ảnh rồi bấm **Lưu**. Ô để trống được bỏ qua. Nếu sửa tọa độ `SHOP_ART` sau bước này, hãy cắt lại ảnh.

### 3. Chạy

```powershell
.venv\Scripts\python main.py
```

1. Nhập tên tướng, ví dụ `Jinx, Vi, Ekko`.
2. Trong game, lúc shop đang hiện, bấm **F1**. Tool bắt đầu bấm D.
3. Gặp tướng cần tìm, tool dừng và kêu. Panel ghi tên tướng và số ô.
4. Click mua, rồi bấm **F1** để roll tiếp. Nếu shop vẫn còn tướng cần tìm thì tool không roll; muốn bỏ qua thì tự bấm D.

Bấm F1 lúc đang roll để dừng ngay. Tool **roll tới khi hết vàng** nếu không gặp tướng nào, nên hãy canh số vàng muốn giữ.

## Thư mục `templates/`

```
templates/
├── Jinx.png
├── Jinx_2.png     ảnh thứ hai của Jinx (không bắt buộc)
├── Kai'Sa.png
└── Vi.png
```

- Tên file là tên bạn nhập trên panel. Không phân biệt hoa thường, dấu cách và dấu nháy: `kaisa` khớp với `Kai'Sa.png`.
- Akali có hai bản: nhập `Akali KDA` hoặc `Akali True Damage`.
- Tool chỉ so phần bên phải của tranh, vì nửa trái bị chữ tộc/hệ che.
- Ảnh PNG 168x94 pixel, cắt theo chuẩn 1920x1080. Công cụ ở bước 2 tự làm việc này ở mọi độ phân giải.
- Tướng đổi tranh khi sang mùa mới thì phải cắt lại.

## Khi nào tool tự dừng

- Shop có tướng trong danh sách.
- Hàng chờ đầy 9/9.
- Bấm D 3 lần mà shop không đổi. Thường là hết vàng.
- Shop bị ẩn: đi chợ, chọn Nâng Cấp, đang kéo tướng để bán.
- Game không còn ở phía trước, hoặc cửa sổ game bị di chuyển hay đổi kích thước.
- Chuột ở góc trái trên của màn hình (ngắt khẩn cấp).

## Lưu ý

- Game chạy dạng cửa sổ hoặc borderless đều được, nhưng phải nằm trọn trong màn hình. Giữ `UI Scale` trong game ở mặc định.
- Đừng để panel che shop hoặc hàng chờ, và đừng di chuột vào thẻ hay nút khi tool đang chạy: bảng mô tả hiện ra sẽ che hàng chờ.
- Nếu game chạy quyền Administrator thì tool cũng phải chạy quyền đó, nếu không Windows chặn input.
- UniKey để chế độ tiếng Việt vẫn dùng được: tool tự tránh lỗi `dd` thành `đ`.
- F1 bị tool chiếm khi panel đang mở. Đổi phím bằng `HOTKEY_VK` và `HOTKEY_NAME`.

## Kiểm thử

```powershell
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
