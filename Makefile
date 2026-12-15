# make app    - open the app (app/icaro_app.py): matches, sketches, robots, telemetry
# make build  - compile every Webots controller (and write the controller of a new sketch)
# make test   - build, then open every world headless (scripts/run_worlds.py):
#               worlds/test_*.wbt pass only if Webots exits 0 AND prints "PASS <test name>";
#               the other worlds must open and run a few steps. Any Webots warning fails.
#               Then app/icaro_app.py --selftest plays a short match through the app.
# make unit   - tests without Webots: tests/unit/*.cpp (assert), every sketch built
#               without Webots (as for the microcontroller) and tests/unit/test_*.py
# On Windows run make.cmd instead (same targets): it uses the make, sh and g++ that ship
# with Webots, so nothing else is needed but Python.
null :=
space := $(null) $(null)
PYTHON ?= python3
ifeq ($(OS),Windows_NT)
  # The Webots installer sets WEBOTS_HOME (C:\Program Files\Webots for all users).
  WEBOTS_HOME ?= C:/Program Files/Webots
  # Same escaped form as the controller Makefiles compute.
  WEBOTS_HOME_PATH ?= $(subst $(space),\ ,$(strip $(subst \,/,$(WEBOTS_HOME))))
  # Empty: scripts/run_worlds.py finds webots.exe from WEBOTS_HOME (no quoting of spaces).
  WEBOTS ?=
  # python.org installs python.exe; "python3" is only the Microsoft Store shortcut.
  PYTHON := python
  # C++ runtime inside the test programs: they must not load another program's
  # libstdc++-6.dll found on PATH.
  UNIT_LDFLAGS := -static
else ifeq ($(shell uname),Darwin)
  # On macOS headers live in Webots.app/Contents, so the two variables differ. The Webots
  # of the single package (webots/Webots.app, scripts/package.py) comes first.
  ifneq ($(wildcard webots/Webots.app/Contents/MacOS/webots),)
    WEBOTS_HOME ?= $(CURDIR)/webots/Webots.app
  endif
  WEBOTS_HOME ?= /Applications/Webots.app
  WEBOTS_HOME_PATH ?= $(WEBOTS_HOME)/Contents
  WEBOTS ?= "$(WEBOTS_HOME)/Contents/MacOS/webots"
  # Command Line Tools ship a linker that always matches their SDK; an older
  # Xcode next to newer CLT fails with "tapi error: unknown architecture".
  ifneq ($(wildcard /Library/Developer/CommandLineTools/usr/bin/ld),)
    export DEVELOPER_DIR ?= /Library/Developer/CommandLineTools
  endif
  # Room in each controller for one more rpath: scripts/package.py adds the Webots of the
  # package with install_name_tool, which otherwise fails ("larger updated load commands do
  # not fit"). Exported, so the Makefile.include of Webots appends its own flags to it.
  LFLAGS ?= -Wl,-headerpad_max_install_names
  export LFLAGS
else
  WEBOTS_HOME ?= /usr/local/webots
  WEBOTS_HOME_PATH ?= $(WEBOTS_HOME)
  WEBOTS ?= xvfb-run -a $(WEBOTS_HOME)/webots
endif
export WEBOTS_HOME WEBOTS_HOME_PATH

CONTROLLERS := $(dir $(wildcard controllers/*/Makefile))
WORLDS := $(wildcard worlds/*.wbt)
WEBOTS_FLAGS := --batch --mode=fast --no-rendering --stdout --stderr --minimize
UNIT_CPP := $(wildcard tests/unit/*.cpp)
UNIT_CXXFLAGS := -std=c++17 -Wall -Wextra -Werror -UNDEBUG -Ilibraries -Ilibraries/arduino_sim -Ilibraries/icaro_hal
# .ino sketches and the sources of src/ of the PlatformIO projects (scripts/sketches.py).
SKETCHES := $(wildcard sketches/*/*.ino sketches/*/src/*.cpp sketches/*/src/*/*.cpp)
FIRMWARE_FLAGS := -std=c++17 -Wall -Wextra -Werror -fsyntax-only -Ilibraries -Ilibraries/arduino_sim \
  -Ilibraries/icaro_hal -Ilibraries/icaro_common
# The simulated core (docs/TEENSY_VIRTUALE.md §3): checked for the generic board and for
# every board of libraries/arduino_sim/boards.h, so an error that shows only with one
# board is caught even when no sketch uses it.
CORE_SOURCES := $(addprefix libraries/arduino_sim/,arduino_sim.cpp arduino_main.cpp pins.cpp wired_robot.cpp \
  wire_spi.cpp usb_link.cpp)
# Recursive (=): boards.py runs only when `unit` needs the list.
CORE_BOARDS = $(shell $(PYTHON) scripts/boards.py --macros)

.PHONY: build controllers test unit clean app

# A new sketch gets its controller first (scripts/sketches.py); the sub-make then sees it.
# Only some controllers: make build CONTROLLERS="controllers/a/ controllers/b/"
build:
	@$(PYTHON) scripts/sketches.py --sync
	@"$(MAKE)" --no-print-directory controllers

controllers:
	@for d in $(CONTROLLERS); do "$(MAKE)" --no-print-directory -C $$d || exit 1; done

test: build
	@$(PYTHON) scripts/run_worlds.py $(if $(WEBOTS),--webots '$(WEBOTS)') --flags '$(WEBOTS_FLAGS)' $(WORLDS)
	@$(PYTHON) app/icaro_app.py --selftest

unit:
	@mkdir -p build/unit
	@for f in $(UNIT_CPP); do \
	  n=$$(basename $$f .cpp); echo "== $$n"; \
	  $(CXX) $(UNIT_CXXFLAGS) -o build/unit/$$n $$f $(UNIT_LDFLAGS) || exit 1; \
	  ./build/unit/$$n || { echo "FAIL $$n: exit status $$?"; exit 1; }; \
	done
	@for s in $(SKETCHES); do \
	  flags=$$($(PYTHON) scripts/sketches.py --flags $$s) || exit 1; \
	  echo "== $$s ($${flags:-generic board}, without Webots)"; \
	  case $$s in *.ino) pre="-include Arduino.h";; *) pre="";; esac; \
	  $(CXX) $(FIRMWARE_FLAGS) $$flags $$pre -x c++ $$s || exit 1; \
	done
	@$(PYTHON) scripts/components.py --header >/dev/null
	@echo "== simulated core (generic board)"
	@$(CXX) $(FIRMWARE_FLAGS) $(CORE_SOURCES)
	@for b in $(CORE_BOARDS); do \
	  echo "== simulated core (-DARDUINO_SIM_BOARD_$$b)"; \
	  $(CXX) $(FIRMWARE_FLAGS) -DARDUINO_SIM_BOARD_$$b $(CORE_SOURCES) || exit 1; \
	done
	@$(PYTHON) -m unittest discover -s tests/unit -p 'test_*.py'

app:
	@$(PYTHON) app/icaro_app.py

clean:
	@for d in $(CONTROLLERS); do "$(MAKE)" --no-print-directory -C $$d clean; done
	@rm -rf build/unit
