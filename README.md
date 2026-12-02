> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 公益普法讲座首屏编排

社区课程排班员维护公益讲座开放场次，生成按讲师分散且保留新场次的首屏席位。在有席位的社区讲座里按讲师打散，给近期发布的场次保留席位。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m civic_talks demo
PYTHONPATH=src python3 -m civic_talks seed
PYTHONPATH=src python3 -m civic_talks request sample_data/request.json
PYTHONPATH=src python3 -m civic_talks assign sample_data/seat_assignment.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `renter workshop neighborhood:river`。批量更正中报名数超过容量，回执返回候选脱落原因。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18203/healthz
curl -sf http://127.0.0.1:18203/routes
curl -sf http://127.0.0.1:18203/api/talks/frontpage \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
curl -sf http://127.0.0.1:18203/api/talks/seat-assignments \
  -H 'Content-Type: application/json' --data-binary @sample_data/seat_assignment.json
```

`seed`、`request`、`publish`、`rollback`、`health`、`routes`、`serve` 可通过 `python3 -m civic_talks --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.sqlite`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
