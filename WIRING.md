# Wiring Guide

## Arduino Nano Pin Assignments

| Nano Pin | Function | Connects To |
|---|---|---|
| D9 | 25kHz PWM output | Fan yellow wire (PWM) via JST XH pin 4 |
| D2 | Tachometer input (interrupt) | Fan green wire (tach) via JST XH pin 3 |
| GND | Common ground | Fan black wire (GND) via JST XH pin 1 AND Molex ground |
| USB | Serial to ai1 | ai1 USB port |

## Fan Connector — JST XH 4-pin (2.54mm pitch)

```
Pin 1 (black)  — GND ──────► Arduino GND + Molex GND (black)
Pin 2 (red)    — 12V ──────► Molex 12V (yellow wire)
Pin 3 (green)  — Tach ─────► Arduino D2
Pin 4 (yellow) — PWM ──────► Arduino D9
```

## Power — Molex 4-pin from PSU

```
Molex Pin 1 (yellow) — 12V ──► Fan red wire (12V power)
Molex Pin 2 (black)  — GND ──► Fan black wire (GND)
Molex Pin 3 (black)  — GND    (unused)
Molex Pin 4 (red)    — 5V     (unused)
```

## Complete Wiring Diagram

```
┌─────────────────────────────────────────────────────┐
│  ai1 (Ubuntu)                                       │
│                                                     │
│  USB port ──────────────────────┐                   │
│                                 │                   │
│  fan_control.py                 │                   │
│  (reads nvidia-smi,             │                   │
│   sends PWM:xx over serial)     │                   │
└─────────────────────────────────│───────────────────┘
                                  │ USB cable
                          ┌───────┴───────┐
                          │ Arduino Nano  │
                          │               │
                          │  D9 (PWM out)─│──► yellow ──┐
                          │  D2 (tach in)─│──► green ───┤
                          │  GND ─────────│──► black ───┤── JST XH 4-pin
                          └───────────────┘             │   to fan
                                                        │
                          ┌───────────────┐   red ──────┘
                          │  PSU Molex    │      ▲
                          │  yellow (12V)─│──────┘ (fan 12V power)
                          │  black (GND)──│──► shared GND with Arduino
                          └───────────────┘
```

## Notes
- Arduino GND and Molex GND MUST be connected (common ground reference)
- Arduino does NOT supply 12V to the fan — that comes from the Molex
- Arduino D9 only sends the PWM control signal (low current, 5V logic)
- If tach reading is not needed, D2 connection can be skipped
- The Arduino resets when USB serial connects — fan runs at 100% during the 2-second reset window (safe default)
