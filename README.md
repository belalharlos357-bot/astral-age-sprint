# Astral Age Sprint — One Minute of Star Magic

[![make.fun · Astral Age Sprint](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![rank](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/belalharlos357-bot/astral-age-sprint/rank.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)
[![reward](https://make.fun/badge/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c/belalharlos357-bot/astral-age-sprint/reward.svg)](https://make.fun/bounty/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c?utm_source=github&utm_medium=readme&utm_campaign=u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c)

比赛链接：https://make.fun/c/u-gentle-panda-11-7394-astral-age-sprint-one-minute-cc1ccc1c

## 作品说明

一支 32 秒竖屏 80s New Age 星空魔法预告片：同一名兜帽旅者贯穿 8 个镜头，
从铬环行星地平线启程，展开金色符文法阵，唤醒水晶方尖碑与铬金字塔光束，
踏过传送门进入漂浮水晶星野，在星图漩涡中睁眼，沿光之桥走向轨道环神殿，
在超新星绽放中点燃符文，最后走向铬海日出。

- 主角造型每镜一致：深紫斗篷、金边兜帽、发光青眼、水晶法杖（程序化绘制精灵，多尺度复用）
- 8 镜 x 4 秒：慢推镜、星野视差、符文脉动、星云漂移，每镜真实连续运动
- 风格：深靛/紫星云 + 品红青铬色 + 金符文 + 轻噪点/暗角，铬字大字标题
- 音乐：numpy 合成 Am–F–C–G New Age pad 和弦 + 轻琶音 + 星光点缀（立体声）
- 全部原创程序化生成：无外部素材、无真人、无借用 IP、无库存/采样内容

## 运行方式

生成视频（需要 Python 3、Pillow、numpy 与 ffmpeg）：

```bash
python3 make_video.py   # 在本目录生成 video.mp4（720x1280、24fps、32 秒、H.264+AAC）
```

生成评委拼图 keyframes.jpg（按比赛规则命令：ffprobe 取时长，8 个采样点抽帧
scale/pad 到 248x441 后 tile=4x2 拼图）：见仓库构建记录。

评判入口（仅标准库）：

```bash
python3 main.py         # 把 keyframes.jpg 复制到 $MAKEFUN_OUTPUT_DIR/entry.png 并打印路径
```

## 文件清单

- `video.mp4` — 成片（竖屏 720x1280、32 秒、H.264 + AAC、yuv420p、faststart）
- `make_video.py` — 制作视频的程序源码（固定随机种子，可复现）
- `keyframes.jpg` — 8 张 still 拼图（1004x886），由规则命令从 video.mp4 生成
- `main.py` — 评判入口：复制 keyframes.jpg 到输出 entry.png
