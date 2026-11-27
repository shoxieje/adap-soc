# Triển khai NVIDIA Triton Inference Server (gRPC + BLS) cho Hệ thống eKYC

Tài liệu này mô tả đầy đủ kiến trúc, cách kiểm tra thiết bị & cài công cụ còn thiếu, cách bật/tắt linh hoạt giữa **Local ONNX Runtime (cách cũ)** và **NVIDIA Triton Inference Server (cách mới)**, cùng hướng dẫn chi tiết theo **4 kịch bản chạy** (không có Triton / có Triton × Development / Production) và quy trình chuyển code sang máy khác.

> **Quy ước đường dẫn trong tài liệu:** `<REPO_ROOT>` là thư mục gốc chứa repo (ví dụ `E:\Personal_BuildPhase\P-163` trên Windows hoặc `/srv/P-163` trên Linux). Mọi khối lệnh đều ghi rõ bạn cần mở PowerShell/Terminal ở thư mục nào.

---

## 1. NVIDIA Triton Inference Server là gì? Làm được gì?

**NVIDIA Triton Inference Server** là máy chủ chuyên dụng mã nguồn mở do NVIDIA phát triển để phục vụ suy luận (inference) mô hình AI ở quy mô production. Thay vì nhúng trực tiếp model AI vào tiến trình web/worker Python, Triton tách AI thành một microservice độc lập giao tiếp qua **gRPC** (cổng `8001`), **HTTP/REST** (cổng `8000`) và xuất **Prometheus Metrics** (cổng `8002`).

Những khả năng chính mà dự án đang tận dụng từ Triton:
1. **Đa backend trong cùng một server:** Chạy song song cả mô hình Deep Learning (`onnxruntime_onnx`) lẫn mã tiền/hậu xử lý OpenCV/Python (`python` backend) trên cùng một địa chỉ `localhost:8001`.
2. **Dynamic Batching (`dynamic_batching`):** Tự động gom nhiều request đơn lẻ (hoặc nhiều frame khuôn mặt/anti-spoofing) trong một cửa sổ thời gian micro-giây thành batch lớn để tối ưu CPU SIMD hoặc Tensor Core GPU.
3. **Business Logic Scripting (BLS):** Cho phép model điều phối (`ekyc_pipeline`) gọi tuần tự hoặc song song (`async_exec()` + `asyncio.gather`) nhiều model con ngay **bên trong bộ nhớ Triton** mà không tốn vòng lặp mạng qua lại với Backend.
4. **Tự động thích nghi CPU / GPU (`config.pbtxt`):** Bỏ trống `instance_group` cho các model Deep Learning để Triton tự chạy GPU nếu container có `--gpus all` và tự lùi về CPU trên máy dev không có GPU phù hợp — **viết cấu hình một lần, chạy được trên cả hai môi trường**.
5. **Quản lý model linh hoạt (`--model-control-mode=explicit`):** Cho phép nạp có chọn lọc từng model trên máy Dev RAM hạn chế (8 GB).

---

## 2. Cách Triton hoạt động trong dự án & So sánh 2 luồng

### 2.1. Luồng khi CHƯA dùng Triton (`EKYC_INFERENCE_BACKEND=local` — mặc định)

Backend (`worker-checks` / API) tự nạp trực tiếp các file `.onnx` trong `data/weights/` bằng `onnxruntime` ngay bên trong tiến trình Python của worker.

```mermaid
flowchart LR
    UI["Frontend (React :5173)"] -->|HTTP| API["FastAPI Backend (:8000)"]
    API --> Q["Worker Checks (Python)"]
    subgraph Local["Trong tiến trình Worker (ONNX Runtime CPU)"]
        Q --> M1["#1 QualityGate (OpenCV)"]
        M1 --> M2["#2 OCR (det.onnx + viesvtr_v7.onnx)"]
        M2 --> M3["#3 CCCDRules"]
        Q --> M4["#4 Forgery (FRG-1/r03.onnx)"]
        Q --> M5["#5 FaceMatch (SCRFD + ArcFace)"]
        Q --> M6["#6 Liveness (SCRFD + ArcFace + LIVE-1)"]
        Q --> M7["#7 Deepfake (ViT-S-384.onnx)"]
    end
    Local --> PG["Policy (GREEN/AMBER/RED) + Postgres/pgvector"]
```

### 2.2. Luồng khi ĐÃ TÍCH HỢP Triton (`EKYC_INFERENCE_BACKEND=triton`)

Worker không nạp file `.onnx` nào vào RAM của mình nữa mà gửi raw bytes ảnh qua **1 gRPC request duy nhất** tới `ekyc_pipeline` trên Triton Server (`TRITON_GRPC_URL`).

```mermaid
flowchart LR
    UI["Frontend (React :5173)"] -->|HTTP| API["FastAPI Backend (:8000)"]
    API --> W["Worker Checks\n(TritonEkycClient)"]
    W -->|"1 gRPC call\n(raw JPEG bytes)"| BLS["ekyc_pipeline\n(Triton BLS · KIND_CPU)"]

    subgraph Triton["NVIDIA Triton Server (:8001 gRPC / :8000 HTTP / :8002 Metrics)"]
        BLS -->|"Bước 1"| Q["quality\n(Python · KIND_CPU)"]
        Q -->|"Không đạt (mờ/lóa/cắt)"| EXIT["Early Exit\nKHÔNG gọi model sau"]
        Q -->|"Đạt -> Bước 2 (async_exec song song)"| PAR
        subgraph PAR["Chạy song song"]
            OCR["ocr_det -> ocr_rec -> rules"]
            FRG["forgery (batch front+back)"]
            DF["deepfake (batch frames)"]
            FACE["face_det -> song song face_embed + liveness_spoof"]
        end
        PAR -->|"Bước 3"| AGG["Tổng hợp 1 gRPC Response\n(results_json sạch PII + ocr_fields_json + still_embedding 512d)"]
    end

    BLS -->|"Response"| W --> PG["CardFieldSink + #8/#9/#10 + Policy + Postgres"]
```

### 2.3. Danh sách 10 model trong `triton_repo/`

| Model trong `triton_repo/` | Chức năng | Backend | `instance_group` | Batching | Dung lượng `.onnx` |
| :--- | :--- | :--- | :--- | :--- | :---: |
| `quality` | #1 Kiểm tra nét, lóa, cắt thẻ, tìm 4 góc thẻ | `python` | `KIND_CPU` | `max_batch_size: 0` | 0 MB |
| `rules` | #3 Kiểm tra quy tắc CCCD & hạn thẻ | `python` | `KIND_CPU` | `max_batch_size: 0` | 0 MB |
| `ekyc_pipeline` | Bộ điều phối BLS (Early Exit + Async Song song) | `python` | `KIND_CPU` | `max_batch_size: 0` | 0 MB |
| `ocr_det` | #2 Phát hiện dòng chữ (PP-OCRv3 DBNet) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `max_batch_size: 0` | 2.43 MB |
| `ocr_rec` | #2 Nhận dạng tiếng Việt (VieSVTR v7) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `max_batch_size: 0` | 30.68 MB |
| `forgery` | #4 Chống giả mạo / chụp lại màn hình (FRG-1/r03) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `dynamic_batching` (max 4) | 16.04 MB |
| `face_det` | #5/#6 Phát hiện khuôn mặt + 5 landmark (SCRFD) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `max_batch_size: 0` | 16.92 MB |
| `face_embed` | #5/#6/#9 Vector khuôn mặt 512d (ArcFace) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `dynamic_batching` (max 16) | 174.38 MB |
| `liveness_spoof` | #6 Anti-spoofing thụ động (LIVE-1/r02) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `dynamic_batching` (max 16) | 16.03 MB |
| `deepfake` | #7 Phát hiện mặt tổng hợp AI (ViT-S-384) | `onnxruntime_onnx` | *Trống (Auto GPU/CPU)* | `dynamic_batching` (max 8) | 87.44 MB |

> **Bảo mật & biên giới (`AGENTS.md`):**
> * `results_json` trả về từ Triton chỉ chứa `evidence` không chứa PII (`id_masked: "***xxx"`). Dữ liệu OCR thô đi riêng qua tensor `ocr_fields_json` để `ekyc.checks.triton_client` đưa vào `CardFieldSink` mã hóa AES-GCM lưu vào Postgres.
> * `ekyc/checks/triton_client.py` nằm hoàn toàn ở tầng deterministic checks, không vi phạm biên giới import `S-13` của `ekyc.agent`.

---

## 3. Ưu điểm, Nhược điểm & Số liệu thực tế đã đo

### Ưu điểm
* **Tách biệt hạ tầng AI khỏi Web/Worker:** Worker backend nhẹ hẳn, không cần nạp ~344 MB weights vào mỗi process worker; có thể scale riêng Triton Server trên máy GPU chuyên dụng.
* **Early Exit thực sự tiết kiệm tài nguyên:** Đo qua Prometheus `:8002/metrics` trên 4 case (2 đạt, 1 mờ, 1 lóa): `ekyc_pipeline = 4`, `quality = 4`, nhưng `ocr_det = 2`, `forgery = 2`, `rules = 2` -> ảnh mờ/lóa bị ngắt ngay tại `quality`, không tốn 1 chu kỳ suy luận nào của các model AI phía sau.
* **Gom batch tự động (`dynamic_batching`):** Đo thực tế trên `:8002/metrics`: `face_embed` xử lý **7 khuôn mặt trong 1 request**, `liveness_spoof` xử lý **5 frame trong 1 request**.
* **Độ chính xác tương đương tuyệt đối với code Python gốc (đã đo trên `verify_triton_parity.py`):**
  * `quality_gate`: `diff = 0.00e+00` (nét/lóa) và `2.33e-10` (mờ).
  * `ocr`: `diff = 0.00e+00`, khớp **100%** ký tự cả 5 trường CCCD, `no_pii_leak = True`.
  * `cccd_rules`: `diff = 0.00e+00`, khớp 100% `status` và `reasons`.
  * `face_match`: `diff = 1.91e-08`, `face_vec_512` **`cosine_sim = 1.00000000`**.
  * `liveness`: `diff = 5.96e-08`.
  * `deepfake`: `diff = 1.18e-10`.
* **Một cấu hình cho cả Dev CPU và Prod GPU:** Không sửa code hay `config.pbtxt` khi chuyển máy.

### Nhược điểm & Đánh đổi cần biết
* **Tốn dung lượng đĩa cho Docker image:** Image `nvcr.io/nvidia/tritonserver:24.08-py3` nặng ~9.16 GB (tổng disk usage ~26.1 GB khi bung ra).
* **Độ trễ trên máy Dev CPU yếu (RAM 8 GB, 4 GB WSL2):** Trên CPU thuần, chạy cả pipeline full tốn nhiều thời gian hơn local một chút do overhead giải mã/truyền qua gRPC và tranh chấp CPU khi chạy song song nhiều model ONNX cùng lúc (trên Server Production có GPU NVIDIA, GPU sẽ phát huy tốc độ vượt trội). Mức RAM container Triton khi nạp đủ cả 10 model trên Dev là **`~2.50 GiB / 3.83 GiB`**.
* **Sai số giải mã ảnh khác hệ điều hành (`forgery`):** Ở mức tensor ONNX (`test_triton_forgery.py`), `forgery` đạt `risk_diff = 6.62e-06` (`PASS`). Tuy nhiên khi chạy end-to-end gửi raw JPEG từ host Windows (`Pillow 13.0`) sang Linux container (`Pillow 11.3`), khác biệt làm tròn `±1/255` của `libjpeg-turbo` giữa hai hệ điều hành làm `FRG-1` (mạng soi texture 768×480) chênh **`4.09e-04`** (lệch `0.04%`, cùng kết luận `status=fail`). Khi cả backend lẫn Triton cùng chạy Linux ở Production, khác biệt cross-OS này không xảy ra.

---

## 4. Chuyển đổi linh hoạt giữa Triton (mới) và Local (cũ)

### Trả lời trực tiếp
1. **Có thể chuyển đổi linh hoạt giữa Triton và cách cũ không?** — **CÓ, chỉ bằng 1 dòng trong `<REPO_ROOT>\.env`**, không cần sửa code Python.
2. **Khi chạy dự án Dev/Prod có bắt buộc phải chạy Triton Server không?** — **KHÔNG.** Mặc định của hệ thống vẫn là `EKYC_INFERENCE_BACKEND=local` (chạy ONNX Runtime tại chỗ như cũ). Chỉ khi bạn đặt `EKYC_INFERENCE_BACKEND=triton` thì khâu eKYC (#1–#7) mới chuyển sang gọi Triton gRPC.

### Bảng cấu hình trong `<REPO_ROOT>\.env`

| Biến môi trường | Chế độ Local (cách cũ — mặc định) | Chế độ Triton trên Dev (máy cục bộ) | Chế độ Triton qua Docker Compose / Prod |
| :--- | :--- | :--- | :--- |
| `EKYC_INFERENCE_BACKEND` | `local` *(hoặc để trống)* | `triton` | `triton` |
| `TRITON_GRPC_URL` | *(không dùng)* | `localhost:8001` | `host.docker.internal:8001` *(khi `worker-checks` chạy trong Compose, Triton chạy riêng trên host)* hoặc `triton:8001` *(khi cùng Docker network)* |

* **Cách bật Triton:** sửa `<REPO_ROOT>\.env` thành `EKYC_INFERENCE_BACKEND=triton`, bật container `triton-ekyc`, rồi khởi động lại backend / `worker-checks`.
* **Cách quay lại cách cũ ngay lập tức:** sửa `<REPO_ROOT>\.env` thành `EKYC_INFERENCE_BACKEND=local` (hoặc xóa dòng đó) rồi khởi động lại backend / `worker-checks` — sau đó có thể xóa container Triton (`docker rm -f triton-ekyc`) để giải phóng RAM ngay.

---

## 5. Kiểm tra cấu hình thiết bị & Cài đặt công cụ còn thiếu

Trước khi chạy bất kỳ hướng nào ở Mục 6, hãy kiểm tra thiết bị hiện tại của bạn đang có gì và thiếu gì.

### 5.1. Lệnh kiểm tra toàn bộ công cụ & phần cứng hiện tại

**Trên Windows (mở PowerShell tại bất kỳ đâu):**
```powershell
# 1. Kiểm tra các công cụ CLI đã cài chưa và phiên bản bao nhiêu
foreach ($cmd in @("git", "python", "uv", "bun", "docker", "make")) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($found) {
        $ver = (& $cmd --version 2>&1 | Select-Object -First 1)
        Write-Host "[OK]   $cmd -> $ver ($($found.Source))" -ForegroundColor Green
    } else {
        Write-Host "[THIEU] $cmd -> Chua co trong PATH" -ForegroundColor Red
    }
}
docker compose version

# 2. Kiểm tra dung lượng trống từng ổ đĩa (bỏ qua lỗi WMI, kiểm tra định dạng NTFS)
[System.IO.DriveInfo]::GetDrives() | Where-Object { $_.IsReady } | Select-Object Name, DriveType, DriveFormat, @{N='SizeGB';E={[math]::Round($_.TotalSize/1GB,2)}}, @{N='FreeGB';E={[math]::Round($_.AvailableFreeSpace/1GB,2)}} | Format-Table -AutoSize

# 3. Kiểm tra tổng RAM máy
[math]::Round((Get-ComputerInfo -Property CsTotalPhysicalMemory).CsTotalPhysicalMemory / 1GB, 2)
```

**Trên Linux / Server Production (Bash):**
```bash
# 1. Kiểm tra CLI
for cmd in git python3 uv bun docker make; do
  if command -v "$cmd" >/dev/null 2>&1; then
    echo "[OK]    $cmd -> $($cmd --version 2>&1 | head -n1)"
  else
    echo "[THIEU] $cmd -> Chua cai"
  fi
done
docker compose version

# 2. Kiểm tra RAM, ổ đĩa và GPU NVIDIA (nếu chạy Production GPU)
free -h
df -h
nvidia-smi || echo "Khong co GPU NVIDIA hoac chua cai Driver"
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi 2>/dev/null || echo "Chua cai NVIDIA Container Toolkit"
```

---

### 5.2. Yêu cầu tối thiểu & Cách cài công cụ còn thiếu

| Công cụ / Tài nguyên | Bắt buộc cho | Phiên bản yêu cầu | Cách cài trên Windows (PowerShell) | Cách cài trên Linux (Ubuntu/Debian) |
| :--- | :--- | :--- | :--- | :--- |
| **Git** | Mọi kịch bản | Bất kỳ mới | `winget install Git.Git` | `sudo apt-get update && sudo apt-get install -y git` |
| **Python** | Dev (`local` & `triton`) | `>= 3.14` | `winget install Python.Python.3.14` *(hoặc để `uv python install 3.14`)* | `uv python install 3.14` |
| **uv** | Dev (`local` & `triton`) | Mới nhất | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| **Bun** | Dev Frontend & `make check` | `>= 1.3` | `powershell -c "irm bun.sh/install.ps1 \| iex"` | `curl -fsSL https://bun.sh/install \| bash` |
| **Docker** (+ Compose v2) | Chạy DB Postgres, Prod stack, hoặc Triton | Docker Desktop (Win) / Engine + Compose v2 (Linux) | `winget install Docker.DockerDesktop` | [docs.docker.com/engine/install](https://docs.docker.com/engine/install/ubuntu/) |
| **make** | *Tùy chọn trên Windows* (mọi lệnh ở Mục 6 đều có bản chạy thẳng không cần `make`) | GNU Make | `winget install GnuWin32.Make` *(hoặc dùng Git Bash)* | `sudo apt-get install -y make` |
| **NVIDIA Container Toolkit** | **Chỉ** Prod Triton GPU | Mới nhất | *(Không dùng trên máy dev CPU)* | Xem [docs.nvidia.com/datacenter/cloud-native/container-toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) |

**Yêu cầu phần cứng & mẹo Windows 8 GB RAM:**
* **Không chạy Triton (`local`):** RAM `>= 8 GB`, đĩa trống `>= 8 GB`.
* **Có chạy Triton Dev (`triton` CPU):** RAM `>= 8 GB`, ổ đĩa chứa Docker Desktop WSL (`Settings -> Resources -> Advanced -> Disk image location`) phải là **NTFS** và trống **`>= 25–30 GB`**.
  * Trên Windows RAM 8 GB, nên tạo `C:\Users\<TenUser>\.wslconfig` để tránh WSL2 ăn tràn RAM và tránh file swap chiếm đầy ổ `C:` (nếu ổ `C:` ít dung lượng, trỏ `swapFile` sang ổ khác còn nhiều chỗ như `F:` hoặc `E:`):
    ```ini
    [wsl2]
    memory=4GB
    swap=4GB
    swapFile=F:\\Docker\\WSL\\wsl-swap.vhdx
    ```
    *(Sửa xong chạy `wsl --shutdown` rồi mở lại Docker Desktop.)*

---

### 5.3. Phân biệt vị trí các file `.env` trong dự án (RẤT QUAN TRỌNG)

Dự án có **2 file `.env` riêng biệt** ở 2 vị trí khác nhau (cả 2 đều được `.gitignore` bỏ qua, không commit lên Git):

| Vị trí file `.env` | File mẫu đi kèm | Dùng cho thành phần nào? | Các biến quan trọng cần chú ý |
| :--- | :--- | :--- | :--- |
| **`<REPO_ROOT>\.env`**<br>*(ngay thư mục gốc)* | `<REPO_ROOT>\.env.example` | **Backend FastAPI**, `worker-checks`, `worker-monitor`, **Docker Compose**, `prestart`, Phoenix AI log, **công tắc Triton** | • `FASTAPI_ENV=development` (hoặc `production`)<br>• `SECRET_KEY`, `POSTGRES_PASSWORD`, `IMAGE_STORE_KEY` (khác `changethis` ở Prod)<br>• `DATABASE_URL=postgresql://postgres:${POSTGRES_PASSWORD}@localhost:5432/ekyc`<br>• **`EKYC_INFERENCE_BACKEND=local`** *(hoặc `triton`)*<br>• **`TRITON_GRPC_URL=localhost:8001`** *(hoặc `host.docker.internal:8001` khi worker chạy trong Docker Compose)*<br>• `AI_LOG_SERVER`, `AI_LOG_API_KEY` |
| **`<REPO_ROOT>\frontend\.env`**<br>*(bên trong thư mục `frontend/`)* | `<REPO_ROOT>\frontend\.env.example` | **Chỉ Frontend React/Vite** khi chạy dev (`bun run dev`) | • `VITE_API_URL=http://localhost:8000`<br>• `MAILPIT_HOST=http://localhost:8025` |

---

## 6. Hướng dẫn chạy toàn bộ dự án theo 4 hướng

> **Ghi chú:** Mọi hướng dẫn Windows PowerShell bên dưới đều chạy trực tiếp bằng `uv` / `bun` / `docker`, **không bắt buộc cài `make`**. Nếu máy bạn đã có `make` + Bash, bạn có thể thay các bước tạo `.env` + cài đặt bằng `make install`.

---

### Hướng 1: KHÔNG chạy Triton Server — Local Development (`EKYC_INFERENCE_BACKEND=local`)

Dùng khi phát triển web, agent, policy, hoặc check ở chế độ mặc định (worker chạy ONNX Runtime tại chỗ, **không cần kéo image Triton 9.2 GB**).

1. **Cài phụ thuộc & tạo 2 file `.env` (chỉ làm 1 lần sau khi clone):**
   * Mở PowerShell tại **`<REPO_ROOT>`** (`E:\Personal_BuildPhase\P-163`):
   ```powershell
   # Tạo 2 file .env nếu chưa có
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   if (-not (Test-Path frontend\.env)) { Copy-Item frontend\.env.example frontend\.env }

   # Cài đặt thư viện backend (uv) và frontend (bun)
   uv sync --all-packages --frozen
   bun install --frozen-lockfile
   ```
   * Mở `<REPO_ROOT>\.env`, kiểm tra có dòng `EKYC_INFERENCE_BACKEND=local` (hoặc không set — mặc định là `local`).
   * Đảm bảo đã có weights trong `<REPO_ROOT>\data\weights\` (nếu chưa có, chạy các script trong `data\download\`).

2. **Khởi động hệ thống (mở 4 cửa sổ PowerShell riêng):**
   * **Cửa sổ 1 — Database & Mailpit (chạy tại `<REPO_ROOT>`):**
     ```powershell
     docker compose up -d db mailpit
     ```
   * **Cửa sổ 2 — Migrate DB & chạy Backend API cổng 8000 (chạy tại `<REPO_ROOT>\backend`):**
     ```powershell
     cd backend
     uv run --no-sync python -m alembic upgrade head
     uv run --no-sync python app/initial_data.py
     uv run --no-sync fastapi dev
     ```
   * **Cửa sổ 3 — Chạy Worker xử lý eKYC (chạy tại `<REPO_ROOT>\backend`):**
     ```powershell
     cd backend
     uv run --no-sync python -m app.worker checks
     ```
   * **Cửa sổ 4 — Chạy Frontend React cổng 5173 (chạy tại `<REPO_ROOT>\frontend`):**
     ```powershell
     cd frontend
     bun run dev
     ```

3. **Truy cập kiểm tra:** Frontend `http://localhost:5173` · API Docs `http://localhost:8000/docs` · Mailpit `http://localhost:8025`.

---

### Hướng 2: KHÔNG chạy Triton Server — Production (`EKYC_INFERENCE_BACKEND=local`)

Dùng khi deploy toàn bộ stack bằng Docker Compose mà chưa muốn vận hành thêm container Triton riêng (`worker-checks` tự chạy ONNX Runtime CPU bên trong container).

1. **Chuẩn bị `<REPO_ROOT>\.env` trên server (tại `<REPO_ROOT>`):**
   ```bash
   cp -n .env.example .env
   ```
   Sửa `<REPO_ROOT>\.env` với giá trị production thật (bắt buộc đổi khỏi `changethis`):
   * `FASTAPI_ENV=production`
   * `DOMAIN=<tên-miền-của-bạn>` (ví dụ `ekyc.example.com`)
   * `SECRET_KEY=<chuỗi-bí-mật-dài>`, `POSTGRES_PASSWORD=<mật-khẩu-db>`, `IMAGE_STORE_KEY=<chuỗi-bí-mật-khác>`
   * `FIRST_SUPERUSER=<email-admin>`, `FIRST_SUPERUSER_PASSWORD=<mật-khẩu-admin>`
   * `EKYC_INFERENCE_BACKEND=local`

2. **Kiểm tra weights & cấu hình Compose (tại `<REPO_ROOT>`):**
   ```bash
   # Đảm bảo đã có weights trong ./data/weights (compose.yml mount ./data/weights:/app/data/weights:ro)
   ls -la data/weights/

   # Kiểm tra file compose hợp lệ
   docker compose -f compose.yml -f compose.deploy.yml config --quiet
   ```

3. **Build & khởi chạy toàn bộ stack Production (tại `<REPO_ROOT>`):**
   ```bash
   docker compose -f compose.yml -f compose.deploy.yml up -d --build
   docker compose ps
   ```
   Stack chạy: `proxy` (Traefik HTTPS 80/443), `db` (Postgres + pgvector), `prestart`, `backend` (API + Frontend static build), `worker-checks`, `worker-monitor`, `adminer`.

---

### Hướng 3: CÓ chạy Triton Server — Local Development (CPU Mode, `EKYC_INFERENCE_BACKEND=triton`)

Dùng khi muốn chạy/kiểm thử luồng eKYC qua Triton gRPC + BLS ngay trên máy phát triển (Windows + Docker Desktop WSL2, tự động chạy CPU).

1. **Cài đặt ban đầu & cấu hình `<REPO_ROOT>\.env` (làm 1 lần):**
   * Mở PowerShell tại **`<REPO_ROOT>`**:
   ```powershell
   if (-not (Test-Path .env)) { Copy-Item .env.example .env }
   if (-not (Test-Path frontend\.env)) { Copy-Item frontend\.env.example frontend\.env }
   uv sync --all-packages --frozen
   bun install --frozen-lockfile
   ```
   * Mở **`<REPO_ROOT>\backend`** để cài thêm `tritonclient[grpc]` và `onnx` vào venv (tránh làm đổi `uv.lock` dùng chung của nhóm):
   ```powershell
   cd backend
   uv pip install "tritonclient[grpc]" onnx
   cd ..
   ```
   * Sửa file **`<REPO_ROOT>\.env`**, đảm bảo 2 dòng sau:
   ```env
   EKYC_INFERENCE_BACKEND=triton
   TRITON_GRPC_URL=localhost:8001
   ```

2. **Chuẩn bị weights cho Triton & kéo image Triton (làm 1 lần / khi weights thay đổi):**
   * Mở PowerShell tại **`<REPO_ROOT>`**:
   ```powershell
   # Kiểm chứng SHA-256 từ backend/ekyc/models.yaml và xuất 7 file model.onnx vào triton_repo/
   uv run --no-sync --directory backend python ../scripts/prepare_triton_models.py --models all

   # Kéo image Triton (~9.2 GB, cần ổ chứa Docker trống >= 25-30 GB)
   docker pull nvcr.io/nvidia/tritonserver:24.08-py3

   # Cài OpenCV + Pillow (~55 MB) vào volume triton-pydeps (dùng lại mãi về sau)
   docker run --rm -v triton-pydeps:/opt/pydeps nvcr.io/nvidia/tritonserver:24.08-py3 pip install --no-cache-dir --no-deps --target=/opt/pydeps "opencv-python-headless<4.12" "pillow>=10,<12"
   ```

3. **Khởi động Triton Server ở chế độ CPU (tại `<REPO_ROOT>`):**
   ```powershell
   docker rm -f triton-ekyc 2>$null
   docker run -d --name triton-ekyc -p 8000:8000 -p 8001:8001 -p 8002:8002 -e PYTHONPATH=/opt/pydeps -v triton-pydeps:/opt/pydeps:ro -v "${PWD}\triton_repo:/models:ro" nvcr.io/nvidia/tritonserver:24.08-py3 tritonserver --model-repository=/models

   # Chờ 12 giây rồi kiểm tra trạng thái READY của cả 10 model
   Start-Sleep -Seconds 12
   curl.exe -i http://localhost:8000/v2/health/ready
   curl.exe -X POST http://localhost:8000/v2/repository/index
   ```
   *(Nếu máy yếu 8 GB RAM chỉ muốn test từng model lẻ, thêm cờ `--model-control-mode=explicit --load-model=<tên_model>` vào cuối lệnh `docker run`.)*

4. **Khởi động Postgres + Backend + Worker + Frontend (dùng `--no-sync` để giữ `tritonclient` trong venv):**
   * **Cửa sổ 1 — Postgres & Mailpit (tại `<REPO_ROOT>`):**
     ```powershell
     docker compose up -d db mailpit
     ```
   * **Cửa sổ 2 — Backend API cổng 8000 (tại `<REPO_ROOT>\backend`):**
     ```powershell
     cd backend
     uv run --no-sync python -m alembic upgrade head
     uv run --no-sync python app/initial_data.py
     uv run --no-sync fastapi dev
     ```
   * **Cửa sổ 3 — Worker eKYC kết nối Triton (tại `<REPO_ROOT>\backend`):**
     ```powershell
     cd backend
     uv run --no-sync python -m app.worker checks
     ```
   * **Cửa sổ 4 — Frontend React cổng 5173 (tại `<REPO_ROOT>\frontend`):**
     ```powershell
     cd frontend
     bun run dev
     ```

5. **Tắt Triton khi không dùng để trả lại ~2.5 GB RAM:** `docker rm -f triton-ekyc` (và đổi `EKYC_INFERENCE_BACKEND=local` trong `<REPO_ROOT>\.env` nếu vẫn muốn chạy tiếp ở chế độ cũ).

---

### Hướng 4: CÓ chạy Triton Server — Production (Linux Server có GPU NVIDIA, `EKYC_INFERENCE_BACKEND=triton`)

> **Lưu ý quan trọng khi đóng gói Docker Production (`backend/Dockerfile`):**
> `backend/Dockerfile` build image `worker-checks` bằng `uv sync --frozen` (đọc từ `pyproject.toml` và `uv.lock`). Vì hiện tại nhóm chưa đưa `tritonclient[grpc]` vào `backend/pyproject.toml` để giữ nguyên lockfile cho mọi người, nếu bạn muốn container `worker-checks` của Docker Compose gọi được Triton ở Production, cần thêm `tritonclient[grpc]` vào `backend/pyproject.toml` + lockfile (`uv add --package agentic-ekyc "tritonclient[grpc]"`) trước khi chạy `docker compose ... --build` (hoặc cài trực tiếp nếu chạy `worker-checks` ngoài Compose).

1. **Chuẩn bị mã nguồn & weights trên Linux Server (tại `<REPO_ROOT>`):**
   ```bash
   # Tạo .env ở gốc repo
   cp -n .env.example .env
   ```
   Sửa **`<REPO_ROOT>\.env`** cho Production:
   * Đổi toàn bộ mật khẩu/key bảo mật (`FASTAPI_ENV=production`, `DOMAIN`, `SECRET_KEY`, `POSTGRES_PASSWORD`, `IMAGE_STORE_KEY`, `FIRST_SUPERUSER`, `FIRST_SUPERUSER_PASSWORD`).
   * Bật Triton:
     ```env
     EKYC_INFERENCE_BACKEND=triton
     TRITON_GRPC_URL=host.docker.internal:8001
     ```
     *(Ghi chú: Trên Linux Docker Engine, để container `worker-checks` trong Compose gọi được `host.docker.internal:8001`, hoặc thêm `extra_hosts: ["host.docker.internal:host-gateway"]` cho `worker-checks`, hoặc nối container `triton-ekyc` vào cùng Docker network của stack Compose và đặt `TRITON_GRPC_URL=triton-ekyc:8001`.)*

2. **Chuẩn bị file ONNX & khởi chạy Triton Server với GPU (`--gpus all`) tại `<REPO_ROOT>`:**
   ```bash
   # Cài venv cục bộ (nếu chưa có) & xuất 7 file model.onnx đã kiểm chứng SHA-256 vào triton_repo/
   uv sync --all-packages --frozen
   cd backend && uv pip install onnx && cd ..
   uv run --no-sync --directory backend python ../scripts/prepare_triton_models.py --models all

   # Kéo image Triton & cài volume OpenCV + Pillow (1 lần)
   docker pull nvcr.io/nvidia/tritonserver:24.08-py3
   docker run --rm -v triton-pydeps:/opt/pydeps nvcr.io/nvidia/tritonserver:24.08-py3 \
     pip install --no-cache-dir --no-deps --target=/opt/pydeps "opencv-python-headless<4.12" "pillow>=10,<12"

   # Chạy Triton GPU (tất cả 7 model Deep Learning tự chạy GPU, KHÔNG cần sửa config.pbtxt!)
   docker run -d --gpus all --restart always --name triton-ekyc \
     -p 8000:8000 -p 8001:8001 -p 8002:8002 \
     -e PYTHONPATH=/opt/pydeps -v triton-pydeps:/opt/pydeps:ro \
     -v "$PWD/triton_repo:/models:ro" \
     nvcr.io/nvidia/tritonserver:24.08-py3 \
     tritonserver --model-repository=/models

   # Kiểm tra Triton + GPU sẵn sàng
   sleep 10
   curl -i http://localhost:8000/v2/health/ready
   curl -X POST http://localhost:8000/v2/repository/index
   ```

3. **Khởi chạy toàn bộ stack Backend + DB + Proxy + Workers (tại `<REPO_ROOT>`):**
   ```bash
   docker compose -f compose.yml -f compose.deploy.yml up -d --build
   docker compose ps
   ```

---

## 7. Khi commit lên Git và chuyển sang máy khác cần làm gì?

`.gitignore` của repo đã chặn toàn bộ `*.onnx`, `data/weights/`, `.env`, `frontend/.env`, `.venv/` để không làm phình lịch sử Git. Khi sang máy mới:

| Thành phần | Git có mang theo không? | Việc cần làm trên máy mới |
| :--- | :---: | :--- |
| Code `triton_repo/**/config.pbtxt`, `model.py`, `backend/`, `scripts/` | **Có** | `git pull` / `git clone` |
| `<REPO_ROOT>\.env` và `<REPO_ROOT>\frontend\.env` | **Không** | Copy từ `.env.example` / `frontend\.env.example` và điền biến môi trường |
| Trọng số gốc `data/weights/` (~344 MB) | **Không** | Copy sang máy mới hoặc chạy script tải trong `data/download/` |
| File `triton_repo/<model>/1/model.onnx` | **Không** | Chạy `uv run --no-sync --directory backend python ../scripts/prepare_triton_models.py --models all` (mất ~2 giây) |
| Image `nvcr.io/nvidia/tritonserver:24.08-py3` (~9.2 GB) | **Không** | **Phải có trên máy mới** nếu máy đó bật `EKYC_INFERENCE_BACKEND=triton`:<br>• Cách 1 (online): `docker pull nvcr.io/nvidia/tritonserver:24.08-py3`<br>• Cách 2 (offline copy USB/LAN không cần tải lại): trên máy cũ chạy `docker save nvcr.io/nvidia/tritonserver:24.08-py3 -o triton-24.08.tar`, copy sang máy mới rồi `docker load -i triton-24.08.tar` |
| Volume `triton-pydeps` (OpenCV + Pillow ~55 MB) | **Không** | Chạy lại 1 lệnh `docker run --rm -v triton-pydeps:/opt/pydeps ... pip install ...` (chỉ ~15 giây) |

> **Mẹo:** Nếu máy mới chỉ cần code hoặc chạy `EKYC_INFERENCE_BACKEND=local`, bạn **không cần** kéo image Triton 9.2 GB.

---

## 8. Kiểm thử, Benchmark & Xử lý sự cố

### Các lệnh kiểm tra nhanh (chạy PowerShell tại `<REPO_ROOT>`)
```powershell
# Kiểm tra toàn diện parity giữa pipeline cũ và Triton gRPC + benchmark cổng 8001
uv run --no-sync --directory backend python ../scripts/verify_triton_parity.py --benchmark

# Kiểm tra riêng nhánh điều phối BLS (early exit + full pipeline)
uv run --no-sync --directory backend python ../scripts/test_triton_pipeline.py

# Xem metrics request & memory của Triton
curl.exe -s http://localhost:8002/metrics | Select-String -Pattern "^nv_cpu_memory|^nv_inference_request_success|^nv_inference_count"

# Kiểm tra RAM container
docker stats --no-stream triton-ekyc
```

### Lỗi thường gặp
1. **`Unknown enumeration value of "TYPE_BYTES"` trong `docker logs triton-ekyc`:** Trong `config.pbtxt` bắt buộc dùng `TYPE_STRING` (chỉ phía `tritonclient.grpc` mới truyền `"BYTES"`).
2. **`uv run` làm mất gói `tritonclient` hoặc `onnx`:** Luôn dùng cờ `--no-sync` (`uv run --no-sync ...`) vì `tritonclient` được cài bổ sung vào venv mà không sửa `uv.lock` chung của cả nhóm.
3. **PowerShell báo lỗi khi chạy `bash scripts/prestart.sh`:** Trên Windows hãy chạy trực tiếp 2 lệnh tương đương trong `backend/`: `uv run --no-sync python -m alembic upgrade head` và `uv run --no-sync python app/initial_data.py`.
4. **Container hết RAM trên máy 8 GB:** Dùng `--model-control-mode=explicit --load-model=<tên_model>` khi debug từng model lẻ, hoặc tắt container khi chuyển sang làm việc với `EKYC_INFERENCE_BACKEND=local` bằng `docker rm -f triton-ekyc`.
