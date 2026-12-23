# 盲人按摩店多端管理系统 (Blind Massage Shop System)

面向盲人按摩门店的一体化管理系统，包含 **统一云端 REST API**，支撑以下三个业务端：

- **店里电脑端**：排钟看板、开单收银、加钟下钟、日常记账与每日提成报表
- **个人技师端**：专为视障技师优化，支持上下钟打卡、提成查询及无障碍语音播报（`speech_text`）
- **顾客预约端（H5）**：手机扫码选项目、选技师、在线预约与状态查询

详细架构与接口说明请查看 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 快速启动云端 API（本地运行）

本服务基于 Python 3 标准库 + SQLite 构建，**零外部依赖**，开箱即用：

```bash
# 启动 API 服务（默认端口 8000）
python3 -m api.server

# 自定义端口和数据库路径
PORT=8080 DB_PATH=./data/shop.db python3 -m api.server
```

启动后访问 `http://127.0.0.1:8000/api/health` 验证服务状态。

## 运行自动化测试

```bash
python3 -m unittest discover -s tests -v
```

## 云端部署（Docker）

后续选定任意云平台（阿里云/腾讯云/Railway/Render/Fly.io）后，可直接通过根目录的 `Dockerfile` 构建镜像部署：

```bash
docker build -t blind-massage-api .
docker run -p 8000:8000 -v $(pwd)/data:/app/data blind-massage-api
```
