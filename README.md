# Multisim Toolkit

用于检查、重排和批量仿真 Multisim 14 工程的命令行工具包。可从已有 `.ms14` 读取元件和网络、预览版面、比较走线，并把调整结果另存为新工程。

## 安装

准备 Python 3.9+ 和 Node.js 18+，进入仓库目录后运行：

```powershell
python -m pip install -r requirements.txt
npm ci --ignore-scripts
```

编解码、结构检查和版面预览可以脱离 Multisim 运行。瞬态仿真和探针查询需要装有 Multisim 14.x 的 Windows，以及注册好的 COM 接口。编解码依赖锁定为 `electronics-workbench-decoder@0.2.0`，授权信息见 [发布说明](docs/releasing.md)。

## 检查一个工程

下面以 Windows PowerShell 为例。将 `design.ms14` 换成自己的工程路径。

```powershell
New-Item -ItemType Directory -Force work | Out-Null
python ms14.py decode "design.ms14" "work/design.xml"
python ms14.py validate "work/design.xml"
python tools/inspect_project.py "work/design.xml"
python tools/preview_layout.py "work/design.xml" "work/layout.png"
```

预览中的绿框对应符号所占区域，红线和红点来自工程里的导线和接点。也可用 `inspect_project.py --nets` 查看网名和编号。

## 重排和验证

```powershell
python tools/relayout.py --layout examples/layout_tables.py --input work/design.xml --output work/relaid.xml
python tools/layout_audit.py work/design.xml work/relaid.xml
python ms14.py encode work/relaid.xml work/relaid.ms14
```

`examples/layout_tables.py` 默认保留原布局。按项目的位号和引脚坐标填写 `LAYOUT` 后可移动元件并保留原有接点。整图重布时，可在确认网名唯一后填写 `NET_WIRES` 并用 `REUSE_TRUNKS = True` 合并共享线段。版面表为 Python 文件，运行时只传入自己编写或已审查的文件。最后在 Multisim 打开新工程，检查连线和运行波形。更多细节见 [版面设计](docs/05-版面设计原则.md) 和 [验证记录](docs/06-接线与编辑验证.md)。

## 改参与仿真

```powershell
python tools/set_params.py --input work/design.xml --list --refs VS,RW
python tools/set_params.py --input work/design.xml --output work/case.xml --source VS --peak 4
python ms14.py encode work/case.xml work/case.ms14
```

先确认参数编号。`--peak` 的默认槽位为 1，可通过 `--peak-slot` 指定。`--pot` 的滑块修改针对旧共射示例所用的 100 kΩ 交互电位器，其他元件变体需另行核对。

在 Multisim 保存带探针的工程后，用 32 位 Windows PowerShell 调用 COM：

```powershell
$ps32 = "$env:WINDIR\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
& $ps32 -NoProfile -File tools/probe_outputs.ps1 -Ms14 work/case.ms14
& $ps32 -NoProfile -File tools/run_transient.ps1 -Ms14 work/case.ms14 -OutCsv work/case.csv -TStop 0.25
```

`measure.py` 和 `plot_waveforms.py` 可处理共射放大实验的时间序列与电压差。需要交付 Multisim 原生波形时，直接在 Multisim 取图。探针与 COM 的详细用法见 [COM 接口说明](docs/02-COM接口速查.md)。

## Codex Skill

从工具包目录打开 Codex，输入 `$multisim-toolkit`，再提供工程路径和任务，例如“检查三角波支路的分叉和走线”。仓库内的 [SKILL.md](.agents/skills/multisim-toolkit/SKILL.md) 会指引 Codex 调用同一套命令。

## 本地验证

```powershell
python -m unittest discover -s tests -v
```

测试使用程序生成的绘图 XML，无需实验数据和 Multisim。要检查具体电路，再用自己的工程复现上述流程。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。编解码器沿用上游的 ISC 许可证，详见[发布说明](docs/releasing.md)。
