# Multisim COM 接口速查

`MultisimInterface.MultisimApp` 是 Multisim 14 提供的自动化对象。
**32 位 COM 组件**，必须由 32 位进程创建。

```
C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe
```

64 位的那个会抛 `REGDB_E_CLASSNOTREG`（类未注册）。

## 一、最小可用流程

```powershell
$app = New-Object -ComObject MultisimInterface.MultisimApp
$app.Connect()                                     # 连到已运行的实例，没有就拉起
$c = $app.OpenFile($ms14Path)                      # 返回一个 circuit 对象

$outs = $c.EnumOutputs(0)                          # 0 = 分析输出（探针）
foreach ($o in $outs) {
    [void]$c.SetOutputRequest($o, 2, $rate, $points, $false)
}
[void]$c.RunSimulation($TStop, $false)             # 第二个参数 = ? 传 false
$timed = $false
[void]$c.WaitForNextOutput([ref]$timed, 120000)    # 超时毫秒

foreach ($o in $outs) {
    $d = $null; $method = 0
    [void]$c.GetOutputData($o, [ref]$d, [ref]$method)
}

[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($c)
[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($app)
```

## 二、方法表

| 方法 | 签名 | 说明 |
|---|---|---|
| `Connect()` | `()` | 连上实例。之后 `Version`、`LastErrorMessage` 可读 |
| `OpenFile(path)` | `(string) → circuit` | 失败返回 null，原因看 `LastErrorMessage` |
| `EnumOutputs(kind)` | `(int) → list` | `0` = 分析输出。元素是**对象**，`[string]` 转换得到 `V(PR_XX)` |
| `SetOutputRequest(...)` | `(out, kind, rate, points, flag)` | 见下节，**参数顺序反直觉** |
| `RunSimulation(tstop, flag)` | `(double, bool)` | `tstop` 单位秒。无返回值 |
| `WaitForNextOutput([ref]t, ms)` | | `t` 为 true 表示超时 |
| `GetOutputData(out, [ref]d, [ref]m)` | | **无有意义返回值**，成功看 `d` 是否 null |
| `LastErrorMessage` | 属性 | 上一次调用的错误文本 |
| `Version` | 属性 | 版本字符串 |

## 三、`SetOutputRequest` 的两个数字

这是最容易错的地方。签名看起来像"点间隔、点数"，实际是：

```
SetOutputRequest(output, kind, RATE, MAXPOINTS, flag)
                               ↑     ↑
                     每秒采样点数   总点数上限
```

实测（Multisim 14.3，0.25 s 仿真）：

| rate | maxpoints | 返回点数 |
|---|---|---|
| 100000 | 20000 | 20001 |
| 80000 | 20000 | 20001 |
| 80000 | 2000 | 2001 |
| 20000 | 80000 | 5001 |

规律：`min(rate * tstop, maxpoints) + 1`。

**踩过的坑**：把这两个参数写反成 `(100000, 1e-5)`，返回的就是空数组，
而错误表现是 `GetOutputData` 出来 null——看上去像"探针坏了"，
实际是调用参数错了。`run_transient.ps1` 现在按 `rate = Points / TStop`
自动算，只要传目标总点数。

## 四、`GetOutputData` 的返回结构

`System.Double[,]`，二维数组。布局是：

```
            sample 0    sample 1    sample 2  ...
row 0       t=0         t=dt        t=2dt
row 1       v0          v1          v2
```

即 **行是通道（0=时间, 1=数值），列是采样点**。索引写成 `$d.GetValue(1, $i)`。

两个注意：

1. **没有有意义的返回值。** 不要 `if (-not $c.GetOutputData(...))`——那个返回值
   恒为某个值，与成功无关。判据是 out 参数 `$d` 是否为 `$null`。
2. 拿时间轴要从矩阵第 0 行取，不要自己按 `dt` 生成——末点会差一个采样。

`run_transient.ps1` 的正确写法：

```powershell
$d = $null; $method = 0
[void]$c.GetOutputData($o, [ref]$d, [ref]$method)
if ($null -eq $d) { Fail ("no data for " + $o) }
$points = $d.GetLength(1)
...
$time[$i] = [double]$d.GetValue(0, $i)
$vals[$i] = [double]$d.GetValue(1, $i)
```

## 五、输出名从哪来

`EnumOutputs(0)` 返回的名字是 `V(探针名)`，例如：

```
OUTPUTS V(PR_VC) V(PR_VE) V(PR_VI) V(PR_VO)
```

- 只有**电压探针**会出现在这里。没有探针就没有输出，`RunSimulation` 之后
  也拿不到任何东西。
- 探针必须在保存工程时就已注册，且**名字不能变**。改名后它从列表里消失
  （注册表按名字索引）。
- 探针原点必须**正好落在导线上**，差一个单位不算。

排查顺序：先跑 `tools/probe_outputs.ps1`，它只打开工程、列输出、不做仿真。
如果那里就是空的，别怀疑仿真，去查探针。

## 六、已知的崩溃

**同一个 `$app` 上反复 `OpenFile`/`Close` 会 `AccessViolationException`**，
栈在 `System.Management.Automation.ComInterop.NativeMethods.VariantClear`。
一旦发生，进程就废了。

对策：**一个 PowerShell 进程只开一个工程**。批量跑工况时用 shell 循环，
每个工况单独启动一个 32 位 PowerShell 进程运行 `tools/run_transient.ps1`。

排查采样设置时，可以只 `OpenFile` 一次，在同一个电路对象上换不同的
`SetOutputRequest` 参数重复仿真（这是同一个 circuit 上重复 `RunSimulation`，
是安全的）。

## 七、慢在哪

| 操作 | 典型耗时 |
|---|---|
| `Connect()`（冷启动 Multisim） | 20–40 s |
| `OpenFile`（247 KB 工程） | 3–8 s |
| `RunSimulation(0.25)` + `WaitForNextOutput` | 2–6 s |
| `GetOutputData` 每通道 20000 点 | <1 s |

所以瓶颈是进程启动和开文件。四个工况串行约 1.5 分钟。
不要为了"省时间"在一个进程里循环——见上一节的崩溃。

## 八、查看自动化接口成员

如果已经通过 `OpenFile` 取得电路对象 `$c`，可以在 PowerShell 查看方法和属性。

```powershell
$c.PSObject.Members | Where-Object { $_.MemberType -in 'Method','Property' }
```

报告需要 Multisim 原生界面时，在软件里打开工程或示波器并截图。`preview_layout.py` 输出的是布线检查图。
