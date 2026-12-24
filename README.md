# botw-one-line · 一笔贯通海拉鲁

用一条不间断的三维感知最短路径（3D-aware TSP），串联《塞尔达传说：旷野之息》海拉鲁大世界全部 **1,193 处普通模式宝箱**（及片尾彩蛋 **+900 颗克洛格果实 = 2,093 处全收集**），结合 **Blender 4.2 Cycles 3D 渲染 + 6K 地图动态运镜 + 希卡石板战术 HUD** 自动生成 1080p 成片的完整代码管线。

> **版权与免责声明 / Legal Notice**
> 本仓库**仅包含原创算法、解包器代码、Blender Python 建景脚本、前端代码与合成管线**，**不包含任何游戏资产、3D 模型、贴图、音频或渲染成片产物**。使用者需自行合法拥有本地游戏备份文件，并通过 `.env` 环境变量指向本地路径。

---

## 核心模块一览

| 文件 | 作用 |
| :--- | :--- |
| `scripts/fetch_map_and_chests.py` | 从开源社区 `zeldamods/objmap` 公开接口拉取宝箱/克洛格坐标与 6K 地图瓦片 |
| `scripts/build_route.py` | 以三维高差加权距离执行 Greedy + 2-opt + Or-opt 求解 1,193 处宝箱最短路径（190.16 km）与 2,093 点呀哈哈彩蛋网（266.62 km），统计真实卢比/武器/爬升珠峰数据 |
| `scripts/extract_sbfres.py` | 纯 Python 实现的 Yaz0 + Wii U BFRES v4.5 (`FMDL`/`FVTX`/`FSHP`) 3D 网格提取器，从本地游戏文件导出 `.obj` |
| `scripts/extract_terrain.py` | （可选）纯 Python 解析 TSCB + Yaz0/SARC 提取 16-bit 无损地形高度场 |
| `scripts/erode_terrain.py` | （可选）热力崩塌侵蚀 + 粒子水力侵蚀 + 领域扭曲脊状多分形地形雕刻 |
| `scripts/blender_render_3d.py` | Blender 4.2+ Cycles 脚本：自动导入本地提取的 3D 地标模型、赋予月光石雕 + AO 材质、生成发光希卡青蓝 3D 路径与琥珀金节点并运镜渲染（加 `--save-blend` 可顺带导出 `.blend` 工程文件） |
| `scripts/assemble_1080p.py` | 多进程并行渲染 1080p 24fps 希卡地平线星球片头、六边形锁定、3D 复合角标、6K 全图巡游与底部希卡仪表盘，调用 FFmpeg 做 `-14 LUFS` 响度标准化封装 |
| `web/` | 浏览器交互式预览源码（Three.js + Canvas2D 战术 HUD） |

---

## 运行前准备（Checklist）

已从零实测验证 `./run_all.sh` 全流程跑通（CPU 模式下全程约 **12 分钟**，最终生成 82 秒 1080p 24fps 成片 + 两份 `.blend` 工程）。运行前请按以下 4 步准备：

### 1. 基础软件环境
- **操作系统**：Linux / WSL2 / macOS（Windows 建议在 WSL2 或 Git Bash 下运行）
- **Python ≥ 3.10**，安装依赖：
  ```bash
  pip install -r requirements.txt
  ```
- **FFmpeg**（确保 `ffmpeg` 在 `PATH` 中，用于视频编码与 `-14 LUFS` 响度混音）
- **Blender 4.2+**（用于 Cycles 路径追踪 3D 渲染；支持便携版，在 `.env` 里指定可执行文件路径即可）
- **中文字体**：脚本会自动检测 Windows/WSL 的微软雅黑（`msyhbd.ttc` / `msyh.ttc`）或 Linux 的 `NotoSansCJK-Bold.ttc`；若系统未安装，请先安装思源黑体或在 `.env` 里指定 `FONT_ZH_PATH`
- **联网环境**：第 1 步需访问 `radar.zeldamods.org` 与 `objmap.zeldamods.org` 拉取公开的宝箱/呀哈哈坐标与 6K 地图瓦片

### 2. 本地游戏备份文件（仅支持 Wii U 版格式）
- 需要你本机合法备份的 **Wii U 版**《塞尔达传说：旷野之息》`content/` 目录（包含 `Model/` 下的 `.sbfres` 文件）。
- `scripts/extract_sbfres.py` 解析的是 **Wii U 大端序 BFRES v4.5**；Switch 版为小端序 BFRES v9+，目前暂不支持。
- 你需要在自己本地的 `content/Model/` 目录下确认 3 个地标 `.sbfres` 文件名（海拉鲁城堡主体、城堡古代石柱、时光神殿主体），并填入 `.env`。

### 3. 背景音乐（可选）
- 准备一首 `.mp3` 或 `.wav` 配乐，并在 `.env` 中设置 `BGM_PATH`。
- 演示版采用 CC-BY 3.0 免费可商用曲目：*"Rise of a Kingdom"* by Alex-Productions（发布视频时按 CC-BY 3.0 协议在简介署名即可）。
- 如果留空不填 `BGM_PATH`，管线依然可以正常运行，输出无声版 1080p MP4。

### 4. 配置 `.env` 环境变量
```bash
cp .env.example .env
```
编辑 `.env`（支持带空格的路径，建议用双引号包裹）：
```ini
BOTW_CONTENT_DIR="/path/to/your/wiiu/botw/content"
BOTW_MODEL_DIR=Model
BOTW_CASTLE_MODEL=<your_castle_model>.sbfres
BOTW_PILLAR_MODEL=<your_pillar_model>.sbfres
BOTW_TEMPLE_MODEL=<your_temple_model>.sbfres
BLENDER_BIN=/path/to/blender
BGM_PATH=/path/to/your/music.mp3
# 可选：若系统未自动检测到中文字体，手动指定路径
# FONT_ZH_PATH=/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc
```

---

## 一键运行与产物说明

配置好 `.env` 后执行：
```bash
chmod +x run_all.sh
./run_all.sh
```

脚本会依次执行 5 个阶段：
1. `[1/5]` 从 `zeldamods` 拉取公开宝箱/呀哈哈数据并拼接 `data/hyrule_6k.jpg`（6144×5120）
2. `[2/5]` 求解 1,193 宝箱三维 TSP（约 12 秒）与 2,093 点呀哈哈彩蛋网，输出 `data/route_data.json`
3. `[3/5]` 从本地 Wii U `.sbfres` 提取 3 个地标 `.obj` 到 `data/extracted_models/`
4. `[4/5]` 调用 Blender 4.2 Cycles 渲染 144 帧海拉鲁城堡 + 120 帧时光神殿（CPU 约 10 分钟），同时导出工程文件：
   - `build/frames_3d_castle/scene.blend`
   - `build/frames_3d_temple/scene.blend`
5. `[5/5]` 16 核多进程渲染 1,968 帧 1080p 画面并封装 `-14 LUFS` 音频（约 1 分钟），输出最终成片：
   - `renders/hyrule_one_line_full_1080p.mp4`（82 秒，1920×1080 @ 24fps）

> `.env`、`data/`、`build/`、`renders/` 及所有 `.obj` / `.blend` / `.mp4` / `.mp3` 文件均已加入 `.gitignore`，不会误提交到仓库。

---

## 常见问题

- **Q：能直接打开 `.blend` 文件自己改运镜或材质吗？**
  可以。跑完第 4 步后，直接用 Blender 4.2+ 打开 `build/frames_3d_castle/scene.blend` 或 `build/frames_3d_temple/scene.blend` 即可查看完整节点、灯光、3D 路径曲线和相机关键帧。
- **Q：跑出来的视频里中文字体显示方块怎么办？**
  安装思源黑体（`sudo apt install fonts-noto-cjk`）或在 `.env` 中设置 `FONT_ZH_PATH` 指向任意 `.ttf`/`.ttc`/`.otf` 中文字体文件。
- **Q：想只跑其中某一步？**
  直接单独运行 `scripts/` 下对应脚本即可，所有脚本都会自动读取根目录的 `.env`。

---

## License
MIT License — 仅适用于本仓库原创代码，不包含任何第三方游戏数据或音乐素材。
