0.It is recommended to use a 12V/8A power supply,the current can be as large as possible.

1. The robotic arm needs to be assembled first, and the Bluetooth module needs to be installed, even if it is not in use. Because the mechanical calibration of the robotic arm is required before using the control system (click the mechanical calibration button on the PC software interface), it is more accurate to use the PC software control after the motor settings are initialized.

2.When we shipped, we have written the firmware of the robotic arm program into the 2560 control circuit board,
 you can install it and use it directly, you don't need to install the firmware yourself.

3.The learning code materials we provide are for learning purposes only, 
not for the use of this robotic arm. When you learn it, you can also design your own control system

4.When you want to write a program to our motherboard 2560, 
it is recommended that you buy a new board 2560 to prevent damage to our firmware。

5. Pay attention to your computer's antivirus software before using the software. 
Please do not damage the software by anti-virus software。

6.When using the App software, please open all the permissions of the mobile phone to give us the APP,
 only support the Android system.

7.Gcode program from location A to location B.
For example:

A position command: 
G1 X0 Y205 Z100 E-500
B position command: 
G1 X150 Y205 Z100 E-500

X: represents the horizontal axis position of the robotic arm, 
Y: represents the longitudinal axis position of the robotic arm,
Z: represents the vertical axis position of the robotic arm
E: stands for the rail movement position(Optional buy)

Control commands for other parts as follow:
Switch A:M11
Switch B:M12
HIGH:M61
LOW:M62
Sucker ON:M26
Sucker OFF:M27
12V ON:M1111
12V OFF:M1112
Gripper ON:M14
Gripper OFF:M15

Note:
1. The servo output (terminal switches A and B) is used to connect to the servo
2. The "M" of the M26 and M27 that control the suction cups should be capitalized or with the command G1 M26 or G1 M27

8.Precautions for software use crash problems:
1. The program crash is a conflict with some drivers in the computer, plug the USB into the USB behind the computer host.
2. There is also a situation that the software is closed directly without disconnecting the port, and the program crashes when the software is opened for the second time. So close all the ports before closing the software.
3. The port of the robotic arm should not be the same as that of the printer.

9.If you like this kind of robotic arm, we also have a robotic arm with guide introduced in the control video.
 please see this link:

https://www.aliexpress.us/item/3256805687190507.html
