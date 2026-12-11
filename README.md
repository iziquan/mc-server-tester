# mc-server-tester

Công cụ kiểm tra trạng thái (**Server Status Inspector**) và kiểm thử tải (**Async Load Benchmark**) cho máy chủ Minecraft, hỗ trợ cả giao diện đồ họa hiện đại (**PyQt6**) và dòng lệnh (**CLI thuần stdlib**).

> **Lưu ý:** Chỉ sử dụng cho các máy chủ Minecraft bạn sở hữu hoặc được cấp phép kiểm thử.

---

## Tính năng chính

- **Minecraft Server Status Inspector**
  - Hỗ trợ **Java Edition** (Modern 1.7+ Server List Ping, tự động fallback Legacy 1.6) và **Bedrock Edition** (RakNet UDP).
  - Tự động phân giải **DNS SRV** (`_minecraft._tcp.<domain>`) có TTL cache.
  - Hiển thị Favicon 64×64, MOTD chuẩn màu Minecraft (`§` & RGB Hex), độ trễ TCP/Ping, Version/Protocol, Players Online/Max, Player Sample, tự động làm mới (`5s`) và xuất JSON.
  - **Watchlist**: Ping kiểm tra song song nhiều server cùng lúc.
- **Load / Stress Benchmark Engine**
  - Hỗ trợ 4 chế độ: `status` (Server List Ping + Ping/Pong), `login` (Handshake + Login Start 1.8–1.21.x + xử lý `Set Compression` zlib), `tcp` (Hold/Junk), `legacy` (1.6 Ping).
  - Tối ưu hiệu năng cao: pre-resolve DNS, `TCP_NODELAY`, gộp gói tin (coalesced frames), `SlotRateLimiter` `O(1)`, `LatencyHistogram` `O(1)` đo `min / avg / p50 / p95 / p99 / max`, hỗ trợ `ramp-up` và danh sách **SOCKS5 proxy**.
  - Giao diện PyQt6 Dark Theme với biểu đồ throughput realtime (`QPainter`) và bảng phân loại lỗi.

---

## Yêu cầu hệ thống

- **Python 3.8+** (khuyến nghị Python 3.11+ để tận dụng `asyncio.timeout`).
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
# Kiểm tra trạng thái Java / Bedrock server
python mcstress.py --check -H mc.hypixel.net
python mcstress.py --check --bedrock -H play.lbsg.net -p 19132

# Kiểm thử tải Server List Ping (giới hạn 500 req/s trong 30s)
python mcstress.py -H 127.0.0.1 -p 25565 -c 150 -d 30 -m status --rate 500 --ping

# Kiểm thử tải Login (tăng dần kết nối trong 5s)
python mcstress.py -H 127.0.0.1 -p 25565 -c 100 -d 30 -m login --rate 300 --ramp 5

# Kiểm thử TCP giữ kết nối 2s & xuất báo cáo JSON
python mcstress.py -H 127.0.0.1 -p 25565 -c 200 -d 20 -m tcp --hold 2 --output result.json

# Chạy qua danh sách SOCKS5 proxy
python mcstress.py -H 127.0.0.1 -c 50 -d 30 -m status --proxy-file proxies.txt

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
    ├── protocol/            # VarInt, packets, buffered connection, MOTD, DNS SRV
    ├── net/                 # Pre-resolved TCP connector & SOCKS5 client
    ├── core/                # Status checker, SlotRateLimiter, LatencyHistogram, engine
    └── gui/                 # Giao diện PyQt6 (theme, workers, widgets, pages)
```
