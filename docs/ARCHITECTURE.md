# 盲人按摩店多端管理系统 — 架构与接口设计文档

## 1. 系统总览

本系统采用 **「统一云端 REST API + 三个独立业务端」** 的前后端分离架构，确保门店电脑、技师手机、顾客手机 H5 实时共享同一份云端数据。

```mermaid
flowchart TD
    POS["💻 店里电脑端<br/>前台排钟 / 开单收银 / 门店记账"] --> API
    TECH["📱 个人技师端<br/>无障碍读屏 / 语音播报 / 上下钟打卡 / 提成查询"] --> API
    H5["📲 顾客预约端 (H5)<br/>扫码选项目 / 选技师 / 在线预约"] --> API
    API["☁️ 统一云端 REST API<br/>(Python 标准库 / 可无缝迁移任意云平台)"] --> DB[("🗄️ 关系型数据库<br/>SQLite / PostgreSQL")]
```

---

## 2. 三端功能规划

### 2.1 店里电脑端（前台收银 & 记账）
- **实时排钟看板**：查看所有床位状态（空闲/使用中/待整理）与技师状态（空闲/上钟中/休息）。
- **开单与收银**：支持直接开单或从顾客预约一键转开单；支持上钟计时、加钟、下钟、结账（微信/支付宝/现金/会员卡）。
- **门店记账与报表**：收银结账自动记入收入账本；支持手动录入日常支出（房租、水电、耗材等）；一键查看每日/月度营收、净利与技师提成核算表。

### 2.2 个人技师端（重点无障碍设计）
- **核心功能**：查看当日预约与当前派单、一键上钟/下钟打卡、查询当日与累计做单数及提成。
- **视障无障碍规范**：
  - 所有交互元素具备标准语义标签（ARIA），全面兼容 iOS VoiceOver 与 Android TalkBack。
  - 后端在技师看板和状态变更接口中直接返回 **`speech_text`（语音播报文案）**，前端可直接朗读，避免视障技师逐行翻找数字。

### 2.3 顾客预约端（手机网页 H5）
- 顾客微信扫码即可打开，无需下载 App。
- 浏览服务项目、时长与透明价目，选择到店时间与指定技师（或“门店安排”），提交后生成预约单，支持查看与取消。

---

## 3. 核心数据模型

| 表名 | 说明 | 关键字段 |
| :--- | :--- | :--- |
| `services` | 服务项目 | `id`, `name`, `duration_minutes`, `price`, `commission_rate`, `active` |
| `therapists` | 技师档案 | `id`, `name`, `phone`, `specialty`, `status`, `queue_order`, `voice_enabled` |
| `rooms` | 房间/床位 | `id`, `name`, `status` (`available`/`occupied`/`cleaning`) |
| `appointments` | 顾客预约单 | `id`, `customer_name`, `customer_phone`, `service_id`, `therapist_id`, `scheduled_at`, `status`, `notes` |
| `orders` | 服务开单/收银单 | `id`, `appointment_id`, `customer_name`, `service_id`, `therapist_id`, `room_id`, `status`, `extra_minutes`, `total_amount`, `commission_amount`, `payment_method`, `started_at`, `ended_at`, `paid_at` |
| `ledger_entries` | 门店收支账本 | `id`, `entry_type` (`income`/`expense`), `category`, `amount`, `payment_method`, `order_id`, `note`, `recorded_at` |

---

## 4. 云端 REST API 清单

所有接口统一返回 JSON 格式：`{"ok": true, "data": ...}` 或 `{"ok": false, "error": "..."}`。

### 系统与基础数据
- `GET /api/health` — 健康检查与服务状态
- `GET /api/services` — 获取服务项目列表
- `POST /api/services` — 新增服务项目
- `GET /api/rooms` — 获取房间/床位列表
- `PATCH /api/rooms/{id}` — 更新床位状态（空闲/待整理等）
- `GET /api/therapists` — 获取技师列表与当前排钟状态
- `POST /api/therapists` — 新增技师
- `PATCH /api/therapists/{id}/status` — 更新技师状态（空闲/上钟/休息）

### 顾客预约端
- `GET /api/appointments` — 查询预约列表（支持按日期、技师、状态筛选）
- `POST /api/appointments` — 顾客提交在线预约
- `PATCH /api/appointments/{id}/status` — 确认或取消预约
- `POST /api/appointments/{id}/checkin` — 顾客到店，预约一键转开单上钟

### 电脑收银与技师打卡
- `GET /api/orders` — 查询订单列表
- `POST /api/orders` — 前台直接开单上钟
- `POST /api/orders/{id}/clock-out` — 技师/前台操作下钟（支持附带加钟分钟数）
- `POST /api/orders/{id}/pay` — 前台收银结账（自动核算提成并记入门店收入账本）
- `GET /api/therapists/{id}/dashboard` — 技师专属看板（含无障碍语音播报文案 `speech_text`）

### 门店记账与财务报表
- `GET /api/ledger` — 查询门店收支流水账
- `POST /api/ledger` — 手动录入门店收入或支出（如房租、耗材）
- `GET /api/reports/daily?date=YYYY-MM-DD` — 每日财务汇总与技师提成报表
