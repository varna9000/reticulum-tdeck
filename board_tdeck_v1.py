# T-Deck v1 hardware bring-up: power, shared SPI, ST7789 display, keyboard.
#
# This code lived inline at the top of tdeck_node.py, which is why the comments
# below read as bench notes rather than documentation -- they are kept verbatim.
# It moved here so that tdeck_node.py can select a board instead of hardwiring
# one. board_tdeck_pro.py provides the same names with the same contracts, and
# board.py picks between them.

import time
from machine import Pin, SPI, SoftI2C

import tdeck_config as config
from tdeck_config import (
    DISP_CS, DISP_DC, DISP_BL,
    LORA_MISO,
    KBD_SCL, KBD_SDA, KBD_PWR, KBD_ADDR,
)

# --- board traits ----------------------------------------------------------
# What tdeck_node.py has to branch on. Everything else it reaches for by name.
HAS_TRACKBALL   = True    # ui.py claims GPIO 0/1/2/3/15 for the trackball ISRs
HAS_AUDIO       = True    # MAX98357A I2S speaker
SPK_PINS        = (config.SPK_BCK, config.SPK_WS, config.SPK_DOUT)
AUDIO_GAIN      = 1       # the MAX98357A takes the tones as written
AUDIO_PITCH     = 1
SPK_PORT        = 0
MIC_KIND        = "es7210"
MIC_PINS        = None    # the ES7210 is configured over I2C, pins in sound.py
HAS_MIC         = True    # ES7210 I2S ADC, and therefore Codec2 voice
HAS_JPEG_SPLASH = True    # blit_buffer is a fast C path on a real TFT
MONO_DISPLAY    = False   # colour TFT: dimmed elements read as dimmed

# --- Peripheral power ON ---
pwr = Pin(KBD_PWR, Pin.OUT)
pwr.on()
time.sleep_ms(100)


def power_up():
    """Already done at import, as it was in tdeck_node.py. Kept for symmetry
    with board_tdeck_pro, where the gates matter enough to be callable."""
    pwr.on()


# --- Shared SPI bus (display + LoRa) ---
# Display: 40MHz. NOT 80: an 80MHz experiment (2026-08-08) rendered cleanly
#          and benched 13% faster, then HARD-FROZE the VM after ~30min of
#          use — stuck in a display-driver C wait with no Ctrl-C, WiFi/lwIP
#          still alive. GPIO-matrix pins at 80MHz are marginal; a glitched
#          transaction wedges the SPI peripheral wait forever. 40MHz is the
#          max reliable clock on these pins, as this comment always said.
# LoRa:    10MHz (SX1262 datasheet max=16MHz — the radio can NEVER share the
#          display clock, hence the acquire/release frequency switch; the
#          switch itself is ~1ms, noise next to a redraw)
_SPI_PINS = {"sck": Pin(40), "mosi": Pin(41), "miso": Pin(LORA_MISO)}
_SPI_DISP = 40_000_000
_SPI_LORA = 10_000_000
spi = SPI(1, baudrate=_SPI_LORA, **_SPI_PINS)

# Display and SD CS — we manage these to keep inactive devices off the shared
# bus during LoRa / display / SD ops. LoRa CS is driven high once here before
# the boot clocks; lora-sx126x owns it once the radio initialises.
_disp_cs = Pin(DISP_CS, Pin.OUT, value=1)
Pin(getattr(config, "LORA_CS", 9), Pin.OUT, value=1)
sd_cs = Pin(getattr(config, "SDCARD_CS", 39), Pin.OUT, value=1)
# M5Launcher boots from SD and can leave an inserted card driving MISO;
# 80 idle clocks with every CS high releases it before display/LoRa init.
spi.write(b"\xff\xff\xff\xff\xff\xff\xff\xff\xff\xff")

_SD_RELEASE_FF = b"\xff\xff\xff\xff\xff\xff\xff\xff"


def spi_acquire_display():
    """Acquire SPI bus for display: switch to 40MHz."""
    sd_cs.value(1)
    spi.init(baudrate=_SPI_DISP, **_SPI_PINS)


def spi_release_display():
    """Release SPI bus from display: deassert CS, restore LoRa speed."""
    _disp_cs.value(1)
    spi.init(baudrate=_SPI_LORA, **_SPI_PINS)


def spi_acquire_lora():
    """Acquire SPI bus for LoRa: deassert display/SD CS, ensure 10MHz."""
    _disp_cs.value(1)
    sd_cs.value(1)
    spi.init(baudrate=_SPI_LORA, **_SPI_PINS)


def spi_release_lora():
    """Release SPI bus from LoRa."""
    pass  # LoRa driver manages its own CS


def spi_acquire_sd(baudrate=None):
    """Acquire SPI bus for microSD: deassert display CS, set baudrate (default
    _SPI_LORA = 10MHz, which is a 0 us no-op in machine_hw_spi.c)."""
    _disp_cs.value(1)
    spi.init(baudrate=_SPI_LORA if baudrate is None else baudrate, **_SPI_PINS)


def spi_release_sd():
    """Release SPI bus from microSD: raise CS, send 64 idle clocks so the card
    tri-states MISO for SX1262 and drops into standby, then ensure 10MHz."""
    sd_cs.value(1)
    spi.write(_SD_RELEASE_FF)
    spi.init(baudrate=_SPI_LORA, **_SPI_PINS)


# --- Init display ---
try:
    import st7789                       # C driver (firmware-embedded)
    _st7789_c = True
except ImportError:
    import st7789py as st7789           # fallback: pure Python driver
    _st7789_c = False

dc = Pin(DISP_DC, Pin.OUT)
bl = Pin(DISP_BL, Pin.OUT)
bl.value(1)

spi_acquire_display()
tft = st7789.ST7789(spi, 240, 320, dc=dc, cs=_disp_cs, backlight=bl, rotation=1)
if _st7789_c:
    tft.init()                          # C driver requires explicit init
spi_release_display()


def flush():
    """No-op: a TFT is written directly, there is nothing to push.

    The e-ink board needs one of these per rendered screen; ui.py therefore
    calls it unconditionally and this is where it costs nothing.
    """


# --- Init keyboard ---
i2c = SoftI2C(scl=Pin(KBD_SCL), sda=Pin(KBD_SDA), freq=400000, timeout=50000)
time.sleep_ms(500)

# Drain startup garbage
for _ in range(20):
    try:
        i2c.readfrom(KBD_ADDR, 1)
    except OSError:
        pass
    time.sleep_ms(20)


def get_key():
    try:
        return i2c.readfrom(KBD_ADDR, 1)
    except OSError:
        return b'\x00'


def attach_ui(gui):
    """No-op: navigation arrives through the trackball ISRs ui.py installs.

    The Pro has no pointing device and routes its arrow keys into gui.nav_event
    instead, which is why this hook exists at all.
    """


# --- battery -----------------------------------------------------------


def battery_voltage():
    """Pack voltage in volts, or None. Reads the ADC divider this board has,
    through the same peripheral module tdeck_node initialises at boot."""
    try:
        import adc_reader
        return adc_reader.battery_voltage()
    except Exception:
        return None


def battery_percent():
    """No fuel gauge here; the UI infers a level from voltage instead."""
    return None


def set_kbd_backlight(on):
    """Drive the keyboard MCU's backlight PWM over I2C
    (LILYGO_KB_BRIGHTNESS_CMD 0x01 + value; 0 = off). Keyboards running
    pre-2023 stock firmware ignore the write — Alt+B still works there.
    Returns True when the I2C write succeeded."""
    try:
        i2c.writeto(KBD_ADDR, bytes([0x01, 160 if on else 0]))
        return True
    except OSError as e:
        if config.DEBUG >= 1:
            print("[Kbd] backlight cmd failed:", e)
        return False


# --- light sleep -----------------------------------------------------------
# DIO1 (45) is not an RTC pin, which is why the wake goes through the
# lowpower module rather than machine.lightsleep(). Only two lines can wake
# this board (bench 2026-10-09, per-line probe):
#   - DIO1 and the trackball click (GPIO 0, any-edge ISR in ui.py) both hold
#     a full timer sleep;
#   - the keyboard MCU never drives its INT line (GPIO 46, a strapping pin
#     with no usable pull-up) and, armed low, it wakes the chip ~23 ms into
#     every sleep; it is not in the table and its pad is left alone;
#   - the trackball movement lines (3, 15, 1, 2) flip on their own at rest,
#     so arming them for "the opposite level" woke the chip within 10 ms.
# Keys therefore arrive by polling: SLEEP_POLL_MS keeps each sleep short so
# the keyboard loop runs in between (still ~75 % of the time asleep with the
# 100 ms awake gap).
SLEEP_POLL_MS = 300
# CPU clock while the screen is dark and nothing is transferring (power.py):
# the same 80 MHz idle as the Pro. At 80 MHz the chip stays on the PLL, so
# the APB clock that feeds SPI, I2S, the mic's MCLK PWM and the UARTs is
# unchanged; only 40 MHz and below would alter those. Not bench-measured on
# a v1 (no fuel gauge); the datasheet puts it at 6-11 mA.
IDLE_CPU_MHZ = 80
AWAKE_CPU_MHZ = 240


def sleep_wake_pins():
    return (
        (45, 1, Pin.IRQ_RISING, "lora"),                                 # LORA_DIO1
        (config.TB_CLICK, 0, Pin.IRQ_FALLING | Pin.IRQ_RISING, "input"),  # ball click
    )


HAS_POWER_OFF = False     # no charger IC to open the battery switch


def power_off():
    """No charger IC to open the battery FET here: the low-battery cutoff
    is the Pro's. The v1 runs down to its brownout as it always did."""
    return False


def usb_power():
    """External power, from the battery ADC: with USB in, the sensed rail
    sits above any lithium cell voltage (the Radio page uses the same 4.3 V
    rule to print 'USB')."""
    try:
        v = battery_voltage()
    except Exception:
        return False
    return v is not None and v >= 4.3


def before_sleep():
    pass


def after_wake():
    pass
