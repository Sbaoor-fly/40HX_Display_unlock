# GitHub Issue draft (cat3399/cmp40hx-display-unlock)

NOTE: replace every `<fill in ...>` placeholder before posting.

---

**Title:**
J5 EDID/DDC unreadable (EDID rc=-121) with verified V17 + 7-Gate EFI — display only lights up as a forced 1024×768 anonymous monitor via DevicesConnected=0x100

**Body:**

### Summary
On a Windows 11 x64 machine with an ASUS CMP 40HX (`10DE:1F0B`), the 7-Gate EFI unlock runs correctly on every boot (7 gates open+restored, `RESULT Ok(())`, `SS0=0x88888888 SS1=0x8`), the verified **V17** image (`6cf7c283…`) and all registry overrides are applied, and Windows boots fine on the iGPU. However:

- **Without `DevicesConnected`**: `conn=0x0 active=0x0`, `EDID rc=-121`, `I2CRead(0xA0)` returns all zeros — the monitor on J5 stays "No signal".
- **With `DevicesConnected=0x100`** (your Boot 30 forced-connect fallback): the J5 monitor finally lights up, but only as an **anonymous forced monitor at 1024×768@60** (`Monitor: name="" fromEdid=0 forced=1 edidValid=0`), while EDID/I2C still fail (`EDID rc=-121`).

I'm trying to reach your Boot 39 "zero-forcing + real EDID + native 3840×2160@60 / 2560×1440@120" state, but can't get DDC/EDID on J5. Looking for guidance on what else could block I2C3/DDC here.

### Hardware / environment
- GPU: ASUS CMP 40HX, TU106, `10DE:1F0B`, DriverDesc `NVIDIA CMP 40HX (RainCandy Technology)`; display class key `HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-…}\0001`
- PCB revision: `<fill in, e.g. CG161P REV 2.00>`; populated connectors: `<fill in>`
- Monitor on `J5`: `<fill in: model>` via a **passive** DVI-D (24+1) → HDMI adapter
- CPU / iGPU: `<fill in>`; iGPU drives a separate monitor (IG27Q) at 2560×1440@59.94
- Motherboard / BIOS: `<fill in>`; UEFI/GPT, CSM off, Secure Boot off, Above 4G on, fast startup off (`HiberbootEnabled=0`)
- Windows 11 `<build>`, NVIDIA driver `<version>`

### VBIOS / EFI
- Patched VBIOS = the verified V17, SHA256 `6cf7c283cc58fcd564076a9f3056d0814d0e6f75c3431ab71ff6cd76ff32643a` (exact match with the repo reference).
- EFI = `cmp40-unlock-full.efi` built from `Cyridd/cmpunlocker` v3.0.0 (`00051c8`) + `poc/uefi/cmpunlocker-v3.0.0-pdisp-7gate.patch`, deployed to ESP `\EFI\40HX-DIAG\40HX-DISP.EFI`.
- Boot entry `Boot0001 "40HX Display Unlock Test"` is first in `BootOrder`; every boot runs the EFI then chains `\EFI\Microsoft\Boot\bootmgfw.efi`. Latest log e.g. `L0000008.LOG`:
  ```
  NATIVE_STATE SS0=Some(88888888) SS1=Some(00000008) ...
  GEN3_SHADOWS restored=8 en=1 g3=0 g23=0 bg3=0 priv_sec=1 gsp_dbg=1 ... wdata=0
  7 × GEN3_GATE ... status=RestoredPartial
  CMPUNLOCKER-GEN3: RESULT Ok(()) LCAP=00453d03 LCAP2=0000000e VSEC=00001801 ...
  ```
  (also `CMPUNLOCKER: *** UNLOCKED (SS0=0x88888888 SS1=0x8) ***` on the console).

### Registry overrides written to the class key
`vbios` = V17 above, plus:
```
AdapterType=1  EnableMsHybrid=0  EnableGpuFirmware=0  RmDisableGspLoad=1
RmDpuHdcpOffload=0  RmDisableHdcp22=1  RMHdcpOffload=0
RMDisableDispNotifyCfgCmd=1  RMEnableIMP=0  RmDisableDisplayMux=17
RMDisableOptimalPowerForPadlinkPll=1  RMDisableDispClkDisablement=1
RmDispLowPowerFeatures=0  RmDispInitLatencyDispclkOptimization=0
RMI2cValidatedPortMask=0x3FF  RMI2cRevalidateDdcPortWAR=1
DevicesConnected=0x100   (added last, per Boot 30)
```

### `verify_display_state.py` output (22:35, with DevicesConnected=0x100)
```
GPU[0] NVIDIA CMP 40HX | allOut=0xf00 conn=0x100 active=0x100
  Out 0x100: EDID rc=-121
  Out 0x100: NvAPI_I2CRead(0xA0) rc=-1 hdr=00000000000000000000000000000000
  Out 0x200/0x400/0x800: EDID rc=-121
Path[0] LUID=00007d28:0 src=0 tgt=0x3060b tech=5  (iGPU → IG27Q 2560x1440@59.94, pclk=241.459MHz)
Path[1] LUID=00008162:0 src=0 tgt=0x1100 tech=5
  Monitor: name="" fromEdid=0 forced=1 edidValid=0
  1024x768 -> 1344x806 pclk=65.000 MHz hSync=48.363 kHz vSync=60.004 Hz
  ScanLine: unique=47, vblanks=0
```
Previous boot **without** `DevicesConnected` (same V17/registry): `conn=0x0 active=0x0`, all four outputs `EDID rc=-121`, no signal on the J5 monitor.

### Questions
1. Any known reason for I2C3/DDC to be unreadable from Windows even with `RMI2cValidatedPortMask=0x3FF` + `RMI2cRevalidateDdcPortWAR=1`? Besides cleaning/reseating the J5 plug and adapter (will do next), is there another key, BIOS setting, or board-level thing to check?
2. With `DevicesConnected=0x100`, is 1024×768 the expected ceiling until a real EDID appears, or is there a supported way to get a higher forced mode?
3. Could anything in the registry override list above itself break I2C3/EDID reads (i.e. should any key be omitted or changed)?
4. If useful for diagnosis, I can supply the full `L0000008.LOG` / a fresh trace (`--trace`?) or any other readback you want from the card.

### Side notes (repo scripts)
1. `apply_registry_overrides.ps1` line 37 / `rollback_registry_overrides.ps1` line 8 use `Get-ChildItem -Path $classRoot -ErrorAction Stop`, which aborts with `PermissionDenied` on this machine because the protected `Properties` subkey under `{4d36e968-…}` denies enumeration. `-ErrorAction SilentlyContinue` fixes it.
2. `rollback_registry_overrides.ps1` deletes `vbios` and `RMI2cValidatedPortMask` outright, but both existed before the override was applied (the pre-apply export had the stock VBIOS in `vbios` and `RMI2cValidatedPortMask = 6`), so after rollback the key isn't restored to the pre-apply state. Restoring from the exported `.reg` (or only deleting values that were introduced) would make rollback exact.
