# Wireframe và luồng giao diện

Mỗi màn hình là một tệp HTML trong thư mục này, mở bằng trình duyệt để xem. Camera, ảnh và biểu đồ
là ô giữ chỗ; họ tên và số CCCD là dữ liệu tổng hợp; điểm và ngưỡng là ví dụ. Quy định giao diện
nằm trong [nhận diện thương hiệu](../brand.md). Mã FR của từng màn hình nằm trong thẻ
`<meta name="requirements">` của tệp và trong bảng dưới đây
([PRD §5.D](../../product/prd.md#5d-yêu-cầu-chức-năng-và-tiêu-chí-nghiệm-thu)).

## Người đăng ký

![Luồng người đăng ký](png/kyc-flow.png)

1. Đồng ý · 2. Mặt trước CCCD · 3. Mặt sau CCCD · 4. Xác nhận thông tin · 5–8. Video khuôn mặt:
đưa mặt vào khung, rồi ba thao tác máy chủ chọn ngẫu nhiên (quay trái, quay phải, ngước lên; thứ
tự đổi theo từng phiên) · 9–10. Kết quả.

Ở mỗi bước chụp, ảnh chưa đạt thì người đăng ký chụp lại bước đó, với một dòng hướng dẫn cụ thể ở
cuối màn hình.

```mermaid
flowchart LR
  A["Đồng ý"] --> B["Mặt trước CCCD"] --> C["Mặt sau CCCD"] --> D["Xác nhận thông tin"] --> E["Video khuôn mặt"]
  E -->|GREEN| G["Đã xác minh"]
  E -->|AMBER / RED| H["Đang xem xét"]
  H -.->|hồ sơ vào hàng đợi| R["Thẩm định viên"]
  classDef plain fill:#ffffff,stroke:#171717,stroke-width:1.5px,color:#171717
  class A,B,C,D,E,G,H,R plain
```

## Thẩm định viên và quản trị viên

![Hồ sơ mở tài khoản](png/rev-01-case.png)

![Cảnh báo rửa tiền](png/rev-02-aml-alert.png)

![Thay đổi dữ liệu](png/adm-01-drift.png)

## Các tệp

| Màn hình | Yêu cầu | Tệp |
|---|---|---|
| Đồng ý | FR-2, FR-18 | [kyc-01-consent.html](kyc-01-consent.html) |
| Mặt trước CCCD | FR-3 | [kyc-02-card-front.html](kyc-02-card-front.html) |
| Mặt sau CCCD | FR-3 | [kyc-03-card-back.html](kyc-03-card-back.html) |
| Xác nhận thông tin | FR-4 | [kyc-04-confirm-fields.html](kyc-04-confirm-fields.html) |
| Video khuôn mặt | FR-5 | [kyc-05](kyc-05-face-start.html) · [kyc-06](kyc-06-face-turn-left.html) · [kyc-07](kyc-07-face-turn-right.html) · [kyc-08](kyc-08-face-look-up.html) |
| Kết quả | FR-6 | [kyc-09-result-review.html](kyc-09-result-review.html) · [kyc-10-result-verified.html](kyc-10-result-verified.html) |
| Hồ sơ mở tài khoản và quyết định | FR-4, FR-7, FR-9, FR-10, FR-11 | [rev-01-case.html](rev-01-case.html) |
| Cảnh báo rửa tiền | FR-13, FR-14, FR-15 | [rev-02-aml-alert.html](rev-02-aml-alert.html) |
| Thay đổi dữ liệu | FR-16 | [adm-01-drift.html](adm-01-drift.html) |

Đăng nhập, đăng ký và quản lý người dùng lấy từ khung dự án có sẵn (D-021).

Ứng dụng hiện có 5 bước, câu chữ bằng tiếng Anh (`frontend/src/components/Onboarding/OnboardingShell.tsx`).
Bước xác nhận thông tin (D-034, FR-4) và câu chữ tiếng Việt theo các wireframe này sẽ được làm
sau.
