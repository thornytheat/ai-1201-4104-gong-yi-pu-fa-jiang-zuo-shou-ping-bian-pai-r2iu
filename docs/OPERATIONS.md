# 公益普法讲座首屏编排运行演练

当社区课程排班员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m civic_talks demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `renter workshop neighborhood:river`。批量更正中报名数超过容量，回执返回候选脱落原因。

随后启动容器并调用 `/api/talks/frontpage`。用样例请求确认当前版本和 `opening_session`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `slate-programmed`。样例事故后预期状态为 `review-program`，恢复请求预期为 `slate-programmed`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
