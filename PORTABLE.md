# 便携封册办理约定

馆内与一个排练点分别启动服务，各自使用 `--db` 指定的库。值班员把服务返回的 JSON 原件原样递到另一端。办单和核回都走 HTTP，停机的一端不可访问。每单只在指定排练点装办。交接在信任的两台之间进行，可能误递其他单的真件、延迟或重投。便携单固定一次开单所得材料，无须向原单追加新版或新回报。

## 办理入口

`order` 是便携单号，同时是开单的办理号。`round` 是排练轮号。`receipt` 是原 `/review` 的 `request_id`。编号是非空字符串，路径中的编号按原接口编码。`material` 和 `artifact` 是前一端返回的完整 JSON 对象，其内部字段由办理服务定义。成功办理返回 200，待核请求可原参续办。错误沿用 `error` 和 `message`。

| 入口 | 使用方及请求 | 可见结果 |
| --- | --- | --- |
| `POST /portable/open` | 馆内传 `{order, round}` | 回 `order`、`round`、`revision`、`policy`、`pages`、`candidates`、`eligible`、`material`。`pages` 为固定领页，`candidates` 与 `eligible` 分别列候选首执号与现场可用的首执号。开单时未核齐回 202 和 `coverage`。 |
| `POST /portable/install` | 排练点传 `{request_id, material}` | 回 `order` 和 `status: "installed"`。迟到或复领的原材料不能恢复已排除的资格或重开已成册的单。 |
| `POST /portable/withdraw` | 馆内传 `{request_id, order, receipt}` | 已撤回 `order`、`receipt` 和 `status: "withdrawn"`。结果待核回 202，`needs` 列仍须核得的现场原件。已实际用据回 409。 |
| `POST /portable/exclude` | 排练点传 `{request_id, order, receipt}` | 排除成功回 `order`、`receipt`、`status: "excluded"` 和可核回的 `artifact`。已入本单册的首执不能排除。 |
| `POST /portable/seal` | 排练点传 `{request_id, order}` | 核齐回 `order`、`status: "closed"`、正式整数册号 `book` 及可核回的 `artifact`。缺证回 202 和 `coverage`，其中 `pending_lines` 与 `pending_handoffs` 沿用原格式。 |
| `POST /portable/return` | 馆内传 `{request_id, order, artifact}` | 核回现场排除原件或现场成册原件，回 `order`。核回后可查到新增的现场事实。 |
| `GET /portable/{order}` | 两端各查本站 | 可见 `order`、`round`、`revision`、`policy`、已知办理状态、排除原执和成册原件。馆内可查逐执撤据及待核依据，排练点装单后可查 `coverage`。查单不办理新动作。 |

请在查单公布全服务采用的 `policy`。采用 `dispatch` 时，发出的单须说明现场获准使用的候选范围。馆内可凭原单裁决未放行首执的撤据，现场已获使用资格的候选仍须按现场原件核定。采用 `site` 时，候选均由排练点裁决。两种口径都允许排练点在断联中排除单内候选，以其余可用原据核缺并成册。撤据只改变该便携单的用据资格，原核对首执与普通核对接口仍可照常复领。

便携册沿用原册的版、页和回报形态。`reviews` 中的 `receipt` 是实际采用的原首执，`current` 指向该便携册的固定版。同一轮无须再办公共入口的普通册来完成便携封册。馆内尚未核回便携册时，`POST /close` 对该轮回 202。核回后可按 `GET /books/{book}` 领取同号同内容的册，普通旧册仍按原号可查。即使先收到成册原件，随后也可核回真实排除原件。离线、超时和失答都不表示未使用。已经查实的排除或终局未采用可以据原件结清撤据，已经入册则拒撤。

## 现场演练

R1 第一幕有甲「进门」、乙「停步」。在同一领页上交 E1、E2 两次完整连读，开单并装妥。停馆内服务，排练点排除 E1 后仍可签册，实际用据只有 E2。馆内恢复后可核回排除原执与原册。另一轮用 S1、S2 分别核第 1、2 句来替代 E2。排除 E1 后，现场封册回 202，欠项仅为 I 幕第 1 到第 2 位的换人过渡。若单中唯一证据为 E1，现场先封且回包丢失时，馆内在无现场原件时仍待核，核得 E1 已用后拒撤。现场先排除且回包丢失时，重开后仍可领回排除原件，封册仍待核。

便携材料发出后，馆内可发布 R2 并继续收普通回报。现场成册仍用固定的 R1 及其原据。`portable_fixture.py` 用原入口在两份临时库准备这些类型的核对输入，提供重开和舍弃回包的请求夹具。直接运行它会展示逐句缺过渡及两端普通册的实际用据。

`.pointwise-runtime.json` 是启动与核验约定。`setup` 列启动前的命令，`start` 使用环回地址和平台端口，`readiness_path` 供启动探测。`verify` 执行实际业务断言，`demo` 展示实际办理结果。各命令使用参数数组。
