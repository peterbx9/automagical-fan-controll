# Automagical Fan Control

Arduino Nano + Python daemon for software-controlled GPU fan speed management.

Reads GPU temperature via `nvidia-smi` and sends PWM commands to an Arduino Nano over USB serial to control fan speed automatically.

## Hardware
- Arduino Nano (ATmega328P)
- JST XH 4-pin fan connector
- Molex pigtail for 12V fan power
- USB cable to host machine

## Components
- `arduino/fan_pwm.ino` — Arduino sketch: serial → PWM output
- `daemon/fan_control.py` — Python daemon: nvidia-smi temp → serial commands
