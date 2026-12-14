# Body Control Module: System Specification (fictional sample)

Fictional reference document for the vehicle body functions sample. Not based on any real vehicle or supplier.

## 1 Power windows
The anti-pinch function reverses the window when the closing force exceeds 100 N. After a reversal the window
opens by 200 mm or to the fully open position. Anti-pinch is active in every closing mode, including express close
and comfort close. Window movement is inhibited when the supply voltage is below 9 V.

## 2 Central locking
Doors are locked automatically when the vehicle speed exceeds 15 km/h. After a crash signal all doors are unlocked
within 100 ms. The remote key works up to a distance of 20 m.

## 3 Exterior lights
Follow-me-home lighting stays on for 30 s after the driver door is closed. Daytime running lights are switched off
when the low beam is on. A defective bulb is reported to the driver within 2 s.

## 4 Wiper
Interval wiping can be set from 2 s to 20 s in 2 s steps. The rain sensor switches between interval and continuous
wiping. Wiping stops when the bonnet is open.

## 5 Diagnostics
A diagnostic trouble code (DTC) is stored after 3 consecutive failed self-tests. Stored DTCs can be read and cleared
with a diagnostic tester. The module answers a diagnostic request within 50 ms.
