# 一元分式不等式 · 分情况批阅台

给数学老师使用的 Flask 网页工具：录入一道「一元分式与 0 比较」的原题，以及至多两层的分支条件和末支解集，
系统用**精确有理数运算**批阅每个末支，给出漏解 / 增解的具体反例，并在整题与每个父支下列出
范围内未被子支覆盖的真解（包括漏掉的单个端点）；分母为零的点始终排除。

## 功能与需求对照

| 需求 | 实现 |
| --- | --- |
| 原题为一元分式与零比较，分子 / 分母各至多 4 个整数系数一次因式 | 题面卡片各 4 个因式输入行；解析器校验 `ax+b`、`a≠0`、系数为整数；支持 `> < ≥ ≤` |
| 至多两层分支的区间条件 | 动态分支树：第 1 层分支可选「末支 / 父支」；父支下可加第 2 层末支；第 2 层不能再嵌套（服务端强校验） |
| 末支解集支持区间并集、单点、空集 | 解析 `∅/空集`、`{1,2}`、`x=2`、裸数字、`[1,2]`、`(1,3]`、`(-∞,2]`、`(3,+∞)` 及 `∪` / 逗号 / `或` 并集 |
| 按各层条件交集批阅末支 | 末支标准真解 = 题面真解 `T ∩ 路径上全部条件区间的交集` |
| 漏解 / 增解反例 | 差集每个连通分量选代表点，给出精确分数、小数近似、代入的 `f(x)` 与判定理由 |
| 分母为零的点始终排除 | 真值原子计算在分母根处恒为假；定义域单独输出；录入解集中若含分母零点，单独列为违规反例 |
| 整题与各父支列出未被子支覆盖的真解 | 根覆盖 + 每个父支的覆盖块：`T ∩ 父支范围 − 各子支已录解集并集`，含单点端点芯片与反例；另报条件划分缺口 |
| 漏掉单个端点也要报出 | 区间集合代数基于端点原子，差集可精确得到 `{1}`、`{2}` 这类单点分量并在叶 / 父 / 根三级展示 |
| 改条件后可重新批阅 | 同一表单反复提交；按钮 / `Ctrl+Enter`；草稿与上次成功报告存 localStorage |
| 上下层结论对应同一份题面 | 一次请求生成一份原子报告，带 `problem_hash` 与 `statement_text` 快照，报告各区块标注同一哈希 |
| 录错指出位置并保留上次报告 | 422 返回 `loc`（字段路径）+ `position`（字符偏移）+ 中文位置标签，字段内联标红、错误列表可点击定位；校验失败时前端不替换旧报告 |
| Flask 页面 + 可启动的 Docker Compose | `app/server.py`（Flask 3）、`Dockerfile`、`docker-compose.yml`（gunicorn + 健康检查） |

## 快速开始：Docker Compose（推荐）

需要本机装有 Docker 与 Docker Compose v2。在仓库根目录：

```bash
docker compose up --build
```

启动后浏览器打开 <http://localhost:8000>。容器健康检查访问 `/healthz`，
`docker compose ps` 可看到 healthy 状态。停止：

```bash
docker compose down
```

镜像内启动命令与 `Dockerfile` 一致：

```bash
gunicorn --bind 0.0.0.0:8000 --workers 2 --timeout 30 app.server:app
```

## 本地直接运行

需要 Python 3.10+（开发与自测使用 Python 3.11）：

```bash
python3 -m pip install -r requirements.txt
python3 -m app.server            # 监听 0.0.0.0:8000
# 或：gunicorn --bind 0.0.0.0:8000 app.server:app
```

打开 <http://localhost:8000>。页面默认载入一个「含典型错误」的示例并自动批阅；
也可点击「载入全对示例」对比。

### 运行自测

```bash
# 引擎 + 解析 + API 的 unittest（26 个用例；未装 Flask 时 API 用例自动跳过）
python3 -m unittest discover -s tests -v

# 不依赖任何第三方库的场景自测（21 项断言，打印四个场景的批阅过程）
python3 scripts/selfcheck.py
```

## 页面录入语法

- **因式**：`x`、`-x`、`2x`、`x-1`、`2x+3`、`-x+1`（整数系数；每行一个，留空不用）。
- **区间条件**：`x>1`、`x≥2`、`1≤x<3`、`-2<x≤0`、`2x-1>0`、`x=2`（退化为单点区间）、`[1,3]`、`(1,3]`、`[1，3]`（中文逗号亦可）。
  一个分支只能是单个区间；多个不相连区间请拆成多个同层分支。
- **末支解集**：
  - 空集：`∅`、`Φ`、`空集`、`空`；
  - 单点 / 点集：`{2}`、`{1,2}`、`x=2`、裸写 `2`；
  - 区间：`[1,2]`、`(1,2)`、`[1,2)`、`(-∞,2]`、`(3,+∞)`；
  - 并集：`[1,2) ∪ {3} ∪ (4,+∞)`，顶层也可用 `,`、`，`、`;`、`或`、`|` 分隔。

## 批阅模型（实现说明）

1. **精确真值**：收集全部分子 / 分母因式的根作为临界点；在相邻临界点点间取有理中点判定符号，
   对每个临界点精确求值。分母根处表达式无定义、恒为假；分子根处值为 0，
   仅 `≥ / ≤` 包含。真值归一为带端点开闭标记的区间并集。
2. **集合代数**（`app/mathset.py`）：所有端点都是 `Fraction`；并 / 交 / 差统一在
   `(-∞,p0) / {p0} / (p0,p1) / … / (pn,+∞)` 原子上逐原子判定后归并，
   因而 `[1,2] − (1,2)` 精确得到 `{1} ∪ {2}`。
3. **末支批阅**：`范围 = 父范围 ∩ 本支条件`（根范围为 ℝ）；
   `标准解 E = T ∩ 范围`；`漏解 = E − 录入 C`，`增解 = C − E`。
   增解反例还会区分原因：分母为零 / 超出本支条件范围 / 不满足原不等式。
4. **覆盖检查**：对整题根节点与每个父支，取其范围 `S` 与各直接子支**已录入解集的并集** `C`，
   输出 `T ∩ S − C`（未覆盖真解）；另输出 `S − 子支条件范围之并`（条件划分缺口）及其中真解。
5. **一致性**：`POST /api/grade` 的整份载荷在一次调用内完成校验与计算，
   报告含 `problem_hash`（题面规范化哈希）、`statement_text` 与完整 JSON；
   前端只在成功时替换报告，失败时展示位置错误并保留旧报告（同时持久化上次成功报告）。

## HTTP API

`POST /api/grade`，请求体即页面表单对应的 JSON：

```json
{
  "problem": {"op": ">=", "numerator": ["x-1", "x-2", "", ""],
              "denominator": ["x+1", "x-3", "", ""]},
  "branches": [
    {"id": "b1", "condition": "x<=-1", "answer": "x<=-1"},
    {"id": "b2", "condition": "-1<=x<=3", "children": [
      {"id": "c1", "condition": "-1<x<1", "answer": "∅"},
      {"id": "c2", "condition": "1<=x<=2", "answer": "(1,2)"}
    ]}
  ]
}
```

- 成功：`200`，报告对象（`ok:true`，含 `statement_text / problem_hash / truth /
  root_coverage / tree / summary`，树节点递归含 `expected / missing / extra /
  denominator_violations / coverage / status`）。
- 录入错误：`422`，`{"ok": false, "errors": [{"loc": "branches[0].answer",
  "message": "...", "position": 12, "text": "..."}]}`，且会一次性聚合全部字段错误。
- 非 JSON 请求：`400`。`GET /healthz` 返回 `{"ok": true}`。

## 目录结构

```
.
├── app/
│   ├── __init__.py
│   ├── mathset.py        # Fraction 区间 / 原子化集合运算 / 格式化
│   ├── parsing.py        # 因式、条件链、括号区间、解集并集解析（带位置错误）
│   ├── engine.py         # 题面真值、递归批阅、反例、覆盖检查、报告组装
│   ├── server.py         # Flask 应用与 /api/grade、/healthz
│   ├── templates/index.html
│   └── static/css/styles.css, static/js/app.js
├── tests/test_engine.py  # 26 个 unittest（集合代数 / 解析 / 引擎场景 / 校验 / Flask API）
├── scripts/selfcheck.py  # 无依赖场景自测
├── Dockerfile
├── docker-compose.yml
├── .dockerignore
├── requirements.txt
└── README.md
```

## 实际验证记录（本环境）

- `python3 -m py_compile` 全部 Python 文件通过；`node --check app/static/js/app.js` 通过。
- `python3 scripts/selfcheck.py`：**21/21 项断言通过**，覆盖典型错误示例、全对示例、
  严格不等式端点规则、两层条件交集、错误聚合定位。
- `python3 -m unittest discover -s tests`：**26/26 通过**（含 Flask test client 的
  页面、健康检查、`/api/grade` 成功与 422 / 400 路径）。
- 实际启动 Flask 开发服务器（`python -m app.server`，:8000）并用 curl 验证：
  `GET /` 200、JS/CSS 静态资源 200、`/healthz` 200、示例载荷 `POST /api/grade` 200
  且真值为 `(-∞, -1) ∪ [1, 2] ∪ (3, +∞)`；错误载荷返回 422 与 6 条带 `loc/position` 的错误；
  坏 JSON 返回 400。
- 用与 `Dockerfile` 相同的命令 `gunicorn --bind ... app.server:app`（gunicorn 23.0.0、
  2 workers）在 :8001 启动并验证 `/healthz` 与批阅 API 均 200。
- 用 Node + jsdom 加载运行中的真实页面执行 `app.js` 做 DOM 级端到端冒烟：
  **18/18 断言通过、0 个运行时错误**——首屏自动渲染完整报告（真值、三级端点芯片、
  反例卡片、3 个第二层卡片）；把因式改成 `x^2`、清空条件后重新批阅，错误面板出现
  2 条位置错误、字段高亮 / 内联错误生效，且旧报告（含题面哈希）仍保留；
  点击「载入全对示例」后判定变为「全部通过」，5 个末支均显示一致行。
- `docker-compose.yml` 已用 PyYAML 解析并核对服务 / 端口 / 健康检查结构；
  `requirements.txt` 中 Flask 3.1.3、gunicorn 23.0.0 均已实际安装并运行验证。
- 自测中发现并修复了 3 个真实缺陷：原子集合运算与区间合并的递归死循环、
  中文「或」切分越界截断、增解超出条件范围反例路径缺少 `interval_text` 导入（均已补回归测试）。

## 尚未完成 / 环境限制（如实说明）

- **本沙箱没有安装 Docker / Docker daemon，也没有 root 权限**，因此未实际执行
  `docker compose up --build` 构建镜像；Dockerfile 与 compose 仅完成语法 / 结构核对，
  其运行命令（gunicorn 入口、依赖版本、健康检查探测）已在宿主机用同版本组件等价验证。
  在装有 Docker 的机器上首次启动会拉取 `python:3.12-slim` 并联网安装依赖。
- 未做真实桌面浏览器（Chrome/Firefox）截图级视觉验证；前端经 jsdom DOM 逻辑验证，
  CSS 布局未在浏览器中人工核对。
- 分支数量设了保守上限（第 1 层 8 个、每个父支第 2 层 8 个、因式各 4 个），
  未做大规模性能压测；当前输入规模下计算为毫秒级。
- 比较符仅实现 `> < ≥ ≤` 四种标准不等式；未提供 `≠` 作为原题比较符
  （但答案文本支持 `x≠…` 之外的等价区间写法，条件中明确拒绝 `≠` 并提示拆支）。
