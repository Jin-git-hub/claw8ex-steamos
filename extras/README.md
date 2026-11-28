# extras

## hint.py：在游戏画面顶部显示一行文字

SteamOS 游戏模式下，在正在运行的游戏上方显示一条文字，几秒后自动消失。不抢手柄和键盘输入，不留后台程序。

```bash
DISPLAY=:0 python3 hint.py "往左走，和穿红衣服的人对话"
DISPLAY=:0 python3 hint.py --secs 30 --size 20 "停留 30 秒，20 号字"
DISPLAY=:0 python3 hint.py --bottom "显示在屏幕底部"
DISPLAY=:0 python3 hint.py --clear
```

以登录用户（deck）身份运行，比如通过 SSH。它不是补丁的一部分，`setup.sh` 不会安装它。

做法和 gamescope 的相关行为见 [docs/07-findings.md](../docs/07-findings.md)。在 gamescope 3.17 上实测可用；`gamescopectl screenshot` 截不到它，因为默认截图不含叠加层。
