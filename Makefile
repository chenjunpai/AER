CC ?= cc
PYTHON ?= python3
CFLAGS ?= -std=c99 -Wall -Wextra -O3
ifeq ($(OS),Windows_NT)
LIB = aer_nc/libaer.dll
SHARED = -shared
else
UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
LIB = aer_nc/libaer.dylib
SHARED = -fPIC -dynamiclib
else
LIB = aer_nc/libaer.so
SHARED = -fPIC -shared
endif
endif

all: $(LIB)

$(LIB): aer_nc/aer.c aer_nc/aer.h
	$(CC) $(CFLAGS) $(SHARED) aer_nc/aer.c -o $@

check: all
	$(PYTHON) -m aer_nc.codec
	$(PYTHON) -m unittest discover -s tests -v

clean:
	rm -f aer_nc/libaer.so aer_nc/libaer.dylib aer_nc/libaer.dll

OUT ?= ../release-5.0.1
dist:
	$(PYTHON) tools/build_release.py --source . --out "$(OUT)"
	$(PYTHON) tools/distribution.py build --artifacts "$(OUT)/artifacts" --out "$(OUT)/AER-NC-5.0.1.zip"

.PHONY: all check clean dist
.DELETE_ON_ERROR:
