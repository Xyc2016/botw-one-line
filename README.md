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

## 快速复现步骤（是否只要填环境变量就行？）

**需要准备 3 个运行前提 + 填写 `.env` 环境变量，即可一条命令从零出片：**

### 1. 安装基础依赖
- **Python ≥ 3.10**：
  ```bash
  pip install -r requirements.txt
  ```
- **FFmpeg**（用于视频封装与 `-14 LUFS` 响度规范）
- **Blender 4.2+**（用于 Cycles 路径追踪 3D 镜头渲染）

### 2. 配置 `.env` 环境变量
```bash
cp .env.example .env
```
编辑 `.env`，填入：
- `BOTW_CONTENT_DIR`：你本机合法备份的 Wii U 版 BotW `content/` 目录路径
- `BOTW_CASTLE_MODEL` / `BOTW_PILLAR_MODEL` / `BOTW_TEMPLE_MODEL`：对应 `Model/` 目录下的 `.sbfres` 文件名
- `BLENDER_BIN`：本机 Blender 4.2+ 可执行文件路径（如果在 PATH 中填 `blender` 即可）
- `BGM_PATH`：你选定的背景音乐 `.mp3`/`.wav` 路径（不填则输出静音视频）

> 演示版配乐采用 CC-BY 3.0 免费可商用曲目：*"Rise of a Kingdom"* by Alex-Productions（发布视频时按 CC-BY 3.0 要求在简介署名即可）。

### 3. 一键生成 1080p 完整视频（同时导出 `.blend` 工程）
```bash
chmod +x run_all.sh
./run_all.sh
```
最终成品会输出到 `renders/hyrule_one_line_full_1080p.mp4`，Blender 工程文件会保存在 `build/frames_3d_castle/scene.blend` 与 `build/frames_3d_temple/scene.blend`（均已加入 `.gitignore`，不会被提交）。

---

## License
MIT License — 仅适用于本仓库原创代码，不包含任何第三方游戏数据或音乐素材。
