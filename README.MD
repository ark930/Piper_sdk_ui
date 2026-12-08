# Piper_sdk_ui

[EN](README(EN).md)


## macOS 原生桌面版

已在 Apple Silicon、macOS 26.7.3、Python 3.12、candleLight USB-CAN（`1d50:606f`）和 PiPER 固件 `S-V1.9-0` 上验证。Mac 通过 libusb 直接访问转接器的通道 0，使用经典 CAN 1 Mbit/s。夹爪控制适配标准 70 mm 夹爪。

已有 Homebrew 的 Mac，可在终端中从存放项目的目录执行：

```sh
git clone https://github.com/ark930/Piper_sdk_ui.git
cd Piper_sdk_ui
brew install uv libusb
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-macos.txt
./PiPER.command
```

完成安装后，在 Finder 双击 `PiPER.command`，或在仓库根目录执行 `.venv/bin/python piper_ui.py`。打开的窗口标题为 **PiPER SDK UI · macOS**。

1. 给机械臂上电，接好 USB-CAN。点击 **查找适配器**，选择与该机械臂相连的 USB 地址，再点 **连接**。连接只触发六次电机限位查询。收到反馈后，表格显示六轴角度、驱动状态和可用角度范围。
2. 若显示 `TEACHING_MODE`，在示教时将机械臂摆到规定的机械零位并支撑好。腕部示教灯常亮绿色时，短按一次结束录制，等灯熄灭。打开 **控制 → 待机** 并确认，等「实时反馈」的模式显示 **STANDBY**。若已是待机，可直接进行下一步。[松灵手册 §2.11](https://device.report/m/5ce7a2ea65ebb6d9e00371a2a2b073e7dbb169f8eac13f5d3d405f63c531d884)

   **使能六轴** 需要待机或 CAN 控制模式、正常的机械臂和驱动器状态、完整反馈，以及位于 SDK 和实机共同限位内的起姿。表中的“越限”标出具体关节。重新读取电机限位后需要再次使能。
3. 点 **使能六轴**，等六个驱动器确认。选择一个关节，目标框会带入该轴实测角度。输入绝对角度和速度（初始 5%），点 **发送关节目标**。程序使用发送时另外五轴的实测角度。**六轴回零** 会移动所有关节。夹爪开度单位为 mm，点击 **发送夹爪目标** 后生效。
4. **诊断** 显示末端位姿和六轴正解。连接时会读取各电机最大速度，点击查询可读取固件和六轴最大加速度。**配置** 支持设置主从角色、安装方向、夹爪零点和恢复默认电机限位。配置前需支撑机械臂并失能六轴，写入夹爪零点还需失能夹爪。
5. 需要停止时点击 **停止**。支撑好机械臂后可使用 **失能六轴** 或 **复位**。断开 USB、关闭窗口只是结束本地通信，电机可能仍然使能。关键反馈过期 0.5 秒或报告故障时，界面撤销本次运动权限；恢复连接后需再次手动使能。

### 写入单个关节的零点

1. 支撑机械臂，确认六轴均显示 **失能 (0x00)**。按本型号的单关节标定要求，将所选关节摆到规定的参考位置并保持静止。腕部的单关节写零与 J4–J6 的 CPV 联合标定使用不同流程，仅凭旧角度或行程中点无法确定写入姿态。[松灵 SDK 标定示例](https://github.com/agilexrobotics/piper_sdk/blob/master/piper_sdk/demo/V2/piper_set_joint_zero_cpv.py)
2. 打开 **配置**，从 **选择要标定的关节** 中选 J1–J6 的一轴，点 **写入关节零点**。确认框显示轴号和实时角度。确认后只向该轴发送一次零点配置。界面允许在待机或 CAN 模式、正常或急停状态下发起写入，要求反馈完整且无故障。若当前读数因旧零点而越出软件限位，仍可标定。
3. 看到 **控制器已确认** 后，回到规定的机械零位姿态，核对该轴的实时角度。若显示 **结果未知**，请先查看角度并检查连接。软件会继续监听应答，期间禁止重复写入。控制器确认与现场零位核对是两个步骤。

若适配器列表为空，可用 `system_profiler SPUSBDataType` 核对设备是否出现在 macOS 的 USB 树中。若显示 USB busy，请先关闭占用这个适配器的程序或虚拟机，再重新连接。

从仓库根目录运行离线验证：

```sh
.venv/bin/python -m unittest discover -s tests -v
```

测试通过时输出 `OK`。测试使用虚拟 CAN 和模拟 USB，涵盖关节与夹爪命令、重连、过期反馈、限位和部分发送失败。实机验证覆盖 USB-CAN 双向限位查询、反馈显示、固件读取和重新连接；运动与配置写入使用虚拟总线验收。

## Ubuntu 版本

|Ubuntu |STATE|
|---|---|
|![ubuntu18.04](https://img.shields.io/badge/Ubuntu-18.04-orange.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|
|![ubuntu20.04](https://img.shields.io/badge/Ubuntu-20.04-orange.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|
|![ubuntu22.04](https://img.shields.io/badge/Ubuntu-22.04-orange.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|

Test:

|PYTHON |STATE|
|---|---|
|![python3.6](https://img.shields.io/badge/Python-3.6-blue.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|
|![python3.8](https://img.shields.io/badge/Python-3.8-blue.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|
|![python3.10](https://img.shields.io/badge/Python-3.10-blue.svg)|![Pass](https://img.shields.io/badge/Pass-blue.svg)|

## 1 安装方法

克隆项目

```shell
cd $HOME
git clone https://github.com/agilexrobotics/Piper_sdk_ui.git
```

注：python版本为3.10，需要conda环境

安装系统依赖

```bash
sudo apt update -y
sudo apt install -y can-utils ethtool
sudo apt install -y qt5-qmake qtbase5-dev
```

python环境搭建

```bash
conda create -n piper_sdk_ui python=3.10 -y
conda activate piper_sdk_ui
pip3 install python-can
pip3 install piper_sdk
pip3 install pyqt5
```

## 2 快速使用

激活conda环境

```bash
conda activate piper_sdk_ui
```

运行ui文件

```bash
cd $HOME/Piper_sdk_ui
python3 ./piper_ui.py
```

你也可以将命令写入系统环境变量

查看虚拟环境所在路径

```shell
conda env list | grep piper_sdk_ui
```

显示一般如下

```shell
piper_sdk_ui                    /home/agilex/miniconda3/envs/piper_sdk_ui
```

然后操作如下，注意这里使用的bash，如果需要其它shell可能有细微区别，这里不赘述

```shell
echo "alias pui='$HOME/miniconda3/envs/piper_sdk_ui/bin/python ~/Piper_sdk_ui/piper_ui.py'" >> ~/.bashrc
source ~/.bashrc
```

然后即可以使用全局指令来打开ui

```shell
pui
```

### 2.2 功能

|Operation |Action|
|---|---|
|Find CAN Port按钮|寻找当前Can端口，需要输入root密码|
|（can0 / can*）选项|根据对应端口选择要操作的机械臂，显示端口是否被激活|
|can口重命名输入框|输入或更改端口名字，激活后应用|
|Activate CAN Port按钮|激活端口（按照表格顺序，在此之后的所有功能激活端口后才可以使用）|
|Enable按钮|机械臂使能|
|Disable按钮|机械臂失能|
|Reset按钮|机械臂重置，需要在设定为示教模式后执行一次（注意：重置后机械臂会掉落）|
|Gripper Zero按钮|机械臂夹爪零点设定|
|Go Zero按钮|机械臂前往零点|
|Joint Ctrl按钮|弹出关节控制窗口,控制机械臂关节运动,设置关节零点|
|控制窗口|控制滑块：滑动控制机械臂单关节运动|
| |Set Zero按钮：设置单关节零点，注意使用时会单关节失能|
| |Center按钮：所有关节回零点|
| |Random按钮：所有关节移动到一定范围内的随机位置|
| |All Set Zero按钮：设置6个关节的零点，机械臂会失能|
|（Slave / Master）选项|机械臂设置为从臂/主臂（主臂即为示教模式）|
|Config init按钮|机械臂设置全部关节限位、关节最大速度、关节加速度为默认值|
|Stop按钮|机械臂缓慢下落，使用后需要reset，并重新使能两次|
|hardware version按钮|输出（更新）机械臂主控固件版本在右上方文字框|
|Teach pendant stroke滑块|示教夹抓百分比放大100%-200%（设置主臂，值显示在右侧文字框）|
|Gripper stroke选项|设定正在使用夹爪的行程（默认为70，选择后confirm确认）|
|Gripper control滑块|夹爪使能并控制张合，值显示在右侧文字框|
|Gripper disable and clear err|夹爪失能清错（当夹爪过热保护报错时使用）|
|Status information reading选项|Start按钮开始/Stop停止（打印在右下文字框，并不断更新）|
| |Angle Speed Limit：读取机械臂的所有电机的最大角度和速度限制|
| |Joint Status：读取关节角消息|
| |Gripper Status：读取机械臂夹爪状态|
| |Piper Status：机械臂状态读取(不同模式状态)|
| |FK：读取机械臂控制及反馈信息各关节正解|
|Max Acc Limit按钮|打印当前关节最大加速度限制在右下角文字框|
|Installation position选项|选择机械臂安装方向（选择后confirm确认）|
| |Parallel：水平正装|
| |Left：侧装左|
| |Right：侧装右|
|Joint enable status 文本框|六位显示关节使能状态（1为使能，0为失能，底座上数第一个关节在前）|
|Cancel按钮|取消当前操作|
|Exit按钮|关闭窗口|

## Q$A

- **报错** ：libGL error: MESA-LOADER: failed to open iris: /usr/lib/dri/iris_dri.so: 无法打开共享目标文件: 没有那个文件或目录 (search paths /usr/lib/x86_64-linux-gnu/dri:\$${ORIGIN}/dri:/usr/lib/dri, suffix _dri)

- **解决** ：

    ```bash
    conda activate pyqt5
    conda install -c conda-forge gcc
    ```

## 注意事项

- 需要先激活can设备，并且设置正确的波特率，才可以读取机械臂消息或者控制机械臂
- C_PiperInterface 接口类在实例化时可传入激活的can路由名称，这个名称可以通过ifconfig得到
- 有时执行can发送，终端反馈Message NOT sent，是can模块没有成功连接设备，先检查模块与机械臂的连接状态，然后将机械臂断电后上电，再尝试发送
- sdk的interface在创建实例后会检测是否激活自带的can模块，如果是其它can设备，可以将第二个形参设定为False，如：piper = C_PiperInterface_V2("can0",False)
