# Windows x64 本地打包

在当前 Linux 云环境的项目根目录运行

```bash
bash scripts/package-windows.sh
bash scripts/test-windows.sh
```

第一条命令生成 `dist/daili-windows-x64.zip`，可用第一个参数指定输出目录。第二条命令用本机 Wine、Xvfb 和 xdotool 验证 ZIP，可用第一个参数指定 ZIP 路径。打包本身无需 Wine、网络、Git、旧版前端或 Rust 工具链。

解压后，双击 `daili-desktop.exe` 查看默认配置。运行 `daili-cli.exe self-check` 验证内置逻辑。两者均为 Windows 10/11 x64 原生程序，未签名。预览窗口不会改变系统代理，完整交互界面和内核控制尚未完成。包内不含代理内核或驱动。

## 离线构建环境

- 默认使用 `/workspace/.daili/windows-sdk`。离线套件使用源码目录旁的 `windows-sdk`。可设置 `DAILI_SDK` 指向其他同结构的本地工具包。
- 套件面向 Debian 13 x86-64，主机需要 Bash、Python 3、GNU coreutils、objdump、Clang 运行库依赖和可写的 /tmp。使用 tar 解包以保留工具权限和符号链接。
- 工具包固定 Blood 0.0.25、Clang 与 LLD 16、MinGW-w64、GCC 12 的运行库和 package.lock 对应的九个依赖。构建会校验 SDK，在独立临时目录内复制依赖并执行冻结检查。升级依赖时须同步更新离线工具包。
- Blood 产生 Windows x64 COFF 对象和资源。链接驱动用 MinGW-w64 的启动代码、系统导入库和栈探测函数完成链接。应用代码使用 Blood。打包前检查 PE 类型、子系统和 DLL 白名单，验证 ZIP 后再替换旧文件。
- 测试脚本默认使用当前环境的 `/workspace/.daili/cross`，可用 `DAILI_WINE_HOME` 指向同结构的测试目录。离线构建套件不含 Wine。Windows 真机测试和签名需另行进行。
