# 最小调用示例

> **这是示例（example），不是正式案例结果。** 材料与草稿都是为演示核验流程构造的合成工程
> （CIFAR-10 训练配置），不是任何真实实验记录。平台固定案例的结果由平台自己运行产生。

## 输入

`sources/`：

```
config.yaml           batch_size: 64 / epochs: 10 / learning_rate: 0.001 / seed: 42 / gpu_memory: 40 GB
run.log               epoch 10/10  loss 0.231  val_acc 0.912 / training time: 3.5 h
notes.md              CIFAR-10, 50000 training images, 10000 test images / A100, 40 GB
```

`draft.md`：三段方法描述，共 11 个数值。

## 调用

```bash
SKILL_DIR=.
python3 "$SKILL_DIR/scripts/trace_numbers.py" --draft draft.md --sources sources \
        --checklist checklist.json --out work/report.json
python3 "$SKILL_DIR/scripts/emit.py" --draft draft.md --report work/report.json \
        --out output --case input/case.json
```

## 示意输出

```
output/
  methods.md     定稿章节
  numbers.csv    11 行：取值/单位/状态/来源/上下文
  checklist.md   应报项与问题
  result.json    status=success，traced_ratio=1.0
```

`numbers.csv` 的一行：

```
10   epoch   traced   config.yaml:3   We train the model for 10 epochs with batch size 64 ...
```

`result.json`：

```json
{ "status": "success", "stats": { "numbers": 11, "traced": 11, "traced_ratio": 1.0 } }
```

## 一次真实失败的样子（负对照）

把 `10 epochs` 改成 `12 epochs`、`40 GB` 改成 `16 GB`、加一句"after several runs"、删掉种子与数据集的描述：

```
untraced_number    数值 12 epoch 在材料中找不到出处
untraced_number    数值 16 gb 在材料中找不到出处
ambiguous_quantity 含糊量词 'several' 未给出具体取值
checklist_missing  缺少应报项：['随机种子', '数据集与规模', '划分比例']
```

退出码 1，`status=partial`。两类最危险的都点到了：编出来的数值、含糊替代精确值。

## 两次误报的教训

开发时好稿先后被判 4 条与 3 条"单位不符"：

1. `epochs: 10` 的单位在冒号**前面**，第一版只看数字后面 → 把键名也当单位后修复；
2. `64 and learning rate` 里的 `and` 被当成单位 → 加单位白名单后修复。

两次都是**好稿被冤枉**。检查工具最怕的不是漏报一次，而是让使用者习惯性忽略报告——所以负对照必须同时验证"该报的报"和"不该报的不报"。

## 第二轮：单位与区间

再补两类"看起来通过了其实没核"的情况：

| 草稿 | 材料 | 修前 | 修后 |
|-|-|-|-|
| `1200 mAh` | `battery_capacity: 1200 mAh` | 记为"1200，无单位"，**单位从未核对** | `traced`，单位 `mah` 对上 |
| `5 ppm` | `noise_floor: 5 ppm` | 同上（且句号让正则回退） | `traced`，单位 `ppm` 对上 |
| `10-12 percent` | 只有 `epochs: 10` 与 `layers: 12` | 两端各自溯源成功，**区间是编的** | `range_unverified` |

第三条最值得说：端点分别核对永远会放过"用两个无关参数拼出来的区间"。现在要求材料里必须有一处同时出现且本身是区间。

代价是未知单位不再被静默忽略，而是报 `unverified_unit` 让人确认——宁可多看一眼。
