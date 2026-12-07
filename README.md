# 余花 · 会务切花退场二次赠送

松台会务组与社区前厅合作领走完会的花束。库员以往只看拆场时间，来自不同厅的同品种花束会混在一起，仍可陈列样本常被按失败处理，领用窗口和展示承诺没有连到现场交接。余花关联原厅退场、逐束标记、接收人时间承诺和现场扫码领取。

```sh
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl http://127.0.0.1:18652/health
```

网关 18652、API 19652、数据库 18152。查 `GET /openapi.json`，用 `POST /auth/login` 获取 Bearer token。主管 `admin/admin-wangxu-demo` 核准保留及核台账。值班 `operator/operator-wangxu-demo` 登花束外观、接收承诺与领走见证。审核 `viewer/viewer-wangxu-demo` 查模型、出库链和实际收据。

1. 12 月 1 日 11:00 UTC，`LOT-SUN` 从 Sun Hall 退场，记录扶郎花低温存放。Rain Room 退场花束另有来源封号。
2. 12:00 同一来源 10 枝与 6 枝留作接收，两束分别确认外观。失去展示外观、混厅或超接收花架容量不入提案。
3. 前厅 `SHELTER-REC` 承诺 14:00 领取、19:00 结束陈列。登记精确花束，而不是按总枝数任选。
4. worker 用 18 个同类型样本拟合 Weibull，其中六个观察终止时仍可陈列，计作右删失；求从最早视觉确认至承诺终点的条件可陈列概率。
5. 管理员仅可预留概率至少 .75 的提案。延到未来三天的计划被拒。保留后不能同时承诺同一物理花束。
6. 14:12 收件人在承诺时间内扫码领取整组。换接收人、漏一束、半小时后才到都不能签收。

Weibull 用两参数生存函数，失效样本以密度入似然，仍可陈列的观察以生存项入似然。对模拟外观使用，不用于食品、检疫或健康声明。

五服务使用 Python 3.11/FastAPI、PostgreSQL、Redis、worker、Nginx。业务代码在 `backend/domain`，约束在 `backend/migrations`，幂等种子在 `backend/scripts/seed_demo.py`。角色见登录种子与路由，花种、存放型和状态见 `flower_inventory.py`、`010_flower_handover.sql`、`020_allocation_and_pickup.sql`。可安装 `backend/requirements.txt`，配置数据库、Redis、JWT，在 `backend` 运行 `uvicorn main:app` 和 `python -m core.queue_worker`。许可证见 [LICENSE](LICENSE)。

## 目录结构

```text
├── backend/                       FastAPI 应用、业务处理和后台任务
│   ├── main.py                    应用入口，注册 API 路由并在启动时执行数据库迁移
│   ├── Dockerfile                 构建 API 和 worker 共用的 Python 镜像
│   ├── requirements.txt           Python 依赖清单
│   ├── core/                      运行配置、权限、数据库、审计与任务队列
│   │   ├── config.py              读取数据库、Redis 和应用运行配置
│   │   ├── auth_routes.py         登录和身份查询接口
│   │   ├── jobs.py                后台任务入队与状态查询
│   │   └── queue_worker.py        从 PostgreSQL 取任务，执行后记录结果并更新 Redis 心跳
│   ├── domain/                    退场花束、陈列时效、赠送约定与扫码领取
│   │   ├── routes.py              业务 API 的路由入口
│   │   ├── flower_inventory.py    登记原场地及实际退场花束
│   │   ├── weibull_appearance.py  用 Weibull 模型估计花束可陈列时长
│   │   ├── recipient_promises.py  记录接收方的领取和陈列时窗承诺
│   │   ├── collection_desk.py     依据现场扫描核对领用和交付
│   │   ├── tasks.py               为 worker 注册本项目的异步任务
│   │   └── seed.py                准备业务演示数据
│   ├── migrations/                按编号执行的 PostgreSQL 迁移，覆盖退场花束、分配规则和领取记录
│   │   └── 001_core.sql           创建账号、审计事件和任务队列表
│   └── scripts/                   演示环境初始化命令
│       └── seed_demo.py           初始化演示账号并导入业务样例
├── gateway/                       Nginx 网关配置
│   └── default.conf               转发 HTTP 请求到 API，并限制登录频率
├── .env.example                   本地启动所需的环境变量示例
└── docker-compose.yml             编排网关、API、worker、PostgreSQL 与 Redis
```

> ## 前厅提前退场 · 按原回执归还复检并二次转赠下一家
>
> 前厅 `SHELTER-REC` 未到 19:00 承诺终点就提前结束陈列，把仍立得住的花束交回领花台：值班按**原领用回执**（`recipient_pickups.receipt`，即 14:12 扫码签收的那笔）逐束复检，再把复检合格的花束转给今晚就要用花的下一家。硬规则与落点：
>
> - **回执与签收门槛**：归还单 `POST /returns` 的 `receipt` 必须是已存在签收记录的原回执；归还束必须是该回执首赠整组（`reserved_bundles`）内的精确花束；复检时间早于签收时间一律 409。原回执、原赠单、`display_promises` 的首次时窗与 `residual_display` 概率只被引用，接口不提供任何改写路径。
> - **至少留一束到原承诺结束**：按同一回执累计已登记归还的花束计算，若本次提交会把回执整组取空则 409（`At least one bundle ... must remain ...`）。内置情景归还 `FL-10`（10 枝，16:30 复检合格），`FL-06`（6 枝）保留至 19:00。
> - **逐束复检台账**：`return_rechecks` 每束一行（`recheck_displayable`、`rechecked_at`、`checked_by`）；`bundle` 为主键，同一物理花束全系统只能有一笔归还登记。复检不合格的花束可登记但不能进入再次赠送。
> - **下一家与束数上限**：下一家先经既有 `POST /promises` 建立新承诺；`display_promises` 新增可空 `bundle_limit`（请求体亦接受 `bundle_cap/max_bundles` 别名）。再次赠送 `POST /returns/{code}/regrant`（或顶层 `POST /regrants`、别名 `/secondary-offers`、`/transfers`），至少一束，束数超过 `bundle_limit` 或枝数超过 `stem_limit` 均 409。
> - **每束 0.75 概率线**：`regrant_bundles` 对每束用同一花种/存放组的 18 条 Weibull 样本拟合，起点锚定该束**首次视觉确认** `flower_bundles.assessed_at`（相对原厅 `cleared_at` 的小时数，首次时窗口径不变），终点取新承诺 `display_until`；任一束条件可陈列概率 `< 0.75` 整笔拒绝（等于 0.75 保留），全部通过才落 `regrants` 与逐束概率。内置下一家 `NEXT-NIGHT-COMMUNITY` 承诺 18:30 领取、22:30 结束（`PROMISE-NIGHT-01`，束上限 2），`FL-10` 的概率为 **0.97998**。
> - **并发与幂等**：归还单号即幂等键，同一笔重试（同号同回执）先查后返回放原单并置 `replayed=true`、HTTP 200，不重复登记；同一回执的登记事务先取 `pg_advisory_xact_lock(hashtext(receipt))` 串行化“留一束”累计校验，`return_rechecks.bundle` 主键兜底——两班并发提交同一束时恰有一笔 201、另一笔 409，失败方的登记行随事务回滚，查其单号为 404。再次赠送按归还单唯一（`regrants.registration UNIQUE`）且 `regrant_bundles.bundle` 主键保证同一束不挂两笔赠送，重试同样回放。
> - **查单**：`GET /returns/{code}` 一次返回归还登记、逐束复检、`kept_bundles`、原回执（`original_receipt`）、原首次时窗（`first_display_window`）、原模型预测、再次赠送单与逐束概率，以及 `verification` 三段核对块；`GET /regrants/{code}` 与智能入口 `GET /orders/{code}`（归还号或转赠号均可）返回转赠视角的同一批凭证。别名：`/return-registrations/{code}`、`/return-orders/{code}`、`/secondary-offers/{code}`、`/transfers/{code}`；另有按原赠单/原回执锚定的嵌套入口 `POST /offers/{code}/returns`、`GET /offers/{code}/returns`、`POST /receipts/{receipt}/returns`、`GET /receipts/{receipt}/returns`。读接口对 admin/operator/viewer 开放，写接口仅 admin/operator。
>
> 代码：`backend/migrations/030_return_regrant.sql`（表与约束）、`backend/domain/recollection.py`（规则与查单聚合）、`backend/domain/recollection_routes.py`（HTTP 与别名）、`backend/domain/recipient_promises.py`（`bundle_limit`）、`backend/domain/weibull_appearance.py`（抽出 `fit_curve/conditional_probability`，原 `remaining` 数值不变）、`backend/main.py`（挂载路由）、`backend/scripts/seed_return_scenario.py`（幂等构造完整 12 月 1 日链路与本变体情景）、`backend/tests/test_recollection_contract.py`（10 项离线契约测试）。
>
> 验证（本机以用户态 PostgreSQL 15 与同版本依赖跑通）：`python -m scripts.seed_return_scenario` 输出 `RET-SHELTER-EARLY-01` / `RG-NIGHT-01`（`kept_bundles=["FL-06"]`，p=0.97998，重跑 `replayed=True` 且行数不增）；`cd backend && python -m pytest tests/ -q` 10 项全过、`ruff check` 全绿；106 项 HTTP 黑盒检查（三角色权限、回执/签收/留一束/束上限/概率线/复检不合格/全部别名与嵌套入口/幂等重试/真实线程并发/原数据不变）全过；12 轮并发压力每轮“同束两班恰一成一冲突、同号并发重试合一”全部成立。
