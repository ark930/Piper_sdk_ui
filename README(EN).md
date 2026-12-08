# Piper_sdk_ui

[中文](README.MD)


## Native macOS desktop

Tested on Apple Silicon with macOS 26.7.3, Python 3.12, the candleLight USB-CAN adapter (`1d50:606f`), and PiPER firmware `S-V1.9-0`. The app uses libusb, classic CAN at 1 Mbit/s on channel 0, and the standard 70 mm gripper.

From a directory where you keep projects, use Homebrew and run:

```sh
git clone https://github.com/ark930/Piper_sdk_ui.git
cd Piper_sdk_ui
brew install uv libusb
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-macos.txt
./PiPER.command
```

After setup, double-click `PiPER.command` in Finder or run `.venv/bin/python piper_ui.py` from the repository root. In the **PiPER SDK UI · macOS** window, select the USB adapter and click **连接** (Connect). The app queries the six motor limits and displays live joint, driver and gripper feedback. The diagnostics tab also shows end pose, forward kinematics, firmware and motor limits.

To leave drag teaching, bring the arm to its specified mechanical zero pose while teaching and support it. If the wrist teaching light is solid green, press the teaching button once to finish recording. When the light is off, select **控制 → 待机** (Control → Standby) and confirm. Wait for the live control mode to read **STANDBY** before enabling the arm. [PiPER manual §2.11](https://device.report/m/5ce7a2ea65ebb6d9e00371a2a2b073e7dbb169f8eac13f5d3d405f63c531d884)

Click **使能六轴** (Enable) in standby or CAN control mode. The app checks feedback, faults and the intersection of SDK and hardware joint limits. After all six drives confirm, select a joint, enter an absolute angle in degrees, set the speed (initially 5%), and click **发送关节目标** (Send target). The other targets come from live feedback. Home, gripper, stop, disable and reset have separate controls. Closing the app disconnects USB and may leave the motors enabled. Feedback loss revokes motion control until the operator enables again. The configuration tab supports role, installation direction, gripper zero and restoring default motor limits.

To calibrate one joint, support the arm, verify all six drives show **失能 (0x00)**, and hold the joint at the single-motor calibration reference specified for your model. In **配置** (Configuration), select J1–J6, click **写入关节零点** (Write joint zero), and confirm the displayed joint and angle. This sends one configuration frame. The app displays the controller's reply separately from live angle feedback. Verify the reading at the specified mechanical zero pose. A timeout leaves the result unknown. The app keeps listening and blocks a second write while waiting for the first reply. The SDK documents a separate CPV procedure for the wrist. [AgileX calibration example](https://github.com/agilexrobotics/piper_sdk/blob/master/piper_sdk/demo/V2/piper_set_joint_zero_cpv.py)

From the repository root, run `.venv/bin/python -m unittest discover -s tests -v` for the virtual CAN and USB tests. They print `OK` on success. Hardware verification covered feedback, limit and firmware queries, and reconnect. Motion and configuration writes were verified on virtual CAN.

## Ubuntu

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

## 1 Installation Method

Clone the Project

```shell
cd $HOME
git clone https://github.com/agilexrobotics/Piper_sdk_ui.git
```

Note: Python version 3.10 is required, and a conda environment is needed.

Install System Dependencies

```bash
sudo apt update -y
sudo apt install -y can-utils ethtool
sudo apt install -y qt5-qmake qtbase5-dev
```

Set Up Python Environment

```bash
conda create -n piper_sdk_ui python=3.10 -y
conda activate piper_sdk_ui
pip3 install python-can
pip3 install piper_sdk
pip3 install pyqt5
```

## 2 Quick Start

Activate the Conda Environment

```bash
conda activate piper_sdk_ui
```

Run the UI File

```bash
cd $HOME/Piper_sdk_ui
python3 ./piper_ui.py
```

### 2.1 You can also add the command to your system environment variables

Check the Path of the Virtual Environment

```shell
conda env list | grep piper_sdk_ui
```

Typical output might look like:

```shell
piper_sdk_ui                    /home/agilex/miniconda3/envs/piper_sdk_ui
```

Then proceed as follows. Note that bash is used here. If other shells are needed, there may be slight differences. I will not go into details here.

```shell
echo "alias pui='$HOME/miniconda3/envs/piper_sdk_ui/bin/python ~/Piper_sdk_ui/piper_ui.py'" >> ~/.bashrc
source ~/.bashrc
```

Then you can use the global command to open the ui

```shell
pui
```

### 2.2 Features

|Operation |Action|
|---|---|
|Find CAN Port Button|Search for the current CAN port (root password required)|
|(can0 / can*) Option|Select the robotic arm to operate based on the corresponding port; displays whether the port is activated|
|CAN Port Rename Input Box|Enter or modify the port name, applied after activation|
|Activate CAN Port Button|Activate the port (must be activated before using subsequent features)|
|Enable Button|Enable the robotic arm|
|Disable Button|Disable the robotic arm|
|Reset Button|Reset the robotic arm; must be executed once in teach mode (Note: The robotic arm will drop after resetting)|
|Gripper Zero Button|Set the gripper zero position|
|Go Zero Button|Move the robotic arm to the zero position|
|Joint Ctrl Button|Pop up a joint control window to control the robotic arm's joint movement and set joint zero positions|
|Control Window|Slider: Move a single joint of the robotic arm|
| |Set Zero Button: Set the zero position for a single joint (note: the joint will be disabled during this process)|
| |Center Button: Move all joints to zero positions|
| |Random Button: Move all joints to random positions within a certain range|
| |All Set Zero Button: Set zero positions for all six joints, causing the robotic arm to disable|
|(Slave / Master) Option|Set the robotic arm as a slave or master (Master = Teach Mode)|
|Config Init Button|Set all joint limits, maximum joint speed, and joint acceleration to default values|
|Stop Button|The robotic arm will slowly lower; after using this, you need to reset and re-enable twice|
|Hardware Version Button|Displays (updates) the firmware version of the robotic arm’s main control in the upper-right text box|
|Teach Pendant Stroke Slider|Magnify the teaching gripper percentage between 100%-200% (Set as Master, value displayed in the right text box)|
|Gripper Stroke Option|Set the stroke of the current gripper (default is 70; confirm after selection)|
|Gripper Control Slider|Enable and control the gripper's opening and closing; value displayed in the right text box|
|Gripper Disable and Clear Error|Disable the gripper and clear errors (use in case of overheat protection error)|
|Status Information Reading Option|Start/Stop button (prints in the lower-right text box and continuously updates)|
| |Angle Speed Limit: Read the maximum angle and speed limits of all robotic arm motors|
| |Joint Status: Read joint angle data|
| |Gripper Status: Read the gripper's status|
| |Piper Status: Read the robotic arm’s operational status (various mode states)|
| |FK: Read the forward kinematics information for control and feedback of all joints|
|Max Acc Limit Button|Prints the current maximum acceleration limits of joints in the lower-right text box|
|Installation Position Option|Select the robotic arm's installation direction (confirm after selection)|
| |Parallel: Horizontal mounting|
| |Left: Side mounting (left)|
| |Right: Side mounting (right)|
|Joint Enable Status Text Box|Displays six joint enable statuses (1 = enabled, 0 = disabled, numbered from base upwards)|
|Cancel Button|Cancel the current operation|
|Exit Button|Close the window|

## Q&A

- **Error**:  
  ```  
  libGL error: MESA-LOADER: failed to open iris: /usr/lib/dri/iris_dri.so: cannot open shared object file: No such file or directory  
  (search paths /usr/lib/x86_64-linux-gnu/dri:\$${ORIGIN}/dri:/usr/lib/dri, suffix _dri)  
  ```  
- **Solution**:  
  ```bash
  conda activate pyqt5
  conda install -c conda-forge gcc
  ```

## Notes

- The CAN device must be activated, and the correct baud rate must be set before reading robotic arm messages or controlling the robotic arm.
- The `C_PiperInterface` interface class can take the activated CAN route name as an argument when instantiated. This name can be obtained via `ifconfig`.
- If CAN messages fail to send and the terminal outputs `Message NOT sent`, it indicates that the CAN module has not successfully connected to the device. Check the connection between the module and the robotic arm, power off the robotic arm, power it back on, and then try sending again.
- When creating an instance of the SDK interface, it checks if the built-in CAN module is activated. If using another CAN device, set the second parameter to `False`, for example:
  ```python
  piper = C_PiperInterface_V2("can0", False)
  ```

---

Let me know if you need any modifications! 😊
