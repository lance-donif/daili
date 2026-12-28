# Daili

Blood 0.0.25 编写的 Windows x64 代理控制端。代理内核作为独立进程运行。构建和验证在本机进行，详见 [Windows 离线打包](WINDOWS.md)。

## 使用独立配置目录

使用环境变量 `DAILI_HOME` 指定配置目录。默认位置为 Windows 的 `%LOCALAPPDATA%\Daili` 或 Linux 的 `$XDG_CONFIG_HOME/daili`（未设置时为 `~/.config/daili`）。不要将包含订阅凭据的配置或备份公开。

```powershell
.\daili-cli.exe init
.\daili-cli.exe settings
.\daili-cli.exe set mixed_port 17897
.\daili-cli.exe profile-import .\profile.yaml
.\daili-cli.exe backup .\backup.zip
.\daili-cli.exe restore .\backup.zip
.\daili-cli.exe watch
```

`watch` 每 250 毫秒检查一次 settings.yaml 和 profile.yaml，将有效的一对配置原子写入 active.json。解析失败时保留上次快照，可用 `logs` 查看结果。备份只包括这两个 YAML 文件，恢复前限制解压大小并检查内容，凭据没有加密。不要在共享目录中运行。
