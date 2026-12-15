# Makefile for a Webots controller that runs the sketch sketches/$(SKETCH)/ (written by
# scripts/sketches.py), in one of two layouts:
# - a PlatformIO project ("PROJECT = platformio" in controllers/<name>/Makefile): every
#   source under src/ is compiled (a file named like another through a wrapper in
#   build/sorgenti/), with include/ and src/ first on the include path, the
#   -D of build_flags and the libraries of lib/, .pio/libdeps/<env>/ and librerie/, all
#   from `scripts/sketches.py --libraries` (so Python is needed);
# - an Arduino sketch: controllers/<name>/<name>.cpp includes Arduino.h and the .ino file;
#   other .cpp files next to the .ino are compiled too.
# Includes work as on the robot: <Arduino.h>, <icaro_hal.h>, <icaro_common.h>, <Servo.h>,
# <EEPROM.h>, <Wire.h> and the libraries (docs/TEENSY_VIRTUALE.md §3.7).
null :=
space := $(null) $(null)
WEBOTS_HOME_PATH?=$(subst $(space),\ ,$(strip $(subst \,/,$(WEBOTS_HOME))))
ROOT = ../..
SKETCH_DIR = $(ROOT)/sketches/$(SKETCH)
# The simulated core (tools/platformio/icaro_sim.py reads this list too).
CORE_SOURCES = $(ROOT)/libraries/arduino_sim/arduino_sim.cpp $(ROOT)/libraries/arduino_sim/arduino_main.cpp \
  $(ROOT)/libraries/arduino_sim/pins.cpp $(ROOT)/libraries/arduino_sim/wired_robot.cpp \
  $(ROOT)/libraries/arduino_sim/wire_spi.cpp $(ROOT)/libraries/arduino_sim/usb_link.cpp \
  $(ROOT)/libraries/icaro_hal/hal_webots.cpp $(ROOT)/libraries/icaro_hal/omni_camera.cpp \
  $(ROOT)/libraries/icaro_hal/child_process.cpp
ifeq ($(strip $(PROJECT)),platformio)
CXX_SOURCES = $(CORE_SOURCES)
else
CXX_SOURCES = $(SKETCH).cpp $(CORE_SOURCES) $(wildcard $(SKETCH_DIR)/*.cpp)
endif
CXXFLAGS = -std=c++17
# BOARD = TEENSY41 (written by scripts/sketches.py from sketches/<name>/sketch.yaml): the
# virtual board of libraries/arduino_sim/boards.h. Without it, the generic core. In CFLAGS:
# Webots builds the dependency files (.d) with CFLAGS only, and they must see the board.
ifneq ($(strip $(BOARD)),)
CFLAGS += -DARDUINO_SIM_BOARD_$(strip $(BOARD))
endif
# A board that is not a Teensy is a microcontroller of componenti/: its table is written
# into boards_custom.h (scripts/components.py), which core_macros.h includes.
ifneq ($(filter-out TEENSY41 TEENSY40,$(strip $(BOARD))),)
  ifeq ($(OS),Windows_NT)
    BOARD_PYTHON ?= python
  else
    BOARD_PYTHON ?= python3
  endif
  ifeq ($(filter ICARO_BOARDS_OK,$(shell $(BOARD_PYTHON) $(ROOT)/scripts/components.py --header)),)
    $(error scheda $(BOARD): serve Python 3 ($(BOARD_PYTHON)) per scrivere boards_custom.h da componenti/)
  endif
endif
# The macros the real build gives every file (ARDUINO, TEENSYDUINO...): a library's source
# sees them before its first #include.
CFLAGS += -include $(ROOT)/libraries/arduino_sim/core_macros.h
INCLUDE = -I$(ROOT)/libraries -I$(ROOT)/libraries/arduino_sim -I$(ROOT)/libraries/icaro_hal \
  -I$(ROOT)/libraries/icaro_common -I$(SKETCH_DIR)
ifeq ($(OS),Windows_NT)
  PYTHON ?= python
else
  PYTHON ?= python3
endif
# A PlatformIO project: its sources, include folders, defines and libraries.
ifeq ($(strip $(PROJECT)),platformio)
  PROJECT_BUILD := $(shell $(PYTHON) $(ROOT)/scripts/sketches.py --libraries $(SKETCH))
  ifneq ($(filter ICARO_LIBRARY_ERROR,$(PROJECT_BUILD)),)
    $(error progetto PlatformIO $(SKETCH): vedi il messaggio qui sopra)
  endif
  ifeq ($(filter ICARO_LIBRARIES,$(PROJECT_BUILD)),)
    $(error progetto PlatformIO $(SKETCH): serve Python 3 ($(PYTHON)) per leggerlo)
  endif
  # The project's include/ and src/ first (as in PlatformIO: its line.h wins over the core's),
  # its libraries after the core (-isystem: the core's Wire.h wins).
  INCLUDE := $(filter -I%,$(PROJECT_BUILD)) $(INCLUDE) $(filter -isystem%,$(PROJECT_BUILD))
  CFLAGS += $(filter -D%,$(PROJECT_BUILD))
  CXX_SOURCES += $(filter %.cpp,$(PROJECT_BUILD))
  C_SOURCES += $(filter %.c,$(PROJECT_BUILD))
endif
# Arduino libraries the .ino sketch includes (docs/TEENSY_VIRTUALE.md §3.7), from librerie/
# and the folders of ICARO_LIBRERIE, found by scripts/sketches.py. With no library there,
# Python is not needed. Only for a controller that runs a sketch of sketches/: teensy_vuoto
# has its own .cpp and no sketch. "*/." is folders only: with "*/" the make 3.81 of macOS
# also matched librerie/README.md.
ifneq ($(wildcard $(SKETCH_DIR)/$(SKETCH).ino),)
ifneq ($(wildcard $(ROOT)/librerie/*/.)$(strip $(ICARO_LIBRERIE)),)
  LIBRARY_BUILD := $(shell $(PYTHON) $(ROOT)/scripts/sketches.py --libraries $(SKETCH))
  ifneq ($(filter ICARO_LIBRARY_ERROR,$(LIBRARY_BUILD)),)
    $(error librerie dello sketch $(SKETCH): vedi il messaggio qui sopra)
  endif
  ifeq ($(filter ICARO_LIBRARIES,$(LIBRARY_BUILD)),)
    $(error librerie dello sketch $(SKETCH): serve Python 3 ($(PYTHON)) per cercarle)
  endif
  INCLUDE += $(filter -I%,$(LIBRARY_BUILD))
  CXX_SOURCES += $(filter %.cpp,$(LIBRARY_BUILD))
  C_SOURCES += $(filter %.c,$(LIBRARY_BUILD))
endif
endif
# Webots builds every object into one folder by file name: two sources with the same name
# (a library's and the core's, or two libraries') would overwrite each other.
SOURCE_NAMES = $(notdir $(basename $(CXX_SOURCES) $(C_SOURCES)))
SAME_NAMES = $(strip $(foreach n,$(sort $(SOURCE_NAMES)),$(if $(word 2,$(filter $(n),$(SOURCE_NAMES))),$(n))))
ifneq ($(SAME_NAMES),)
  $(error file sorgente con lo stesso nome (Webots li compila in un'unica cartella): $(SAME_NAMES))
endif
include $(WEBOTS_HOME_PATH)/resources/Makefile.include
# Webots remakes a dependency file (.d) only when its source changes: a header that a changed
# header or sketch starts to include (icaro_common.h -> field.h) would stay out of it, and a
# later change to that header would not rebuild the controller. So the .d files are remade
# also when a header of libraries/ or a file of the sketch changes.
ifdef GOAL
$(DEPENDENCIES): $(wildcard $(ROOT)/libraries/*/*.h $(SKETCH_DIR)/*.h $(SKETCH_DIR)/*.ino \
  $(SKETCH_DIR)/include/*.h $(SKETCH_DIR)/include/*/*.h $(SKETCH_DIR)/src/*.h $(SKETCH_DIR)/src/*/*.h \
  $(SKETCH_DIR)/platformio.ini)
endif
