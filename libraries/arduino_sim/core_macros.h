// Macros that the build of the real core gives every file on the compiler's command line
// (-D: the Teensy builder defines ARDUINO, TEENSYDUINO, CORE_TEENSY, F_CPU, USB_SERIAL,
// LAYOUT_US_ENGLISH, __IMXRT1062__, ARDUINO_TEENSY41), selected by the board of the build
// (-DARDUINO_SIM_BOARD_TEENSY41 or _TEENSY40; none: the generic core), and ARDUINO_SIM.
// sketch.mk includes this file first in every source (-include), so the files of a library
// see them before any #include, as on the board; boards.h includes it too. Macros only.
#ifndef ARDUINO_SIM_CORE_MACROS_H
#define ARDUINO_SIM_CORE_MACROS_H

#define ARDUINO_SIM 1

#if defined(ARDUINO_SIM_BOARD_TEENSY41) || defined(ARDUINO_SIM_BOARD_TEENSY40)
#define ARDUINO_SIM_TEENSY4 1
#define ARDUINO_SIM_REAL_BOARD 1
#ifndef ARDUINO
#define ARDUINO 10819
#endif
#define TEENSYDUINO 159
#define CORE_TEENSY 1
#define __IMXRT1062__ 1
#ifndef F_CPU
#define F_CPU 600000000
#endif
#define USB_SERIAL 1
#define LAYOUT_US_ENGLISH 1
#elif defined(ARDUINO_SIM_BOARD)
#error "unknown ARDUINO_SIM_BOARD: see libraries/arduino_sim/boards.h"
#endif

#if defined(ARDUINO_SIM_BOARD_TEENSY41)
#define ARDUINO_TEENSY41 1
#elif defined(ARDUINO_SIM_BOARD_TEENSY40)
#define ARDUINO_TEENSY40 1
#endif

#endif
