# 冰汽时代（Frostpunk）修改器 v1.0.0

面向 Steam 单机游戏《冰汽时代》（Frostpunk，AppID `323190`，v1.6.2 x64 Liquid Engine）的 **美观化纯外部内存修改器与 Steam 云存档保护工具**。

## 核心特点

- **零改包、零注入**：纯 Win32 API（`OpenProcess` / `ReadProcessMemory` / `WriteProcessMemory`）外部读写，绝不改动 `Frostpunk.exe` 或游戏目录任何文件，也绝不碰 `steam_api64.dll`。
- **AOB 特征码自动定位**：启动时自动在 `.text` 段解析 `FrostpunkCheatSystem`、`FrostpunkEconomy`、`FrostpunkCitizenHopeSystem`、`FrostpunkCitizenDiscontentSystem` 全局指针（带 v1.6.2 RVA 回退）。
- **城市资源即时调控**：实时读取并修改煤炭、木材、钢材、生食材、食物配给、蒸汽核心、义肢及剧本专属资源；支持自定义数量、`+500`、补满当前上限、一键仓库扩容（自动抬高上限防止被引擎截断）。
- **引擎原生功能与热键**：直接控制引擎内建 `FrostpunkCheatSystem` 标志位（实测与 `FrostpunkAchievementsSystem` 无禁用关联），支持 `F1–F9` 全局热键；**自动保留游戏自身默认标志位（`0x00000008`）**，并在退出修改器时默认清空全部修改器标志。
- **希望值 / 不满值实时监测**：精准读取城邦当前平均希望与不满百分比及市民人数，配合 `F7 / F8` 实现情绪与危机保护。
- **Steam 云存档零干扰**：所有历史备份均隔离存放于 `%LOCALAPPDATA%\FrostpunkTrainer\backups\<时间戳>\` 并附带 SHA256 校验清单，绝不向 `userdata\<账号ID>\323190\remote\` 写入任何额外文件；游戏运行时自动拦截还原操作以防云冲突。

## 热键与功能说明（F1–F9）

| 热键 | 功能 | 说明 |
|---|---|---|
| `F1` | 无限资源 | 建造与消耗资源时不扣除库存 |
| `F2` | 瞬间建造 | 所有放置的建筑与设施立即完成施工 |
| `F3` | 瞬间研发科技 | 工作站当前研究的科技立即完成 |
| `F4` | 法典无冷却 | 签署法律后无需等待冷却即可继续颁布 |
| `F5` | 侦察队瞬间抵达 | 霜地侦察队与运输队移动耗时归零 |
| `F6` | 市民永不死亡 | 阻止市民因严寒、疾病或饥饿死亡 |
| `F7` | 冻结市民状态 | 冻结饥饿、生病、寒冷等市民生理与情绪状态变化 |
| `F8` | 无危机放逐判定 | 禁用希望过低/不满过高触发的最后通牒判定 |
| `F9` | 任意位置建造 | 放宽地形与道路放置校验 |

另有 4 项高级全解锁开关（无默认热键，建议先备份云存档）：解锁全部科技层级、解锁全部建筑、解锁全部法典、解锁全部隐藏项。

## 使用方法

### 方式一：运行单文件可执行程序（推荐）

1. 前往本仓库 [Releases](https://github.com/yizang215/frostpunk-trainer/releases) 下载 `Frostpunk-Trainer-v1.0.0.exe`。
2. 双击运行修改器，点击「通过 Steam 启动游戏」（或先自行通过 Steam 启动并读档进入城市界面）。
3. 顶部状态显示「● 已连接对局」后，即可在「资源与城邦」或「引擎功能（热键）」页使用全部功能，也可直接按 `F1–F9` 切换。

### 方式二：从源码运行

```bash
pip install PyQt5 pefile
python trainer.py
```

### 命令行模式

```bash
python trainer.py --backup-saves
python trainer.py --launch
python trainer.py --probe
```

### 自行打包 EXE

```powershell
pip install PyQt5 pefile pyinstaller
pyinstaller --noconfirm --onefile --windowed --name "冰汽时代修改器" --icon "frostpunk_trainer.ico" trainer.py
```

## Steam 云存档兼容性说明

- AppID `323190` 的 Steam Cloud 同步 `<Steam>\userdata\<账号ID>\323190\remote\` 目录下的 `saves\*.save`、`ProfileData.bin` 与 `settings\keybindings.settings`。
- 本工具**完全不向**上述云同步目录写入任何 `.bak_*` 或临时文件；「一键备份至非云端目录」会将存档独立复制至 `%LOCALAPPDATA%\FrostpunkTrainer\backups\`。
- 默认开启「退出修改器时自动清空作弊标志（推荐）」，确保保存游戏后存档内仅保留游戏自身默认状态位。
- 默认通过 `steam://rungameid/323190` 启动游戏，确保 Steam Cloud 正常拉取与上传。

## 目录结构

```text
frostpunk-trainer/
├── trainer.py              # PyQt5 主程序（美观化 4 分页界面 + 全局热键 + CLI）
├── src/
│   ├── win32_mem.py        # 纯 ctypes Win32 内存读写与 AOB 特征码扫描器
│   ├── frostpunk_engine.py # Frostpunk v1.6.2 核心系统指针解析、资源与标志位控制
│   └── cloud_saves.py      # Steam 云存档探测、独立非云端备份与 SHA256 校验还原
├── tools/
│   ├── live_probe.py       # 实机只读内存探测脚本
│   └── selftest.py         # 离线语法 / AOB 唯一性 / 云存档隔离自检
├── frostpunk_trainer.ico   # 应用图标
├── 启动修改器.bat           # Windows 便捷启动脚本
├── LICENSE                 # MIT 许可证
└── README.md
```

## 注意事项与免责声明

- 本工具仅适用于单机本地游玩与技术学习研究。
- 本仓库仅包含自研源码、自检脚本与文档，不包含任何游戏资源、二进制程序或个人存档。
- 如游戏以管理员权限运行，请同样以管理员权限运行本修改器。
- 修改资源或开启高级全解锁前，建议先点击「立即备份云存档」。
