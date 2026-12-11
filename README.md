# mc-server-tester

Công cụ kiểm tra trạng thái (**Server Status Inspector**) và kiểm thử tải đa luồng (**Multi-Core Async Load Benchmark**) cho máy chủ Minecraft, hỗ trợ giao diện đồ họa hiện đại (**PyQt6**) và dòng lệnh (**CLI thuần stdlib**).

> **Lưu ý:** Chỉ sử dụng cho các máy chủ Minecraft bạn sở hữu hoặc được cấp phép kiểm thử.

---

## Tính năng chính

- **Minecraft Server Status Inspector**
  - Hỗ trợ **Java Edition** (Modern 1.7+ Server List Ping, tự động fallback Legacy 1.6) và **Bedrock Edition** (RakNet UDP).
  - Tự động phân giải **DNS SRV** (`_minecraft._tcp.<domain>`) có TTL cache.
  - Hiển thị Favicon 64×64, MOTD chuẩn màu Minecraft (`§` & RGB Hex), độ trễ TCP/Ping, Version/Protocol, Players Online/Max, Player Sample, tự động làm mới (`5s`) và xuất JSON.
  - **Watchlist**: Ping kiểm tra song song nhiều server cùng lúc.
- **Multi-Core Load Benchmark Engine**
  - **4 chế độ giao thức**: `status` (SLP + Ping/Pong), `login` (Handshake + Login Start 1.8–1.21.x + xử lý `Set Compression` zlib), `tcp` (Hold/Junk), `legacy` (1.6 Ping).
  - **4 thuật toán điều phối tải (`--profile`)**: `constant` (ổn định), `step` (tăng bậc thang 25%→50%→75%→100% tìm ngưỡng nghẽn), `spike` (đột biến & đo hồi phục), `wave` (dao động hình sin).
  - **Kiến trúc hiệu năng cao**: Multi-thread event-loop sharding (`--threads`), kho gói tin đóng gói sẵn `4,096` login bursts & `1,024` ping frames (`O(1)` không cấp phát bộ nhớ trong vòng lặp nóng), DNS round-robin multi-IP, `SlotRateLimiter` `O(1)`, `LatencyHistogram` `O(1)` gộp đa luồng không khóa và **Adaptive SOCKS5 Proxy Pool** tự động cách ly proxy lỗi.
  - **8 Preset tích hợp sẵn**: Chọn nhanh trên GUI hoặc qua `--preset` / `--list-presets` trên CLI.

---

## Yêu cầu hệ thống

- **Python 3.8+** (khuyến nghị Python 3.11+).
- **Chế độ CLI**: Không cần cài thêm thư viện ngoài (100% Python Standard Library).
- **Chế độ GUI**: Cần cài `PyQt6`:
  ```bash
  pip install -r requirements.txt
  ```

---

## Cách chạy

### 1. Mở giao diện đồ họa (GUI)
```bash
python mcstress.py
# hoặc
python -m mc_server_tester
```

### 2. Chế độ dòng lệnh (CLI)
```bash
# Xem danh sách 8 Preset tích hợp sẵn
python mcstress.py --list-presets

# Chạy trực tiếp bằng Preset (có thể ghi đè thêm cờ như -d, --rate, --threads)
python mcstress.py -H 127.0.0.1 --preset capacity_step
python mcstress.py -H 127.0.0.1 --preset login_join_surge -d 20

# Kiểm tra trạng thái Java / Bedrock server
python mcstress.py --check -H mc.hypixel.net
python mcstress.py --check --bedrock -H play.lbsg.net -p 19132

# Kiểm thử tải đa luồng tùy chỉnh (4 luồng event-loop, profile bậc thang)
python mcstress.py -H 127.0.0.1 -p 25565 -m status --profile step -t 4 -c 300 -d 40 --rate 2000 --ping

# Xem toàn bộ tùy chọn CLI
python mcstress.py --help
```

---

## Cấu trúc dự án

```text
.
├── mcstress.py              # Entrypoint chính (GUI mặc định hoặc CLI)
├── proxies.txt              # Danh sách SOCKS5 proxy mẫu (host:port)
├── requirements.txt         # Phụ thuộc GUI (PyQt6>=6.6.0)
└── mc_server_tester/
    ├── __main__.py          # Hỗ trợ chạy qua `python -m mc_server_tester`
    ├── cli.py               # Giao diện dòng lệnh & xuất JSON
    ├── models.py            # Dataclasses & hằng số giao thức
    ├── presets.py           # Thư viện 8 Preset cấu hình kiểm thử tải
    ├── protocol/            # VarInt, packets, buffered connection, MOTD, DNS SRV
    ├── net/                 # Multi-IP TCP connector & Adaptive SOCKS5 pool
    ├── core/                # Multi-thread engine, Load Profiles, Limiter, Histogram
    └── gui/                 # Giao diện PyQt6 (theme, workers, widgets, pages)
```
